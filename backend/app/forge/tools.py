"""Forge tool registry: every capability the AI-engineering agent can invoke.

Each tool is an async callable ``run(ctx, **args) -> dict`` returning JSON-serialisable
results. CPU-heavy work is pushed to a worker thread so the API stays responsive. Tools
log through ``ctx.log`` which streams to the UI in real time.
"""

from __future__ import annotations

import asyncio
import json
import statistics
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import func, select

from app.core.database import AsyncSessionLocal
from app.core.logging import logger
from app.lm.service import lm_service
from app.models.entities import Booking, Flight
from app.tenancy.models import DisruptionEvent, ModelRegistryEntry


@dataclass
class ToolContext:
    run_id: str
    org_id: str | None
    metrics: dict[str, Any] = field(default_factory=dict)
    artifacts: dict[str, Any] = field(default_factory=dict)
    logs: list[str] = field(default_factory=list)
    emit: Callable[[str, dict[str, Any]], None] = lambda t, p: None

    def log(self, msg: str) -> None:
        line = f"[{datetime.now(UTC).strftime('%H:%M:%S')}] {msg}"
        self.logs.append(line)
        self.emit("step.log", {"line": line})

    def metric(self, name: str, value: Any) -> None:
        self.metrics[name] = value
        self.emit("metric", {"name": name, "value": value})


@dataclass
class Tool:
    name: str
    description: str
    category: str
    risk: str  # LOW | MEDIUM | HIGH
    est_seconds: int
    run: Callable[..., Awaitable[dict[str, Any]]]
    inputs: dict[str, str] = field(default_factory=dict)
    requires_approval: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "description": self.description, "category": self.category, "risk": self.risk, "est_seconds": self.est_seconds, "inputs": self.inputs, "requires_approval": self.requires_approval}


REGISTRY: dict[str, Tool] = {}


def tool(name: str, description: str, category: str, risk: str = "LOW", est_seconds: int = 5, inputs: dict[str, str] | None = None, requires_approval: bool = False):
    def deco(fn):
        REGISTRY[name] = Tool(name, description, category, risk, est_seconds, fn, inputs or {}, requires_approval)
        return fn

    return deco


