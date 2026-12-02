"""Policy Q&A Node: GraphRAG retrieval + TravelOps-LM grounded synthesis with citations."""

import json
import re
from typing import Any

from app.agents.state import AgentState
from app.core.logging import logger
from app.graphrag.models import GraphRAGRequest
from app.graphrag.service import graphrag_service
from app.lm.data_gen import AIRLINES
from app.lm.service import lm_service

_FEE_KEYS = {
    "cancellation_fee_inr": "cancellation fee INR {v}",
    "change_fee_inr": "date change fee INR {v}",
    "baggage_checkin_kg": "checked baggage allowance {v} kg",
    "baggage_cabin_kg": "cabin baggage allowance {v} kg",
    "seat_selection": "seat selection {v}",
    "is_refundable": "refundable: {v}",
}


def _facts_from_graph(resp: Any, airline: str | None) -> list[str]:
    """Turn graph facts and policy content into short, atomic, citable facts."""
    facts: list[str] = []
    name = AIRLINES.get(airline or "", (airline or "The airline",))[0]
    for gf in resp.graph_facts or []:
        if not isinstance(gf, dict):
            gf = gf.model_dump() if hasattr(gf, "model_dump") else dict(gf)
        props = gf.get("properties", {}) or {}
        content = props.get("content") or ""
        title = props.get("title") or gf.get("object") or ""
        # split content into sentences → atomic facts
        for sent in re.split(r"(?<=[.;])\s+", content):
            sent = sent.strip().rstrip(".;")
            if len(sent) > 12:
                facts.append(f"{name} {props.get('policy_type', 'policy').lower()} ({title}): {sent}")
        for k, tmpl in _FEE_KEYS.items():
            if k in props:
                facts.append(f"{name} {tmpl.format(v=props[k])}")
    # de-dup, cap
    seen: set[str] = set()
    out = []
    for f in facts:
        if f not in seen:
            seen.add(f)
            out.append(f)
    return out[:4]


_BOILERPLATE = ("associated airline policies", "policy documentation", "effective date", "document reference", "[source", "document id")
_TOPIC_WORDS = {
    "BAGGAGE": ("baggage", "luggage", "kg", "bag"),
    "CANCELLATION": ("cancel", "refund", "penalt", "fee"),
    "CHANGE": ("change", "reschedul", "rebook", "fee"),
    "NO_SHOW": ("no-show", "no show", "forfeit"),
    "SEAT": ("seat",),
}


def _topic_words(query: str, policy_type: str | None) -> tuple[str, ...]:
    if policy_type in _TOPIC_WORDS:
        return _TOPIC_WORDS[policy_type]
    q = query.lower()
    for words in _TOPIC_WORDS.values():
        if any(w in q for w in words):
            return words
    return ("fee", "refund", "allow")


def _facts_from_documents(query: str, airline: str | None, policy_type: str | None) -> list[str]:
    """Keyword-grounded sentences from the processed source documents for this airline."""
    from pathlib import Path

    name = AIRLINES.get(airline or "", (airline or "",))[0].lower()
    words = _topic_words(query, policy_type)
    out: list[str] = []
    for p in sorted(Path("data/processed").glob("doc-*.json")):
        try:
            d = json.loads(p.read_text())
        except Exception:
            continue
        content = str(d.get("content") or "")
        if name and name not in (content[:4000] + str(d.get("title", ""))).lower():
            continue
        for sent in re.split(r"(?<=[.!?])\s+|\n+", content):
            t = sent.strip(" -•\t")
            low = t.lower()
            if 25 < len(t) < 260 and any(w in low for w in words) and re.search(r"\d", t) and not any(b in low for b in _BOILERPLATE) and "{" not in t:
                out.append(t.rstrip("."))
        if len(out) >= 4:
            break
    return out[:4]


