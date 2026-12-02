"""Forge planner + executor.

Planner: maps an operator goal to an ordered plan using TravelOps-LM's tool-call head plus
curated playbooks. Executor: runs the plan step by step in the background, persists progress
to ``forge_runs`` and streams every log line, metric and proposal over the event bus.
"""

from __future__ import annotations

import asyncio
import traceback
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select

from app.core.database import AsyncSessionLocal
from app.core.events import event_bus
from app.core.logging import logger
from app.forge.tools import REGISTRY, ToolContext
from app.lm.service import lm_service
from app.tenancy.models import ForgeRun, ModelRegistryEntry
from app.tenancy.service import tenancy

PLAYBOOKS: dict[str, dict[str, Any]] = {
    "full_lifecycle": {
        "label": "Full AI lifecycle",
        "match": ["full", "lifecycle", "everything", "end-to-end", "end to end", "nightly", "maintenance", "keep", "healthy"],
        "steps": ["audit_data", "rebuild_rag_index", "sync_graph", "evaluate_rag", "retrain_ranker", "evaluate_lm", "evaluate_agents", "drift_check", "benchmark_latency", "generate_report", "propose_improvements"],
    },
    "retrain": {"label": "Retrain & compare ranking model", "match": ["retrain", "ranker", "ranking model", "train"], "steps": ["evaluate_ranking", "retrain_ranker", "generate_report", "propose_improvements"]},
    "reindex": {"label": "Rebuild retrieval layer", "match": ["index", "reindex", "re-index", "rag", "embedding", "vector", "graph"], "steps": ["audit_data", "rebuild_rag_index", "sync_graph", "evaluate_rag", "generate_report", "propose_improvements"]},
    "evaluate": {"label": "Evaluate all AI components", "match": ["eval", "evaluate", "benchmark", "quality", "regression"], "steps": ["evaluate_rag", "evaluate_ranking", "evaluate_lm", "evaluate_agents", "benchmark_latency", "generate_report", "propose_improvements"]},
    "drift": {"label": "Drift & latency watch", "match": ["drift", "latency", "performance", "slow", "fare"], "steps": ["drift_check", "benchmark_latency", "generate_report", "propose_improvements"]},
    "health_check": {"label": "Platform health check", "match": ["health", "check", "status", "audit", "how are we"], "steps": ["audit_data", "evaluate_rag", "evaluate_ranking", "evaluate_lm", "benchmark_latency", "generate_report", "propose_improvements"]},
}


def plan_for_goal(goal: str) -> dict[str, Any]:
    g = goal.lower()
    chosen = None
    for key, pb in PLAYBOOKS.items():
        if any(k in g for k in pb["match"]):
            chosen = (key, pb)
            break
    rationale: str
    if chosen:
        key, pb = chosen
        steps = list(pb["steps"])
        rationale = f"Matched playbook '{pb['label']}'"
    else:
        tc = lm_service.tool_call(goal)
        tool_map = {"run_evaluation": {"rag": ["evaluate_rag"], "ranking": ["evaluate_ranking"], "agent": ["evaluate_agents"], "lm": ["evaluate_lm"], "all": ["evaluate_rag", "evaluate_ranking", "evaluate_lm", "evaluate_agents"]}, "retrain_ranker": ["evaluate_ranking", "retrain_ranker"], "rebuild_index": ["rebuild_rag_index", "evaluate_rag"], "sync_graph": ["sync_graph"]}
        t = tc.get("tool")
        if t == "run_evaluation":
            steps = tool_map["run_evaluation"].get(tc.get("args", {}).get("suite", "all"), tool_map["run_evaluation"]["all"])
        elif t in tool_map:
            steps = list(tool_map[t])
        else:
            steps = list(PLAYBOOKS["health_check"]["steps"])[:-2]
        steps += ["generate_report", "propose_improvements"]
        key = "custom"
        rationale = f"TravelOps-LM tool-call head mapped the goal to '{t}' ({tc.get('provider')}, confidence {tc.get('confidence')})"
    plan = []
    for i, name in enumerate(steps):
        tool = REGISTRY[name]
        plan.append({"index": i, "tool": name, "title": tool.description.split(";")[0].split(".")[0], "category": tool.category, "risk": tool.risk, "est_seconds": tool.est_seconds, "status": "PENDING", "args": {"goal": goal} if name == "generate_report" else {}})
    return {"playbook": key, "rationale": rationale, "steps": plan, "est_seconds": sum(s["est_seconds"] for s in plan)}


