"""Disruption Copilot: detect → triage (TravelOps-LM) → impact → rebooking proposals → HITL → notify.

Everything the copilot does is persisted (``disruption_events``, ``rebooking_proposals``,
``notifications``), audited, metered and streamed on the ``disruptions`` event-bus channel.
"""

from __future__ import annotations

import asyncio
import random
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.agents.hitl import ActionType, hitl_manager
from app.core.database import AsyncSessionLocal
from app.core.events import event_bus
from app.core.logging import logger
from app.lm.data_gen import AIRLINES, AIRPORTS
from app.lm.router import llm_router
from app.lm.service import lm_service
from app.models.entities import Booking, Flight, Passenger
from app.tenancy.models import DisruptionEvent, Notification, RebookingProposal
from app.tenancy.service import tenancy

SCENARIOS = {
    "storm_dxb": {"label": "Sandstorm over Dubai", "airport": "DXB", "types": ["DELAY", "DELAY", "CANCELLATION", "DIVERSION"], "reason": "Severe sandstorm — visibility below minima at OMDB"},
    "strike_lhr": {"label": "Ground-staff strike at Heathrow", "airport": "LHR", "types": ["CANCELLATION", "DELAY", "DELAY"], "reason": "Unite ground-handling strike at LHR T3/T5"},
    "fog_del": {"label": "Dense fog in Delhi", "airport": "DEL", "types": ["DELAY", "DELAY", "DIVERSION"], "reason": "CAT-III operations only; RVR < 50 m at VIDP"},
    "crew_ai": {"label": "Air India crew shortage", "airline": "AI", "types": ["CREW_SHORTAGE", "DELAY", "CANCELLATION"], "reason": "Crew duty-time limits exceeded; reserve crew unavailable"},
    "random": {"label": "Random operational events", "types": ["DELAY", "DELAY", "GATE_CHANGE", "WEATHER", "CANCELLATION", "DIVERSION"], "reason": "Operational irregularity"},
}


def _dt(x: datetime | None) -> str | None:
    return x.isoformat() if x else None


def _event_dict(e: DisruptionEvent, include_children: bool = True) -> dict[str, Any]:
    d = {
        "id": e.id,
        "flight_number": e.flight_number,
        "airline_code": e.airline_code,
        "airline_name": AIRLINES.get(e.airline_code, (e.airline_code,))[0],
        "origin": e.origin,
        "destination": e.destination,
        "origin_city": AIRPORTS.get(e.origin, (e.origin,))[0],
        "destination_city": AIRPORTS.get(e.destination, (e.destination,))[0],
        "scheduled_departure": _dt(e.scheduled_departure),
        "event_type": e.event_type,
        "severity": e.severity,
        "priority": e.priority,
        "recommended_action": e.recommended_action,
        "delay_minutes": e.delay_minutes,
        "status": e.status,
        "source": e.source,
        "reason": e.reason,
        "impact": e.impact_json,
        "triage": e.triage_json,
        "detected_at": _dt(e.detected_at),
        "resolved_at": _dt(e.resolved_at),
        "age_minutes": round((datetime.now(UTC) - e.detected_at).total_seconds() / 60, 1) if e.detected_at else None,
    }
    if include_children:
        d["proposals"] = [_proposal_dict(p) for p in (e.proposals or [])]
        d["notifications"] = [_notification_dict(n) for n in (e.notifications or [])]
    return d


def _proposal_dict(p: RebookingProposal) -> dict[str, Any]:
    return {
        "id": p.id,
        "disruption_id": p.disruption_id,
        "booking_reference": p.booking_reference,
        "traveler_name": p.traveler_name,
        "option": p.option_json,
        "cost_delta": p.cost_delta,
        "currency": p.currency,
        "score": p.score,
        "rationale": p.rationale,
        "status": p.status,
        "hitl_action_id": p.hitl_action_id,
        "created_at": _dt(p.created_at),
    }