def _facts_from_answer(answer: str, airline: str | None) -> list[str]:
    """Fallback: mine numeric facts out of the raw GraphRAG answer (often JSON fare families)."""
    name = AIRLINES.get(airline or "", (airline or "The airline",))[0]
    facts: list[str] = []
    try:
        start = answer.index("{")
        data = json.loads(answer[start : answer.rindex("}") + 1])
        for fam in data.get("fare_families", [])[:3]:
            bits = []
            if "cancellation_fee_inr" in fam:
                bits.append(f"cancellation fee INR {fam['cancellation_fee_inr']}")
            if "change_fee_inr" in fam:
                bits.append(f"change fee INR {fam['change_fee_inr']}")
            if "baggage_checkin_kg" in fam:
                bits.append(f"{fam['baggage_checkin_kg']} kg checked baggage")
            if bits:
                facts.append(f"{name} {fam.get('name', 'fare')} ({fam.get('cabin', '')}): " + ", ".join(bits))
    except Exception:
        for sent in re.split(r"(?<=[.;])\s+", answer)[:6]:
            t = sent.strip()
            if len(t) > 12 and "{" not in t and not any(b in t.lower() for b in _BOILERPLATE):
                facts.append(t.rstrip("."))
    return facts[:4]


def policy_qa_node(state: AgentState) -> dict[str, Any]:
    """Execute GraphRAG retrieval, then synthesise a grounded, cited answer with TravelOps-LM."""
    query = state.get("query", "")
    entities = state.get("extracted_entities", {})
    airline_hint = entities.get("AIRLINE")
    flight_hint = entities.get("FLIGHT")
    policy_hint = entities.get("POLICY_TYPE")

    logger.info(f"Policy QA node querying GraphRAG: '{query}' (airline={airline_hint}, flight={flight_hint})")
    rag_resp = graphrag_service.query(GraphRAGRequest(query=query, airline=airline_hint, flight_number=flight_hint, policy_type=policy_hint))

    words = _topic_words(query, policy_hint)
    candidates = _facts_from_answer(rag_resp.answer, airline_hint) + _facts_from_graph(rag_resp, airline_hint)
    facts = [f for f in candidates if any(w in f.lower() for w in words)]
    if not facts:
        facts = _facts_from_documents(query, airline_hint, policy_hint)
    facts = facts[:4]
    if facts:
        synthesis = lm_service.policy_answer(query, facts)
    else:
        airline_name = AIRLINES.get(airline_hint or "", (airline_hint or "this airline",))[0]
        topic = (policy_hint or "these").lower().replace("_", " ")
        synthesis = {
            "answer": f"I couldn't find {topic} rules for {airline_name} in the knowledge base, so I won't guess. Add the supplier's fare-rule document and I'll answer with citations.",
            "citations": [],
            "provider": "grounding-guard",
            "confidence": 1.0,
            "latency_ms": 0,
        }

    lines = [synthesis["answer"].strip(), ""]
    if rag_resp.citations:
        srcs = ", ".join(f"`{c['source']}`" for c in rag_resp.citations[:2])
        lines.append(f"_Sources: {srcs} — see the grounding facts in the reasoning panel._")
    assistant_msg = "\n".join(lines).strip()

    payload = rag_resp.model_dump(mode="json")
    payload["grounded_answer"] = synthesis["answer"]
    payload["facts"] = facts
    payload["synthesis_provider"] = synthesis.get("provider")
    payload["synthesis_confidence"] = synthesis.get("confidence")

    trace_entry = (
        f"policy_qa: GraphRAG returned {len(rag_resp.graph_facts)} graph facts / {len(rag_resp.citations)} citations in "
        f"{rag_resp.retrieval_latency_ms:.0f} ms; TravelOps-LM ({synthesis.get('provider')}) synthesised a grounded answer from {len(facts)} facts."
    )
    return {"policy_response": payload, "messages": [{"role": "assistant", "content": assistant_msg}], "trace": [trace_entry]}