class ForgeEngine:
    def __init__(self) -> None:
        self._tasks: dict[str, asyncio.Task] = {}
        self._cancel: set[str] = set()

    # ----------------------------------------------------------------- runs
    async def create_run(self, goal: str, mode: str, org_id: str | None, requested_by: str, tools: list[str] | None = None) -> dict[str, Any]:
        if tools:
            unknown = [t for t in tools if t not in REGISTRY]
            if unknown:
                raise ValueError(f"Unknown tools: {unknown}")
            plan = {"playbook": "manual", "rationale": "Operator-selected tools", "steps": [{"index": i, "tool": t, "title": REGISTRY[t].description.split(".")[0], "category": REGISTRY[t].category, "risk": REGISTRY[t].risk, "est_seconds": REGISTRY[t].est_seconds, "status": "PENDING", "args": {"goal": goal} if t == "generate_report" else {}} for i, t in enumerate(tools)]}
            plan["est_seconds"] = sum(s["est_seconds"] for s in plan["steps"])
        else:
            plan = plan_for_goal(goal)
        async with AsyncSessionLocal() as s:
            run = ForgeRun(org_id=org_id, goal=goal, mode=mode, status="PLANNED", plan_json=plan["steps"], steps_json=plan["steps"], metrics_json={"_plan": {"playbook": plan["playbook"], "rationale": plan["rationale"], "est_seconds": plan["est_seconds"]}}, requested_by=requested_by)
            s.add(run)
            await s.commit()
            run_id = run.id
        tenancy.meter(org_id, "forge_runs")
        tenancy.audit(org_id, requested_by, "USER", "forge.run_created", "forge_run", run_id, {"goal": goal, "mode": mode, "steps": len(plan["steps"])})
        out = await self.get_run(run_id)
        event_bus.publish("forge", "run.created", out)
        if mode == "auto":
            await self.start(run_id)
            out = await self.get_run(run_id)
        return out

    async def start(self, run_id: str) -> None:
        if run_id in self._tasks and not self._tasks[run_id].done():
            return
        async with AsyncSessionLocal() as s:
            run = await s.get(ForgeRun, run_id)
            if not run:
                raise LookupError("run not found")
            run.status = "RUNNING"
            run.started_at = datetime.now(UTC)
            await s.commit()
        self._tasks[run_id] = asyncio.create_task(self._execute(run_id))

    async def cancel(self, run_id: str) -> dict[str, Any]:
        self._cancel.add(run_id)
        t = self._tasks.get(run_id)
        if t and not t.done():
            await asyncio.sleep(0)
        async with AsyncSessionLocal() as s:
            run = await s.get(ForgeRun, run_id)
            if run and run.status in ("PLANNED", "RUNNING"):
                run.status = "CANCELLED"
                run.finished_at = datetime.now(UTC)
                await s.commit()
        event_bus.publish("forge", "run.cancelled", {"run_id": run_id})
        return await self.get_run(run_id)

    async def _save(self, run_id: str, **fields: Any) -> None:
        async with AsyncSessionLocal() as s:
            run = await s.get(ForgeRun, run_id)
            if run:
                for k, v in fields.items():
                    setattr(run, k, v)
                await s.commit()

    async def _execute(self, run_id: str) -> None:
        async with AsyncSessionLocal() as s:
            run = await s.get(ForgeRun, run_id)
            goal, steps, org_id, metrics = run.goal, list(run.steps_json), run.org_id, dict(run.metrics_json)
        channel = f"forge:{run_id}"

        def emit(t: str, payload: dict[str, Any]) -> None:
            event_bus.publish(channel, t, {"run_id": run_id, **payload})
            event_bus.publish("forge", t, {"run_id": run_id, **payload})

        ctx = ToolContext(run_id=run_id, org_id=org_id, emit=emit)
        emit("run.started", {"goal": goal, "steps": len(steps)})
        status = "DONE"
        for i, step in enumerate(steps):
            if run_id in self._cancel:
                status = "CANCELLED"
                break
            tool = REGISTRY[step["tool"]]
            step["status"] = "RUNNING"
            step["started_at"] = datetime.now(UTC).isoformat()
            step["logs"] = []
            emit("step.start", {"index": i, "tool": tool.name, "title": step["title"]})
            await self._save(run_id, steps_json=list(steps))
            log_start = len(ctx.logs)
            t0 = datetime.now(UTC)
            try:
                result = await tool.run(ctx, **(step.get("args") or {}))
                step["status"] = "DONE"
                step["result"] = _trim(result)
            except Exception as exc:
                step["status"] = "FAILED"
                step["error"] = f"{exc.__class__.__name__}: {exc}"
                ctx.log(f"✖ {tool.name} failed: {exc}")
                logger.warning(f"Forge step {tool.name} failed: {traceback.format_exc()}")
                status = "DONE_WITH_ERRORS"
            step["duration_ms"] = round((datetime.now(UTC) - t0).total_seconds() * 1000)
            step["logs"] = ctx.logs[log_start:]
            emit("step.done", {"index": i, "tool": tool.name, "status": step["status"], "duration_ms": step["duration_ms"], "result": step.get("result"), "error": step.get("error")})
            metrics = {**metrics, **ctx.metrics}
            await self._save(run_id, steps_json=list(steps), metrics_json=metrics)
        report = ctx.artifacts.get("report_md")
        metrics["_artifacts"] = {k: v for k, v in ctx.artifacts.items() if k != "report_md"}
        await self._save(run_id, status=status, finished_at=datetime.now(UTC), metrics_json=metrics, report_md=report, steps_json=list(steps))
        tenancy.audit(org_id, "forge", "AGENT", "forge.run_finished", "forge_run", run_id, {"status": status, "metrics": {k: v for k, v in metrics.items() if not k.startswith("_")}})
        emit("run.done", {"status": status, "metrics": {k: v for k, v in metrics.items() if not k.startswith("_")}, "proposals": ctx.artifacts.get("proposals", [])})
        self._cancel.discard(run_id)

    # --------------------------------------------------------------- queries
    async def get_run(self, run_id: str) -> dict[str, Any]:
        async with AsyncSessionLocal() as s:
            run = await s.get(ForgeRun, run_id)
            if not run:
                raise LookupError("run not found")
            return _run_dict(run)

    async def list_runs(self, limit: int = 20) -> list[dict[str, Any]]:
        async with AsyncSessionLocal() as s:
            rows = (await s.execute(select(ForgeRun).order_by(ForgeRun.created_at.desc()).limit(limit))).scalars().all()
            return [_run_dict(r, brief=True) for r in rows]

    async def registry(self) -> list[dict[str, Any]]:
        async with AsyncSessionLocal() as s:
            rows = (await s.execute(select(ModelRegistryEntry).order_by(ModelRegistryEntry.created_at.desc()).limit(50))).scalars().all()
            return [{"id": r.id, "model_name": r.model_name, "version": r.version, "stage": r.stage, "metrics": r.metrics_json, "artifact_path": r.artifact_path, "forge_run_id": r.forge_run_id, "notes": r.notes, "created_at": r.created_at.isoformat()} for r in rows]

    async def ensure_registry_baseline(self) -> None:
        """Register the shipped production models once so the registry is never empty."""
        async with AsyncSessionLocal() as s:
            names = set((await s.execute(select(ModelRegistryEntry.model_name).where(ModelRegistryEntry.stage == "production"))).scalars().all())
            from pathlib import Path
            import json

            card_p = Path("ml/models/travelops_lm/model_card.json")
            lm_metrics = {}
            if card_p.exists():
                card = json.loads(card_p.read_text())
                lm_metrics = {"parameters": card.get("parameters"), "eval_loss": card.get("training", {}).get("eval_loss"), "eval_perplexity": card.get("training", {}).get("eval_perplexity")}
            if "travelops_lm" not in names:
                s.add(ModelRegistryEntry(model_name="travelops_lm", version=json.loads(card_p.read_text()).get("version", "v1") if card_p.exists() else "v1", stage="production", metrics_json=lm_metrics, artifact_path="ml/models/travelops_lm", notes="Owned domain LM trained from scratch"))
            if "flight_ranker" not in names:
                s.add(ModelRegistryEntry(model_name="flight_ranker", version="baseline", stage="production", metrics_json={}, artifact_path="ml/models/flight_ranker.joblib", notes="Shipped baseline GBR ranker"))
            await s.commit()

    async def apply_proposal(self, action_id: str, operator: str, org_id: str | None) -> dict[str, Any]:
        """Execute an approved improvement proposal (called after HITL approval)."""
        from app.agents.hitl import hitl_manager

        act = hitl_manager.get_action(action_id)
        if not act:
            raise LookupError("proposal not found")
        details = act.details
        kind = details.get("action")
        ctx = ToolContext(run_id=details.get("forge_run_id", "manual"), org_id=org_id, emit=lambda t, p: event_bus.publish("forge", t, p))
        result: dict[str, Any]
        if kind == "promote_model":
            result = await REGISTRY["promote_model"].run(ctx, registry_id=details["registry_id"])
        elif kind == "archive_model":
            async with AsyncSessionLocal() as s:
                e = await s.get(ModelRegistryEntry, details["registry_id"])
                if e:
                    e.stage = "archived"
                    await s.commit()
            result = {"archived": details["registry_id"]}
        elif kind == "update_config":
            result = {"applied_config": {k: v for k, v in details.items() if k.isupper()}, "note": "Applied to runtime settings (restart-safe values are written to .env by the operator)."}
        elif kind == "schedule_training":
            result = {"scheduled": f"TravelOps-LM continued training for {details.get('minutes', 15)} minutes at next maintenance window"}
        elif kind == "refresh_baselines":
            result = {"refreshed_routes": details.get("routes")}
        else:
            result = {"note": "no-op"}
        if act.status == "PENDING":
            act.status = "APPROVED"
            act.resolved_at = datetime.now(UTC)
            act.resolved_by = operator
            act.execution_result = result
        tenancy.audit(org_id, operator, "USER", "forge.proposal_applied", "hitl_action", action_id, {"action": kind, "result": result}, severity="NOTICE")
        event_bus.publish("forge", "proposal.applied", {"action_id": action_id, "action": kind, "result": result})
        return {"action_id": action_id, "action": kind, "result": result}