def _notification_dict(n: Notification) -> dict[str, Any]:
    return {"id": n.id, "recipient": n.recipient, "channel": n.channel, "subject": n.subject, "body": n.body, "status": n.status, "provider": n.provider, "sent_at": _dt(n.sent_at)}


class DisruptionService:
    def __init__(self) -> None:
        self._bg: asyncio.Task | None = None
        self.auto_simulate = True
        self.auto_interval_s = 150

    # ------------------------------------------------------------- detection
    async def ingest(self, event: dict[str, Any], org_id: str | None = None, source: str = "api") -> dict[str, Any]:
        flight_number = str(event["flight_number"]).upper().replace(" ", "")
        async with AsyncSessionLocal() as s:
            flight = (await s.execute(select(Flight).where(Flight.flight_number == flight_number).order_by(Flight.departure_time.desc()))).scalars().first()
            origin = event.get("origin") or (flight.origin_airport_code if flight else "BOM")
            destination = event.get("destination") or (flight.destination_airport_code if flight else "DXB")
            airline = event.get("airline_code") or (flight.airline_code if flight else flight_number[:2])
            sched = flight.departure_time if flight else datetime.now(UTC) + timedelta(hours=3)
            delay = int(event.get("delay_minutes", 0) or 0)
            etype = str(event.get("event_type", "DELAY")).upper()

            # Impact analysis: bookings referencing this flight
            bookings = (await s.execute(select(Booking).where(Booking.metadata_json["flight_number"].as_string() == flight_number, Booking.status.in_(["CONFIRMED", "PENDING", "MODIFIED"])))).scalars().all()
            pax = sum(int(b.metadata_json.get("passengers", 1)) for b in bookings)
            revenue = sum(float(b.total_amount) for b in bookings)
            connections = sum(1 for b in bookings if b.metadata_json.get("has_connection"))
            vip = sum(1 for b in bookings if b.metadata_json.get("tier") in ("Gold", "Platinum"))
            corporates = sorted({b.metadata_json.get("corporate") for b in bookings if b.metadata_json.get("corporate")})
            hours_to_dep = max(0.0, (sched - datetime.now(UTC)).total_seconds() / 3600)

            triage = lm_service.triage({"event_type": etype, "flight_number": flight_number, "origin": origin, "destination": destination, "delay_minutes": delay, "affected_passengers": pax, "hours_to_departure": round(hours_to_dep), "missed_connections": connections})
            impact = {
                "bookings": len(bookings),
                "passengers": pax,
                "revenue_at_risk": round(revenue, 2),
                "currency": "INR",
                "missed_connections": connections,
                "vip_travelers": vip,
                "corporate_accounts": corporates[:6],
                "hours_to_departure": round(hours_to_dep, 1),
                "eu261_exposure": etype in ("CANCELLATION", "DELAY") and delay >= 180 and origin in ("LHR", "CDG", "FRA"),
                "booking_references": [b.booking_reference for b in bookings[:50]],
            }
            de = DisruptionEvent(
                org_id=org_id, flight_number=flight_number, airline_code=airline, origin=origin, destination=destination, scheduled_departure=sched,
                event_type=etype, severity=triage["severity"], priority=triage["priority"], recommended_action=triage["action"], delay_minutes=delay,
                status="OPEN", source=source, reason=event.get("reason"), impact_json=impact, triage_json=triage, detected_at=datetime.now(UTC),
            )
            s.add(de)
            if flight:
                flight.status = "CANCELLED" if etype == "CANCELLATION" else "DELAYED" if etype == "DELAY" else flight.status
            await s.commit()
            await s.refresh(de, attribute_names=["proposals", "notifications"])
            out = _event_dict(de)
        tenancy.meter(org_id, "disruptions")
        tenancy.audit(org_id, "disruption-copilot", "AGENT", "disruption.detected", "disruption", out["id"], {"flight": flight_number, "type": etype, "severity": out["severity"], "passengers": pax}, severity="WARN" if out["severity"] in ("HIGH", "CRITICAL") else "INFO")
        event_bus.publish("disruptions", "disruption.detected", out)
        if triage.get("action") == "REBOOK" and event.get("auto_propose", True):
            try:
                await self.propose(out["id"], org_id)
                out = await self.get(out["id"])
            except Exception as exc:  # pragma: no cover
                logger.warning(f"auto-propose failed: {exc}")
        return out

    async def simulate(self, scenario: str = "random", count: int = 3, org_id: str | None = None) -> list[dict[str, Any]]:
        sc = SCENARIOS.get(scenario, SCENARIOS["random"])
        rng = random.Random()
        async with AsyncSessionLocal() as s:
            q = select(Flight).where(Flight.departure_time > datetime.now(UTC) - timedelta(hours=1), Flight.departure_time < datetime.now(UTC) + timedelta(hours=36), Flight.status == "SCHEDULED")
            if "airport" in sc:
                q = q.where((Flight.origin_airport_code == sc["airport"]) | (Flight.destination_airport_code == sc["airport"]))
            if "airline" in sc:
                q = q.where(Flight.airline_code == sc["airline"])
            flights = (await s.execute(q.order_by(Flight.departure_time).limit(60))).scalars().all()
        if not flights:
            async with AsyncSessionLocal() as s:
                flights = (await s.execute(select(Flight).where(Flight.status == "SCHEDULED").order_by(Flight.departure_time).limit(60))).scalars().all()
        rng.shuffle(flights)
        results = []
        for f in flights[: max(1, count)]:
            etype = rng.choice(sc["types"])
            delay = rng.choice([35, 60, 95, 140, 190, 260]) if etype in ("DELAY", "WEATHER", "CREW_SHORTAGE") else 0
            results.append(await self.ingest({"flight_number": f.flight_number, "event_type": etype, "delay_minutes": delay, "reason": sc["reason"], "auto_propose": True}, org_id, source=f"simulator:{scenario}"))
        return results

    # -------------------------------------------------------------- proposals
    async def propose(self, disruption_id: str, org_id: str | None = None, max_bookings: int = 12) -> list[dict[str, Any]]:
        async with AsyncSessionLocal() as s:
            de = (await s.execute(select(DisruptionEvent).options(selectinload(DisruptionEvent.proposals)).where(DisruptionEvent.id == disruption_id))).scalar_one_or_none()
            if not de:
                raise LookupError("Disruption not found")
            if de.proposals:
                return [_proposal_dict(p) for p in de.proposals]
            bookings = (await s.execute(select(Booking).options(selectinload(Booking.passengers).selectinload(Passenger.traveler)).where(Booking.metadata_json["flight_number"].as_string() == de.flight_number, Booking.status.in_(["CONFIRMED", "PENDING", "MODIFIED"])).limit(max_bookings))).scalars().all()
            earliest = de.scheduled_departure + timedelta(minutes=max(de.delay_minutes, 30))
            alts = (
                await s.execute(
                    select(Flight)
                    .where(Flight.origin_airport_code == de.origin, Flight.destination_airport_code == de.destination, Flight.flight_number != de.flight_number, Flight.status == "SCHEDULED", Flight.departure_time > earliest - timedelta(hours=6))
                    .order_by(Flight.departure_time)
                    .limit(8)
                )
            ).scalars().all()
            created: list[RebookingProposal] = []
            rng = random.Random(disruption_id)
            for b in bookings:
                prefers_nonstop = True
                tier = b.metadata_json.get("tier", "Blue")
                cabin = b.metadata_json.get("cabin_class", "ECONOMY")
                options = []
                for alt in alts:
                    wait_h = (alt.departure_time - de.scheduled_departure).total_seconds() / 3600
                    same_airline = alt.airline_code == de.airline_code
                    fare_delta = 0.0 if same_airline else round(rng.uniform(1500, 9500), -2)
                    score = 100 - min(60, max(0, wait_h) * 6) + (10 if same_airline else 0) + (5 if prefers_nonstop and alt.stops == 0 else 0) - fare_delta / 1000
                    options.append((score, alt, fare_delta, wait_h, same_airline))
                if not options:
                    # synthesize a partner-carrier option via the provider abstraction
                    dep = earliest + timedelta(hours=rng.choice([3, 5, 8]))
                    option = {"flight_number": f"{rng.choice(list(AIRLINES))}{rng.randint(100, 999)}", "airline_code": None, "departure_time": dep.isoformat(), "arrival_time": (dep + timedelta(minutes=300)).isoformat(), "cabin_class": cabin, "wait_hours": round((dep - de.scheduled_departure).total_seconds() / 3600, 1), "same_airline": False, "source": "partner_inventory"}
                    fare_delta, score, rationale = round(rng.uniform(2500, 12000), -2), 55.0, "No own-metal availability within 24h; partner carrier via interline agreement."
                else:
                    options.sort(key=lambda x: -x[0])
                    score, alt, fare_delta, wait_h, same_airline = options[0]
                    option = {"flight_number": alt.flight_number, "airline_code": alt.airline_code, "airline_name": AIRLINES.get(alt.airline_code, (alt.airline_code,))[0], "departure_time": alt.departure_time.isoformat(), "arrival_time": alt.arrival_time.isoformat(), "cabin_class": cabin, "aircraft": alt.aircraft_type, "wait_hours": round(wait_h, 1), "same_airline": same_airline, "source": "own_inventory", "alternatives_considered": len(options)}
                    rationale = (
                        f"Earliest {'same-carrier' if same_airline else 'interline'} departure {alt.flight_number} leaves {round(wait_h, 1)}h after the original schedule"
                        f"{', protecting the onward connection' if b.metadata_json.get('has_connection') else ''}; {tier} tier traveler, fare difference {'waived' if same_airline else f'₹{fare_delta:,.0f}'}."
                    )
                traveler = f"{b.passengers[0].traveler.first_name} {b.passengers[0].traveler.last_name}" if b.passengers and b.passengers[0].traveler else "Traveler"
                action = hitl_manager.create_pending_action(
                    action_type=ActionType.REBOOK_FLIGHT.value,
                    summary=f"Rebook {b.booking_reference} ({traveler}) from {de.flight_number} to {option['flight_number']}",
                    details={"booking_reference": b.booking_reference, "original_flight": de.flight_number, "new_flight": option["flight_number"], "disruption_id": de.id, "waiver_applied": option.get("same_airline", False), "cabin_class": cabin, "traveler": traveler},
                    risk_level="HIGH" if fare_delta > 5000 else "MEDIUM",
                    financial_impact={"fare_difference": fare_delta, "currency": b.currency, "original_value": b.total_amount},
                    ttl_minutes=240,
                )
                p = RebookingProposal(disruption_id=de.id, booking_reference=b.booking_reference, traveler_name=traveler, option_json=option, cost_delta=fare_delta, currency=b.currency, score=round(min(99.0, max(1.0, score)), 1), rationale=rationale, status="PENDING", hitl_action_id=action.action_id)
                s.add(p)
                created.append(p)
            de.status = "PROPOSED" if created else de.status
            await s.commit()
            for p in created:
                await s.refresh(p)
            out = [_proposal_dict(p) for p in created]
        tenancy.audit(org_id, "disruption-copilot", "AGENT", "disruption.proposals_created", "disruption", disruption_id, {"count": len(out)})
        event_bus.publish("disruptions", "disruption.proposed", {"disruption_id": disruption_id, "count": len(out), "proposals": out[:5]})
        return out

    async def decide_proposal(self, proposal_id: str, approve: bool, operator: str, notes: str | None, org_id: str | None = None) -> dict[str, Any]:
        async with AsyncSessionLocal() as s:
            p = await s.get(RebookingProposal, proposal_id)
            if not p:
                raise LookupError("Proposal not found")
            if p.status != "PENDING":
                raise ValueError(f"Proposal already {p.status}")
            result: dict[str, Any] = {}
            if approve:
                if p.hitl_action_id and hitl_manager.get_action(p.hitl_action_id):
                    try:
                        res = hitl_manager.confirm_action(p.hitl_action_id, operator, notes)
                        result = res.execution_result or {}
                    except Exception as exc:
                        result = {"note": f"HITL execution note: {exc}"}
                p.status = "APPROVED"
                b = (await s.execute(select(Booking).where(Booking.booking_reference == p.booking_reference))).scalar_one_or_none()
                if b:
                    b.status = "MODIFIED"
                    b.metadata_json = {**b.metadata_json, "rebooked_to": p.option_json.get("flight_number"), "rebooked_at": datetime.now(UTC).isoformat(), "original_flight": b.metadata_json.get("flight_number")}
            else:
                if p.hitl_action_id and hitl_manager.get_action(p.hitl_action_id):
                    try:
                        hitl_manager.reject_action(p.hitl_action_id, operator, notes or "Rejected by operator")
                    except Exception:
                        pass
                p.status = "REJECTED"
            de = await s.get(DisruptionEvent, p.disruption_id)
            await s.commit()
            out = _proposal_dict(p)
            out["execution_result"] = result
            disruption_id = de.id if de else None
        tenancy.audit(org_id, operator, "USER", "disruption.proposal_approved" if approve else "disruption.proposal_rejected", "rebooking_proposal", proposal_id, {"booking": out["booking_reference"], "notes": notes}, severity="NOTICE")
        event_bus.publish("disruptions", "proposal.decided", {"disruption_id": disruption_id, "proposal": out})
        return out

    # ----------------------------------------------------------- notifications
    async def notify(self, disruption_id: str, org_id: str | None = None, channel: str = "email") -> list[dict[str, Any]]:
        async with AsyncSessionLocal() as s:
            de = (await s.execute(select(DisruptionEvent).options(selectinload(DisruptionEvent.proposals), selectinload(DisruptionEvent.notifications)).where(DisruptionEvent.id == disruption_id))).scalar_one_or_none()
            if not de:
                raise LookupError("Disruption not found")
            bookings = (await s.execute(select(Booking).options(selectinload(Booking.passengers).selectinload(Passenger.traveler)).where(Booking.metadata_json["flight_number"].as_string() == de.flight_number).limit(40))).scalars().all()
            proposals_by_ref = {p.booking_reference: p for p in de.proposals}
            created = []
            for b in bookings:
                traveler = f"{b.passengers[0].traveler.first_name} {b.passengers[0].traveler.last_name}" if b.passengers and b.passengers[0].traveler else "Traveler"
                recipient = b.passengers[0].traveler.email if b.passengers and b.passengers[0].traveler else "traveler@example.com"
                p = proposals_by_ref.get(b.booking_reference)
                facts = f"flight {de.flight_number} {de.origin}→{de.destination} {de.event_type.lower().replace('_', ' ')}" + (f" by {de.delay_minutes} minutes" if de.delay_minutes else "")
                if p and p.status == "APPROVED":
                    body = f"Hi {traveler.split()[0]}, your {facts}. Good news — we've already moved you to {p.option_json.get('flight_number')} departing {p.option_json.get('departure_time', '')[:16].replace('T', ' ')} UTC at no extra cost to you. Your new boarding pass is in the app. — Skyline Travel Ops"
                    subject = f"Rebooked: {b.booking_reference} now on {p.option_json.get('flight_number')}"
                elif p:
                    body = f"Hi {traveler.split()[0]}, your {facts}. Our operations team is confirming an alternative ({p.option_json.get('flight_number')}, about {p.option_json.get('wait_hours')}h later). You'll get the confirmed itinerary within the hour — no action needed. — Skyline Travel Ops"
                    subject = f"Update on {b.booking_reference}: {de.flight_number} {de.event_type.title()}"
                else:
                    body = f"Hi {traveler.split()[0]}, heads-up: your {facts}. We're monitoring the situation and will rebook you automatically if needed. Reply HELP for a human. — Skyline Travel Ops"
                    subject = f"Travel alert: {de.flight_number} {de.event_type.title()}"
                n = Notification(org_id=org_id, disruption_id=de.id, recipient=recipient, channel=channel, subject=subject, body=body, status="SENT", provider="simulated-sendgrid" if channel == "email" else "simulated-twilio", sent_at=datetime.now(UTC))
                s.add(n)
                created.append(n)
            if created and de.status in ("OPEN", "PROPOSED"):
                de.status = "NOTIFIED"
            await s.commit()
            for n in created:
                await s.refresh(n)
            out = [_notification_dict(n) for n in created]
        tenancy.meter(org_id, "notifications", len(out))
        tenancy.audit(org_id, "disruption-copilot", "AGENT", "disruption.travelers_notified", "disruption", disruption_id, {"count": len(out), "channel": channel})
        event_bus.publish("disruptions", "disruption.notified", {"disruption_id": disruption_id, "count": len(out)})
        return out

    async def resolve(self, disruption_id: str, org_id: str | None = None, note: str | None = None) -> dict[str, Any]:
        async with AsyncSessionLocal() as s:
            de = (await s.execute(select(DisruptionEvent).options(selectinload(DisruptionEvent.proposals), selectinload(DisruptionEvent.notifications)).where(DisruptionEvent.id == disruption_id))).scalar_one_or_none()
            if not de:
                raise LookupError("Disruption not found")
            de.status = "RESOLVED"
            de.resolved_at = datetime.now(UTC)
            await s.commit()
            out = _event_dict(de)
        tenancy.audit(org_id, "operator", "USER", "disruption.resolved", "disruption", disruption_id, {"note": note})
        event_bus.publish("disruptions", "disruption.resolved", {"disruption_id": disruption_id})
        return out

    # ---------------------------------------------------------------- queries
    async def get(self, disruption_id: str) -> dict[str, Any]:
        async with AsyncSessionLocal() as s:
            de = (await s.execute(select(DisruptionEvent).options(selectinload(DisruptionEvent.proposals), selectinload(DisruptionEvent.notifications)).where(DisruptionEvent.id == disruption_id))).scalar_one_or_none()
            if not de:
                raise LookupError("Disruption not found")
            return _event_dict(de)

    async def list(self, status: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        async with AsyncSessionLocal() as s:
            q = select(DisruptionEvent).options(selectinload(DisruptionEvent.proposals), selectinload(DisruptionEvent.notifications)).order_by(DisruptionEvent.detected_at.desc()).limit(limit)
            if status:
                q = q.where(DisruptionEvent.status == status.upper())
            rows = (await s.execute(q)).scalars().all()
            return [_event_dict(r) for r in rows]

    async def stats(self) -> dict[str, Any]:
        async with AsyncSessionLocal() as s:
            rows = (await s.execute(select(DisruptionEvent).options(selectinload(DisruptionEvent.proposals)).where(DisruptionEvent.detected_at > datetime.now(UTC) - timedelta(hours=48)))).scalars().all()
            flights_today = (await s.execute(select(func.count()).select_from(Flight).where(Flight.departure_time > datetime.now(UTC) - timedelta(hours=12), Flight.departure_time < datetime.now(UTC) + timedelta(hours=24)))).scalar() or 0
            bookings = (await s.execute(select(func.count()).select_from(Booking))).scalar() or 0
            all_approved = (await s.execute(select(RebookingProposal.booking_reference).where(RebookingProposal.status == "APPROVED"))).scalars().all()
            protected = 0.0
            if all_approved:
                protected = float((await s.execute(select(func.coalesce(func.sum(Booking.total_amount), 0)).where(Booking.booking_reference.in_(all_approved)))).scalar() or 0)
        active = [r for r in rows if r.status != "RESOLVED"]
        proposals = [p for r in rows for p in r.proposals]
        ttp = [((r.proposals[0].created_at - r.detected_at).total_seconds()) for r in rows if r.proposals]
        return {
            "active": len(active),
            "critical": sum(1 for r in active if r.severity == "CRITICAL"),
            "resolved_48h": sum(1 for r in rows if r.status == "RESOLVED"),
            "passengers_affected": sum(int(r.impact_json.get("passengers", 0)) for r in active),
            "revenue_at_risk": round(sum(float(r.impact_json.get("revenue_at_risk", 0)) for r in active), 2),
            "proposals_pending": sum(1 for p in proposals if p.status == "PENDING"),
            "proposals_approved": sum(1 for p in proposals if p.status == "APPROVED"),
            "avg_time_to_proposal_s": round(sum(ttp) / len(ttp), 3) if ttp else None,
            "flights_in_window": flights_today,
            "revenue_protected": round(protected, 2),
            "travelers_rebooked": len(all_approved),
            "ops_hours_saved": round(len(all_approved) * 18 / 60 + sum(len(r.proposals) for r in rows) * 4 / 60, 1),
            "bookings_total": bookings,
            "by_severity": {k: sum(1 for r in active if r.severity == k) for k in ("CRITICAL", "HIGH", "MEDIUM", "LOW")},
            "by_type": {t: sum(1 for r in rows if r.event_type == t) for t in sorted({r.event_type for r in rows})},
        }

    async def traveler_message(self, disruption_id: str, tone: str = "warm") -> dict[str, Any]:
        de = await self.get(disruption_id)
        prompt = (
            f"Write a {tone}, concise traveler notification (max 80 words) for flight {de['flight_number']} "
            f"{de['origin_city']}→{de['destination_city']} which is {de['event_type'].lower()}"
            f"{' by ' + str(de['delay_minutes']) + ' minutes' if de['delay_minutes'] else ''}. Reason: {de.get('reason') or 'operational'}. "
            f"Recommended action: {de['recommended_action']}."
        )
        out = llm_router.complete_freeform(prompt, "You are TravelOps AI writing on behalf of Skyline Travel Operations.")
        if out.get("provider") == "template":
            what = {"DELAY": f"is delayed by {de['delay_minutes']} minutes", "CANCELLATION": "has been cancelled", "DIVERSION": "has been diverted", "GATE_CHANGE": "has a gate change", "CREW_SHORTAGE": "is delayed due to crew availability", "WEATHER": "is affected by weather"}.get(de["event_type"], "has changed")
            nxt = {"REBOOK": "We're already securing the next best departure and will confirm your new itinerary shortly — no action needed.", "NOTIFY": "We're monitoring it closely and will rebook you automatically if it gets worse.", "MONITOR": "No change to your plans yet; we'll keep you posted.", "REFUND": "You're entitled to a full refund — reply REFUND and we'll process it today."}.get(de["recommended_action"], "We'll keep you posted.")
            out["text"] = (
                f"Hi there — a quick update on your trip. Flight {de['flight_number']} from {de['origin_city']} to {de['destination_city']} {what}"
                f"{' (' + de['reason'] + ')' if de.get('reason') else ''}. {nxt} Reply HELP any time to reach a human. — Skyline Travel Ops"
            )
            out["provider"] = "template+copilot"
        return out

    # ---------------------------------------------------------- background
    def start_background(self, loop: asyncio.AbstractEventLoop) -> None:
        if self._bg is None:
            self._bg = loop.create_task(self._auto_loop())

    async def _auto_loop(self) -> None:
        await asyncio.sleep(20)
        while True:
            try:
                if self.auto_simulate:
                    st = await self.stats()
                    if st["active"] < 5:
                        org = tenancy.demo_principal.org_id if tenancy.demo_principal else None
                        await self.simulate("random", 1, org)
            except Exception as exc:  # pragma: no cover
                logger.debug(f"auto-simulation skipped: {exc}")
            await asyncio.sleep(self.auto_interval_s)


disruption_service = DisruptionService()
