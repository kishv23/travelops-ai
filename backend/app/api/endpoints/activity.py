"""Activity: unified live feed and command-center overview KPIs."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select

from app.agents.hitl import hitl_manager
from app.agents.orchestrator import agent_orchestrator as orchestrator
from app.core.api_response import ApiResponse, api_success
from app.core.database import AsyncSessionLocal
from app.core.events import event_bus
from app.disruptions.service import disruption_service
from app.forge.engine import forge_engine
from app.lm.router import llm_router
from app.lm.service import lm_service
from app.models.entities import Booking, Flight
from app.tenancy.deps import get_principal
from app.tenancy.models import ForgeRun
from app.tenancy.service import Principal, tenancy

router = APIRouter()


@router.get("/stream", summary="Unified SSE feed across copilot, disruptions, forge, audit")
async def stream(request: Request, replay: int = Query(30, ge=0, le=200)):
    async def gen():
        async for evt in event_bus.subscribe("*", replay=replay):
            if await request.is_disconnected():
                break
            yield evt.sse

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/recent", response_model=ApiResponse[list[dict[str, Any]]], summary="Recent events (for initial render)")
async def recent(limit: int = Query(40, ge=1, le=200)) -> ApiResponse[list[dict[str, Any]]]:
    return api_success([dict(e) for e in event_bus.history("*", limit)], "Recent events")


@router.get("/overview", response_model=ApiResponse[dict[str, Any]], summary="Command-center KPIs")
async def overview(p: Principal = Depends(get_principal)) -> ApiResponse[dict[str, Any]]:
    dstats = await disruption_service.stats()
    async with AsyncSessionLocal() as s:
        bookings = (await s.execute(select(func.count()).select_from(Booking))).scalar() or 0
        revenue = (await s.execute(select(func.coalesce(func.sum(Booking.total_amount), 0)).where(Booking.status.in_(["CONFIRMED", "MODIFIED"])))).scalar() or 0
        flights = (await s.execute(select(func.count()).select_from(Flight).where(Flight.departure_time > datetime.now(UTC)))).scalar() or 0
        forge_runs = (await s.execute(select(func.count()).select_from(ForgeRun))).scalar() or 0
        last_run = (await s.execute(select(ForgeRun).order_by(ForgeRun.created_at.desc()).limit(1))).scalar_one_or_none()
    usage = await tenancy.usage(p.org_id, 7)
    card = lm_service.model_card()
    pending = hitl_manager.list_pending_actions()
    return api_success(
        {
            "org": {"name": p.org_name, "plan": p.plan},
            "operations": {"bookings": bookings, "upcoming_flights": flights, "booked_revenue": float(revenue), "currency": "INR"},
            "disruptions": dstats,
            "copilot": {"active_threads": len(orchestrator._threads), "hitl_pending": len(pending)},
            "lm": {"status": card.get("status"), "version": card.get("version"), "parameters": card.get("parameters"), "exact_match": (card.get("evaluation") or {}).get("overall_exact_match"), "entity_f1": (card.get("evaluation") or {}).get("entity_f1"), "latency_p50_ms": ((card.get("evaluation") or {}).get("latency_ms") or {}).get("p50"), "runtime": card.get("runtime_stats")},
            "router": {"freeform_active": llm_router.route("freeform")},
            "forge": {"runs": forge_runs, "last_run": {"id": last_run.id, "goal": last_run.goal, "status": last_run.status, "finished_at": last_run.finished_at.isoformat() if last_run.finished_at else None} if last_run else None, "proposals_pending": len([a for a in pending if a.action_type == "APPLY_IMPROVEMENT"])},
            "usage": usage,
            "generated_at": datetime.now(UTC).isoformat(),
        },
        "Overview",
    )


@router.get("/network", response_model=ApiResponse[dict[str, Any]], summary="Live network: flights in the next hours + disruption overlay")
async def network(hours: int = Query(18, ge=1, le=72)) -> ApiResponse[dict[str, Any]]:
    from datetime import timedelta

    from app.tenancy.models import DisruptionEvent

    now = datetime.now(UTC)
    async with AsyncSessionLocal() as s:
        flights = (
            await s.execute(
                select(Flight).where(Flight.departure_time > now - timedelta(hours=6), Flight.departure_time < now + timedelta(hours=hours)).order_by(Flight.departure_time).limit(220)
            )
        ).scalars().all()
        disr = (await s.execute(select(DisruptionEvent).where(DisruptionEvent.status != "RESOLVED").order_by(DisruptionEvent.detected_at.desc()).limit(40))).scalars().all()
    dmap = {d.flight_number: d for d in disr}
    out = []
    for f in flights:
        d = dmap.get(f.flight_number)
        dep, arr = f.departure_time, f.arrival_time
        progress = None
        if dep <= now <= arr:
            progress = round((now - dep).total_seconds() / max(1, (arr - dep).total_seconds()), 3)
        out.append(
            {
                "flight_number": f.flight_number,
                "airline_code": f.airline_code,
                "origin": f.origin_airport_code,
                "destination": f.destination_airport_code,
                "departure_time": dep.isoformat(),
                "arrival_time": arr.isoformat(),
                "status": f.status,
                "airborne": progress is not None and f.status != "CANCELLED",
                "progress": progress,
                "disruption": {"id": d.id, "severity": d.severity, "event_type": d.event_type} if d else None,
            }
        )
    hubs: dict[str, int] = {}
    for f in out:
        hubs[f["origin"]] = hubs.get(f["origin"], 0) + 1
        hubs[f["destination"]] = hubs.get(f["destination"], 0) + 1
    return api_success({"flights": out, "hubs": hubs, "airborne": sum(1 for f in out if f["airborne"]), "generated_at": now.isoformat()}, "Network")