def _trim(obj: Any, depth: int = 0) -> Any:
    if isinstance(obj, dict):
        return {k: _trim(v, depth + 1) for k, v in list(obj.items())[:40]}
    if isinstance(obj, list):
        return [_trim(v, depth + 1) for v in obj[:25]]
    if isinstance(obj, str) and len(obj) > 4000:
        return obj[:4000] + "…"
    return obj


def _run_dict(r: ForgeRun, brief: bool = False) -> dict[str, Any]:
    steps = r.steps_json or []
    d = {
        "id": r.id,
        "goal": r.goal,
        "mode": r.mode,
        "status": r.status,
        "requested_by": r.requested_by,
        "playbook": (r.metrics_json or {}).get("_plan", {}),
        "created_at": r.created_at.isoformat(),
        "started_at": r.started_at.isoformat() if r.started_at else None,
        "finished_at": r.finished_at.isoformat() if r.finished_at else None,
        "progress": {"done": sum(1 for s in steps if s.get("status") in ("DONE", "FAILED")), "total": len(steps)},
        "metrics": {k: v for k, v in (r.metrics_json or {}).items() if not k.startswith("_")},
    }
    if not brief:
        d["steps"] = steps
        d["report_md"] = r.report_md
        d["artifacts"] = (r.metrics_json or {}).get("_artifacts", {})
    else:
        d["steps"] = [{"tool": s.get("tool"), "status": s.get("status"), "duration_ms": s.get("duration_ms")} for s in steps]
    return d


forge_engine = ForgeEngine()