# =============================================================================== data
@tool("audit_data", "Audit raw/processed corpora, ingestion manifest and relational data volumes; flag staleness and gaps.", "data", est_seconds=3)
async def audit_data(ctx: ToolContext, **_: Any) -> dict[str, Any]:
    raw = sorted(Path("data/raw").glob("*")) if Path("data/raw").exists() else []
    processed = sorted(Path("data/processed").glob("doc-*.json")) if Path("data/processed").exists() else []
    manifest_p = Path("data/processed/ingestion_manifest.json")
    manifest = json.loads(manifest_p.read_text()) if manifest_p.exists() else {}
    chunks = 0
    doc_types: dict[str, int] = {}
    oldest = None
    for p in processed:
        try:
            d = json.loads(p.read_text())
            if not isinstance(d, dict):
                continue
            content = d.get("content") or ""
            chunks += len(d.get("chunks", [])) or max(1, -(-len(content) // 800))
            t = d.get("document_type") or p.name.split("-")[1]
            doc_types[t] = doc_types.get(t, 0) + 1
            ts = d.get("updated_at") or d.get("created_at")
            if ts and (oldest is None or ts < oldest):
                oldest = ts
        except Exception:
            continue
    ctx.log(f"Raw sources: {len(raw)} · processed documents: {len(processed)} · chunks: {chunks}")
    async with AsyncSessionLocal() as s:
        flights = (await s.execute(select(func.count()).select_from(Flight))).scalar() or 0
        bookings = (await s.execute(select(func.count()).select_from(Booking))).scalar() or 0
        disruptions = (await s.execute(select(func.count()).select_from(DisruptionEvent))).scalar() or 0
    ctx.log(f"Relational: {flights} flights · {bookings} bookings · {disruptions} disruption events")
    findings = []
    if len(processed) < 8:
        findings.append({"severity": "MEDIUM", "finding": "Policy corpus is small (<8 documents); grounded answers will cover few airlines.", "fix": "Ingest more supplier fare-rule documents via scripts/ingest_data.py."})
    if bookings < 100:
        findings.append({"severity": "LOW", "finding": "Fewer than 100 bookings — ranking model will rely on synthetic preferences.", "fix": "Connect the booking provider or import historical PNRs."})
    if not findings:
        findings.append({"severity": "INFO", "finding": "Corpus and relational volumes are healthy for the current plan tier.", "fix": None})
    for f in findings:
        ctx.log(f"{f['severity']}: {f['finding']}")
    result = {"raw_sources": len(raw), "processed_documents": len(processed), "chunks": chunks, "doc_types": doc_types, "manifest_entries": len(manifest) if isinstance(manifest, (list, dict)) else 0, "flights": flights, "bookings": bookings, "disruptions": disruptions, "findings": findings}
    ctx.metric("data.documents", len(processed))
    ctx.metric("data.chunks", chunks)
    ctx.metric("data.bookings", bookings)
    return result


@tool("rebuild_rag_index", "Re-chunk and re-embed all processed documents into the vector store.", "retrieval", risk="MEDIUM", est_seconds=8)
async def rebuild_rag_index(ctx: ToolContext, **_: Any) -> dict[str, Any]:
    from app.rag.service import rag_service

    t0 = time.perf_counter()
    count = await asyncio.to_thread(rag_service.index_processed_documents, "data/processed")
    ms = round((time.perf_counter() - t0) * 1000)
    ctx.log(f"Indexed {count} chunks into '{rag_service.vector_store.collection_name}' in {ms} ms")
    ctx.metric("rag.indexed_chunks", count)
    return {"indexed_chunks": count, "duration_ms": ms}


@tool("evaluate_rag", "Run the golden RAG dataset: precision@k, recall, MRR, faithfulness.", "evaluation", est_seconds=6)
async def evaluate_rag(ctx: ToolContext, **_: Any) -> dict[str, Any]:
    from app.evaluation.rag_evaluator import RAGEvaluator

    res = await asyncio.to_thread(RAGEvaluator().evaluate)
    summary = {k: v for k, v in res.items() if k != "details"}
    for k, v in summary.items():
        if isinstance(v, (int, float)):
            ctx.metric(f"rag.{k}", round(v, 4))
    ctx.log(f"RAG eval → P@3 {summary.get('precision_at_3')} · MRR {summary.get('mrr')} · faithfulness {summary.get('faithfulness')}")
    return summary


@tool("sync_graph", "Synchronise the Neo4j knowledge graph from relational and document sources.", "retrieval", risk="MEDIUM", est_seconds=5)
async def sync_graph(ctx: ToolContext, **_: Any) -> dict[str, Any]:
    from app.graph.ingestion import sync_knowledge_graph

    stats = await asyncio.to_thread(sync_knowledge_graph)
    ctx.log(f"Graph sync: {stats}")
    ctx.metric("graph.nodes", sum(int(v) for v in stats.values() if isinstance(v, (int, float))))
    return stats


# ================================================================================ ml
@tool("retrain_ranker", "Retrain the LightGBM/GBR flight ranking model and register it as a candidate.", "ml", risk="MEDIUM", est_seconds=10)
async def retrain_ranker(ctx: ToolContext, **_: Any) -> dict[str, Any]:
    from app.ml.ranker import FlightRanker, flight_ranker

    version = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    cand_path = Path("ml/models/candidates") / f"flight_ranker_{version}.joblib"
    cand_path.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()

    def _train() -> FlightRanker:
        r = FlightRanker.__new__(FlightRanker)
        r.extractor = flight_ranker.extractor
        r.model_path = cand_path
        r.model = None
        r._train_baseline_model()
        return r

    cand = await asyncio.to_thread(_train)
    ms = round((time.perf_counter() - t0) * 1000)
    ctx.log(f"Trained candidate ranker v{version} in {ms} ms → {cand_path}")
    # quick holdout: evaluate candidate vs production on the ranking dataset
    from app.evaluation.ranking_evaluator import RankingEvaluator

    import sys

    rmod = sys.modules["app.evaluation.ranking_evaluator"]  # package exports an instance with the same name
    ev = RankingEvaluator()
    prod_metrics = await asyncio.to_thread(ev.evaluate)
    orig = rmod.flight_ranker
    rmod.flight_ranker = cand  # evaluator resolves the module-level ranker at call time
    try:
        cand_metrics = await asyncio.to_thread(ev.evaluate)
    finally:
        rmod.flight_ranker = orig
    ndcg_prod, ndcg_cand = prod_metrics.get("ndcg_at_3", 0.0), cand_metrics.get("ndcg_at_3", 0.0)
    ctx.log(f"NDCG@3 production {ndcg_prod:.4f} vs candidate {ndcg_cand:.4f}")
    async with AsyncSessionLocal() as s:
        entry = ModelRegistryEntry(model_name="flight_ranker", version=version, stage="candidate", metrics_json={"ndcg_at_3": ndcg_cand, "ndcg_at_5": cand_metrics.get("ndcg_at_5"), "pairwise_accuracy": cand_metrics.get("pairwise_accuracy"), "train_ms": ms}, artifact_path=str(cand_path), forge_run_id=ctx.run_id, notes="Trained by Forge")
        s.add(entry)
        await s.commit()
        entry_id = entry.id
    ctx.metric("ranker.candidate_ndcg_at_3", round(ndcg_cand, 4))
    ctx.metric("ranker.production_ndcg_at_3", round(ndcg_prod, 4))
    ctx.artifacts["ranker_candidate"] = {"registry_id": entry_id, "version": version, "path": str(cand_path), "ndcg_at_3": ndcg_cand, "production_ndcg_at_3": ndcg_prod}
    return {"version": version, "registry_id": entry_id, "candidate": {k: v for k, v in cand_metrics.items() if k != "details"}, "production": {k: v for k, v in prod_metrics.items() if k != "details"}, "train_ms": ms}


@tool("evaluate_ranking", "Evaluate the production ranking model (NDCG@3/5, pairwise accuracy).", "evaluation", est_seconds=4)
async def evaluate_ranking(ctx: ToolContext, **_: Any) -> dict[str, Any]:
    from app.evaluation.ranking_evaluator import RankingEvaluator

    res = await asyncio.to_thread(RankingEvaluator().evaluate)
    summary = {k: v for k, v in res.items() if k != "details"}
    for k, v in summary.items():
        if isinstance(v, (int, float)):
            ctx.metric(f"ranking.{k}", round(v, 4))
    ctx.log(f"Ranking eval → NDCG@3 {summary.get('ndcg_at_3')} · NDCG@5 {summary.get('ndcg_at_5')}")
    return summary


@tool("evaluate_agents", "Evaluate agent routing accuracy and HITL safety compliance.", "evaluation", est_seconds=6)
async def evaluate_agents(ctx: ToolContext, **_: Any) -> dict[str, Any]:
    from app.evaluation.agent_evaluator import AgentEvaluator

    res = await asyncio.to_thread(AgentEvaluator().evaluate)
    summary = {k: v for k, v in res.items() if k != "details"}
    for k, v in summary.items():
        if isinstance(v, (int, float)):
            ctx.metric(f"agents.{k}", round(v, 4))
    ctx.log(f"Agent eval → intent accuracy {summary.get('intent_accuracy')} · safety {summary.get('safety_compliance')}")
    return summary


@tool("evaluate_lm", "Evaluate TravelOps-LM on the held-out instruction set (exact match, entity F1, latency).", "evaluation", est_seconds=12, inputs={"limit": "number of examples (default 120)"})
async def evaluate_lm(ctx: ToolContext, limit: int = 120, **_: Any) -> dict[str, Any]:
    rt = lm_service.runtime
    if rt is None:
        ctx.log("TravelOps-LM weights not loaded — rule engine is answering; skipping model eval")
        return {"status": "weights_missing"}
    from app.lm.evaluate import evaluate

    rep = await asyncio.to_thread(evaluate, rt, "data/lm/eval.jsonl", int(limit))
    Path("data/evaluation").mkdir(parents=True, exist_ok=True)
    Path("data/evaluation/lm_eval_report.json").write_text(json.dumps(rep, indent=2))
    ctx.metric("lm.exact_match", rep["overall_exact_match"])
    ctx.metric("lm.entity_f1", rep["entity_f1"])
    ctx.metric("lm.latency_p50_ms", rep["latency_ms"]["p50"])
    ctx.log(f"TravelOps-LM eval → exact match {rep['overall_exact_match']} · entity F1 {rep['entity_f1']} · p50 {rep['latency_ms']['p50']} ms")
    return {k: v for k, v in rep.items() if k != "samples"}


@tool("benchmark_latency", "Benchmark end-to-end latency of understanding, triage and provider search paths.", "performance", est_seconds=5)
async def benchmark_latency(ctx: ToolContext, **_: Any) -> dict[str, Any]:
    from app.providers.factory import get_flight_provider
    from app.schemas.travel import FlightSearchQuery
    from datetime import date, timedelta

    qs = ["find flights from mumbai to dubai tomorrow", "what is the emirates cancellation fee", "my flight AI915 got cancelled, rebook me", "hotels in singapore next week", "status of BK-TRV-1042"] * 4
    lat = []
    providers = {}
    for q in qs:
        t0 = time.perf_counter()
        r = await asyncio.to_thread(lm_service.understand, q)
        lat.append((time.perf_counter() - t0) * 1000)
        providers[r.get("provider")] = providers.get(r.get("provider"), 0) + 1
    lat.sort()
    tri = []
    for i in range(10):
        t0 = time.perf_counter()
        await asyncio.to_thread(lm_service.triage, {"event_type": "DELAY", "delay_minutes": 60 + i * 20, "missed_connections": i})
        tri.append((time.perf_counter() - t0) * 1000)
    prov = get_flight_provider()
    t0 = time.perf_counter()
    res = await prov.search_flights(FlightSearchQuery(origin="BOM", destination="DXB", departure_date=date.today() + timedelta(days=7), adults=1, cabin_class="ECONOMY"))
    search_ms = (time.perf_counter() - t0) * 1000
    out = {"understand_p50_ms": round(lat[len(lat) // 2], 1), "understand_p95_ms": round(lat[int(len(lat) * 0.95)], 1), "triage_mean_ms": round(statistics.mean(tri), 1), "provider_search_ms": round(search_ms, 1), "provider_offers": len(res.offers), "providers_used": providers}
    for k, v in out.items():
        if isinstance(v, (int, float)):
            ctx.metric(f"latency.{k}", v)
    ctx.log(f"understand p50 {out['understand_p50_ms']} ms · p95 {out['understand_p95_ms']} ms · provider search {out['provider_search_ms']} ms")
    return out


@tool("drift_check", "Compare live booking fares against the fare-intelligence baselines to detect price drift.", "ml", est_seconds=3)
async def drift_check(ctx: ToolContext, **_: Any) -> dict[str, Any]:
    from app.ml.fare_intelligence import FareIntelligenceService

    svc = FareIntelligenceService()
    async with AsyncSessionLocal() as s:
        rows = (await s.execute(select(Booking.metadata_json, Booking.total_amount))).all()
    by_route: dict[str, list[float]] = {}
    for meta, amt in rows:
        if meta.get("cabin_class") == "ECONOMY" and int(meta.get("passengers", 1)) == 1:
            by_route.setdefault(f"{meta.get('origin')}-{meta.get('destination')}", []).append(float(amt))
    report = []
    for route, vals in sorted(by_route.items(), key=lambda x: -len(x[1]))[:8]:
        if len(vals) < 3:
            continue
        live_median = statistics.median(vals)
        try:
            base = svc._get_route_baseline(route, "ECONOMY")
            base_med = float(base.get("median", live_median))
        except Exception:
            base_med = live_median
        drift = (live_median - base_med) / base_med * 100 if base_med else 0.0
        report.append({"route": route, "n": len(vals), "live_median": round(live_median), "baseline_median": round(base_med), "drift_pct": round(drift, 1), "status": "DRIFT" if abs(drift) > 20 else "OK"})
    drifting = [r for r in report if r["status"] == "DRIFT"]
    ctx.metric("drift.routes_checked", len(report))
    ctx.metric("drift.routes_drifting", len(drifting))
    ctx.log(f"Checked {len(report)} routes · {len(drifting)} drifting > 20%")
    return {"routes": report, "drifting": len(drifting)}


# ============================================================================ output
@tool("generate_report", "Compose an engineering report (markdown) from everything measured in this run.", "reporting", est_seconds=2)
async def generate_report(ctx: ToolContext, goal: str = "", **_: Any) -> dict[str, Any]:
    m = ctx.metrics
    lines = [f"# Forge run report — {datetime.now(UTC).strftime('%Y-%m-%d %H:%M UTC')}", "", f"**Goal:** {goal or 'n/a'}", "", "## Scorecard", "", "| Area | Metric | Value |", "|---|---|---|"]
    for k in sorted(m):
        area, _, name = k.partition(".")
        lines.append(f"| {area} | {name} | {m[k]} |")
    lines += ["", "## Highlights", ""]
    if "lm.exact_match" in m:
        lines.append(f"- TravelOps-LM exact-match **{m['lm.exact_match']:.1%}**, entity F1 **{m['lm.entity_f1']:.1%}**, p50 latency {m['lm.latency_p50_ms']} ms — structured understanding is production-grade at zero API cost.")
    if "ranker.candidate_ndcg_at_3" in m:
        delta = m["ranker.candidate_ndcg_at_3"] - m.get("ranker.production_ndcg_at_3", 0)
        lines.append(f"- Candidate ranker NDCG@3 {m['ranker.candidate_ndcg_at_3']:.4f} ({'+' if delta >= 0 else ''}{delta:.4f} vs production).")
    if "rag.precision_at_3" in m:
        lines.append(f"- RAG precision@3 {m['rag.precision_at_3']:.2f}, MRR {m.get('rag.mrr', 0):.2f}, faithfulness {m.get('rag.faithfulness', 0):.2f}.")
    if "drift.routes_drifting" in m:
        lines.append(f"- Fare drift: {m['drift.routes_drifting']} of {m['drift.routes_checked']} routes moved > 20% from baseline.")
    if "latency.understand_p95_ms" in m:
        lines.append(f"- Understanding path p95 {m['latency.understand_p95_ms']} ms; provider search {m.get('latency.provider_search_ms')} ms.")
    lines += ["", "## Log", "", "```"] + ctx.logs[-40:] + ["```"]
    md = "\n".join(lines)
    ctx.artifacts["report_md"] = md
    ctx.log("Report generated")
    return {"report_md": md, "metrics": m}


@tool("propose_improvements", "Turn findings into concrete, HITL-gated improvement proposals.", "governance", est_seconds=2)
async def propose_improvements(ctx: ToolContext, **_: Any) -> dict[str, Any]:
    from app.agents.hitl import hitl_manager

    m = ctx.metrics
    proposals: list[dict[str, Any]] = []

    def add(title: str, why: str, action: str, risk: str, details: dict[str, Any], impact: str):
        proposals.append({"title": title, "why": why, "action": action, "risk": risk, "details": details, "impact": impact})

    cand = ctx.artifacts.get("ranker_candidate")
    if cand and cand["ndcg_at_3"] >= cand["production_ndcg_at_3"] - 1e-9:
        add("Promote candidate ranker to production", f"Candidate NDCG@3 {cand['ndcg_at_3']:.4f} ≥ production {cand['production_ndcg_at_3']:.4f} on the golden set.", "promote_model", "MEDIUM", {"registry_id": cand["registry_id"], "version": cand["version"]}, "Better-ranked offers → higher conversion; rollback is one click.")
    elif cand:
        add("Archive under-performing candidate ranker", f"Candidate NDCG@3 {cand['ndcg_at_3']:.4f} < production.", "archive_model", "LOW", {"registry_id": cand["registry_id"]}, "Keeps the registry clean.")
    if m.get("rag.precision_at_3", 1.0) < 0.8:
        add("Reduce chunk size to 350 tokens and enable reranking", f"RAG precision@3 is {m.get('rag.precision_at_3'):.2f} (< 0.80 target).", "update_config", "LOW", {"RAG_CHUNK_SIZE": 350, "RAG_RERANK": True}, "Expected +5–10 pts precision on fare-rule questions.")
    if m.get("lm.exact_match") is not None and m["lm.exact_match"] < 0.9:
        add("Schedule TravelOps-LM continued pre-training (+15 min)", f"Exact match {m['lm.exact_match']:.1%} < 90% target.", "schedule_training", "LOW", {"minutes": 15}, "Fewer rule-engine fallbacks.")
    if m.get("drift.routes_drifting", 0) > 0:
        add("Refresh fare-intelligence baselines from live bookings", f"{m['drift.routes_drifting']} routes drifted > 20%.", "refresh_baselines", "LOW", {"routes": m["drift.routes_drifting"]}, "Fare anomaly labels (DEAL/SURGE) stay trustworthy.")
    if m.get("latency.understand_p95_ms", 0) > 250:
        add("Enable KV-cache warm pool for TravelOps-LM", f"p95 understanding latency {m['latency.understand_p95_ms']} ms > 250 ms.", "update_config", "LOW", {"LM_WARM_POOL": 2}, "Sub-100 ms p95.")
    if not proposals:
        add("No changes recommended", "All measured metrics are within targets.", "noop", "LOW", {}, "—")
    created = []
    titles = {p["title"] for p in proposals}
    for old in hitl_manager.list_pending_actions(action_type="APPLY_IMPROVEMENT"):
        if old.summary in titles:  # a newer run re-measured this; supersede the stale proposal
            try:
                hitl_manager.reject_action(old.action_id, "forge", f"Superseded by run {ctx.run_id}")
            except Exception:
                pass
    for p in proposals:
        if p["action"] == "noop":
            created.append({**p, "hitl_action_id": None})
            continue
        act = hitl_manager.create_pending_action(action_type="APPLY_IMPROVEMENT", summary=p["title"], details={**p["details"], "action": p["action"], "why": p["why"], "impact": p["impact"], "forge_run_id": ctx.run_id}, risk_level=p["risk"], ttl_minutes=24 * 60)
        created.append({**p, "hitl_action_id": act.action_id})
        ctx.emit("proposal", {**p, "hitl_action_id": act.action_id})
    ctx.artifacts["proposals"] = created
    ctx.log(f"{len(created)} improvement proposal(s) queued for human approval")
    return {"proposals": created}


@tool("promote_model", "Promote a registry candidate to production (archives the previous production entry).", "governance", risk="HIGH", est_seconds=2, inputs={"registry_id": "model registry entry id"}, requires_approval=True)
async def promote_model(ctx: ToolContext, registry_id: str, **_: Any) -> dict[str, Any]:
    import shutil

    from app.ml import ranker as rmod

    async with AsyncSessionLocal() as s:
        entry = await s.get(ModelRegistryEntry, registry_id)
        if not entry:
            raise LookupError("registry entry not found")
        prods = (await s.execute(select(ModelRegistryEntry).where(ModelRegistryEntry.model_name == entry.model_name, ModelRegistryEntry.stage == "production"))).scalars().all()
        for p in prods:
            p.stage = "archived"
        entry.stage = "production"
        await s.commit()
        path, version = entry.artifact_path, entry.version
    if path and Path(path).exists():
        prod_path = rmod.flight_ranker.model_path
        shutil.copy(path, prod_path)
        rmod.flight_ranker._load_or_train_model()
    ctx.log(f"Promoted {version} to production")
    return {"promoted": version}


def list_tools() -> list[dict[str, Any]]:
    return [t.to_dict() for t in REGISTRY.values()]


logger.info(f"Forge registry loaded with {len(REGISTRY)} tools")
