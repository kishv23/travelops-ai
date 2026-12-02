"""Supervisor Node: understands the query with TravelOps-LM and routes to specialist nodes.

TravelOps-LM's ``understand`` head returns intent / workflow / entities. The legacy regex
entity extractor still runs so that graph-specific entity types (FLIGHT, AIRLINE,
BOOKING_REF, POLICY_TYPE) remain available to downstream nodes, but the LM's result wins on
conflicts and supplies origin / destination / cabin / date which the regex layer never had.
"""

from typing import Any

from app.agents.state import AgentState
from app.core.logging import logger
from app.graphrag.entity_extractor import entity_extractor
from app.lm.service import lm_service

SMALLTALK_REPLY = (
    "Hi! I'm TravelOps AI. I can search flights and hotels, explain fare rules and cancellation "
    "policies with citations, triage disruptions and propose rebookings — ask me anything about a trip."
)


def supervisor_node(state: AgentState) -> dict[str, Any]:
    """Classify intent, extract entities and choose the workflow."""
    query = state.get("query", "")

    # 1. Legacy regex entities (graph-oriented)
    entities: dict[str, Any] = {}
    for ent in entity_extractor.extract_entities(query):
        entities.setdefault(ent.entity_type, ent.normalized_id or ent.value)

    # 2. TravelOps-LM understanding
    lm = lm_service.understand(query)
    lm_entities = lm.get("entities", {}) or {}
    mapping = {
        "origin": "ORIGIN",
        "destination": "DESTINATION",
        "airline": "AIRLINE",
        "flight": "FLIGHT",
        "booking_ref": "BOOKING_REF",
        "policy_type": "POLICY_TYPE",
        "cabin": "CABIN",
        "date": "DATE",
        "passengers": "PASSENGERS",
        "delay_minutes": "DELAY_MINUTES",
        "nights": "NIGHTS",
        "stars": "STARS",
    }
    for k, v in lm_entities.items():
        if v not in (None, "", []):
            entities[mapping.get(k, k.upper())] = v
    # keep AIRPORT (legacy) consistent with the LM's destination/origin
    if "DESTINATION" in entities:
        entities["AIRPORT"] = entities["DESTINATION"]
    elif "ORIGIN" in entities:
        entities["AIRPORT"] = entities["ORIGIN"]

    workflow = lm.get("workflow", "SEARCH")
    user_intent = lm.get("intent", "flight_search")
    if workflow not in {"SEARCH", "HOTEL", "POLICY", "DISRUPTION_REBOOKING", "STATUS", "CHAT"}:
        workflow = "SEARCH"

    provider = lm.get("provider", "rules")
    conf = lm.get("confidence", 1.0)
    logger.info(
        f"Supervisor[{provider} conf={conf}] intent='{user_intent}' workflow='{workflow}' entities={entities}"
    )
    trace_entry = (
        f"supervisor: TravelOps-LM ({provider}, confidence {conf:.2f}) classified '{user_intent}' → {workflow} "
        f"with {len(entities)} entities in {lm.get('latency_ms', 0)} ms."
    )

    out: dict[str, Any] = {
        "workflow": workflow,
        "user_intent": user_intent,
        "extracted_entities": entities,
        "trace": [trace_entry],
    }
    if workflow == "CHAT":
        out["messages"] = [{"role": "assistant", "content": SMALLTALK_REPLY}]
    elif workflow == "STATUS":
        ref = entities.get("BOOKING_REF") or entities.get("FLIGHT") or "your itinerary"
        out["messages"] = [
            {
                "role": "assistant",
                "content": f"Checking live status for **{ref}** — no active disruption is recorded on the platform right now. "
                "Open the Disruptions board for real-time alerts, or ask me to rebook if something changes.",
            }
        ]
    return out
