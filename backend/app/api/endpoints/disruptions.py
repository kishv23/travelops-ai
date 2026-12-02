"""Disruption Copilot endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.core.api_response import ApiResponse, api_success
from app.core.events import event_bus
from app.disruptions.service import SCENARIOS, disruption_service
from app.tenancy.deps import get_principal, require_role
from app.tenancy.service import Principal

router = APIRouter()


class IngestRequest(BaseModel):
    flight_number: str = Field(..., min_length=3, max_length=8)
    event_type: str = Field("DELAY", pattern="^(DELAY|CANCELLATION|DIVERSION|GATE_CHANGE|CREW_SHORTAGE|WEATHER)$")
    delay_minutes: int = Field(0, ge=0, le=2000)
    reason: str | None = None
    origin: str | None = None
    destination: str | None = None
    auto_propose: bool = True


class SimulateRequest(BaseModel):
    scenario: str = Field("random")
    count: int = Field(3, ge=1, le=10)


class DecisionRequest(BaseModel):
    operator_id: str = "ops-manager"
    notes: str | None = None


class NotifyRequest(BaseModel):
    channel: str = Field("email", pattern="^(email|sms|push|whatsapp)$")


@router.get("/stats", response_model=ApiResponse[dict[str, Any]], summary="Copilot KPIs")
async def stats(_: Principal = Depends(get_principal)) -> ApiResponse[dict[str, Any]]:
    return api_success(await disruption_service.stats(), "Disruption KPIs")


@router.get("/scenarios", response_model=ApiResponse[dict[str, Any]], summary="Simulation scenarios")
async def scenarios() -> ApiResponse[dict[str, Any]]:
    return api_success({k: {"label": v["label"], "types": v["types"]} for k, v in SCENARIOS.items()}, "Scenarios")


@router.get("", response_model=ApiResponse[list[dict[str, Any]]], summary="List disruptions")
async def list_disruptions(status_filter: str | None = Query(None, alias="status"), limit: int = Query(50, ge=1, le=200), _: Principal = Depends(get_principal)) -> ApiResponse[list[dict[str, Any]]]:
    items = await disruption_service.list(status_filter, limit)
    return api_success(items, f"{len(items)} disruptions", total=len(items))


@router.get("/stream", summary="Live SSE feed of disruption events")
async def stream(request: Request, replay: int = Query(10, ge=0, le=100)):
    async def gen():
        async for evt in event_bus.subscribe("disruptions", replay=replay):
            if await request.is_disconnected():
                break
            yield evt.sse

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/ingest", response_model=ApiResponse[dict[str, Any]], status_code=201, summary="Ingest a disruption event (triage + impact + auto-propose)")
async def ingest(req: IngestRequest, p: Principal = Depends(get_principal)) -> ApiResponse[dict[str, Any]]:
    out = await disruption_service.ingest(req.model_dump(), p.org_id, source="api")
    return api_success(out, f"Disruption detected — {out['severity']} / {out['recommended_action']}", status_code=201)


@router.post("/simulate", response_model=ApiResponse[list[dict[str, Any]]], status_code=201, summary="Generate scenario events on the live schedule")
async def simulate(req: SimulateRequest, p: Principal = Depends(get_principal)) -> ApiResponse[list[dict[str, Any]]]:
    out = await disruption_service.simulate(req.scenario, req.count, p.org_id)
    return api_success(out, f"{len(out)} events simulated ({SCENARIOS.get(req.scenario, SCENARIOS['random'])['label']})", status_code=201)


@router.get("/{disruption_id}", response_model=ApiResponse[dict[str, Any]], summary="Disruption detail")
async def detail(disruption_id: str, _: Principal = Depends(get_principal)) -> ApiResponse[dict[str, Any]]:
    try:
        return api_success(await disruption_service.get(disruption_id), "Disruption")
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.post("/{disruption_id}/propose", response_model=ApiResponse[list[dict[str, Any]]], summary="Generate rebooking proposals (HITL-gated)")
async def propose(disruption_id: str, p: Principal = Depends(get_principal)) -> ApiResponse[list[dict[str, Any]]]:
    try:
        out = await disruption_service.propose(disruption_id, p.org_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return api_success(out, f"{len(out)} rebooking proposals awaiting approval")


@router.post("/{disruption_id}/notify", response_model=ApiResponse[list[dict[str, Any]]], summary="Notify affected travelers")
async def notify(disruption_id: str, req: NotifyRequest, p: Principal = Depends(require_role("OPERATOR"))) -> ApiResponse[list[dict[str, Any]]]:
    try:
        out = await disruption_service.notify(disruption_id, p.org_id, req.channel)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return api_success(out, f"{len(out)} travelers notified via {req.channel}")


@router.post("/{disruption_id}/resolve", response_model=ApiResponse[dict[str, Any]], summary="Mark disruption resolved")
async def resolve(disruption_id: str, req: DecisionRequest, p: Principal = Depends(require_role("OPERATOR"))) -> ApiResponse[dict[str, Any]]:
    try:
        return api_success(await disruption_service.resolve(disruption_id, p.org_id, req.notes), "Disruption resolved")
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.get("/{disruption_id}/traveler-message", response_model=ApiResponse[dict[str, Any]], summary="Draft traveler message via the LLM router")
async def traveler_message(disruption_id: str, tone: str = "warm", _: Principal = Depends(get_principal)) -> ApiResponse[dict[str, Any]]:
    try:
        return api_success(await disruption_service.traveler_message(disruption_id, tone), "Draft")
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.post("/proposals/{proposal_id}/approve", response_model=ApiResponse[dict[str, Any]], summary="Approve & execute a rebooking proposal")
async def approve(proposal_id: str, req: DecisionRequest, p: Principal = Depends(require_role("OPERATOR"))) -> ApiResponse[dict[str, Any]]:
    try:
        return api_success(await disruption_service.decide_proposal(proposal_id, True, req.operator_id, req.notes, p.org_id), "Rebooking approved and executed")
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


@router.post("/proposals/{proposal_id}/reject", response_model=ApiResponse[dict[str, Any]], summary="Reject a rebooking proposal")
async def reject(proposal_id: str, req: DecisionRequest, p: Principal = Depends(require_role("OPERATOR"))) -> ApiResponse[dict[str, Any]]:
    try:
        return api_success(await disruption_service.decide_proposal(proposal_id, False, req.operator_id, req.notes, p.org_id), "Rebooking rejected")
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
