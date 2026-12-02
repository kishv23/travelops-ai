"""Forge — AI Engineering Agent endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.agents.hitl import hitl_manager
from app.core.api_response import ApiResponse, api_success
from app.core.events import event_bus
from app.forge.engine import PLAYBOOKS, forge_engine, plan_for_goal
from app.forge.tools import list_tools
from app.tenancy.deps import get_principal, require_role
from app.tenancy.service import Principal

router = APIRouter()


class RunRequest(BaseModel):
    goal: str = Field(..., min_length=3, max_length=500, examples=["Run the full AI lifecycle and tell me what to improve"])
    mode: str = Field("auto", pattern="^(auto|plan_only)$")
    tools: list[str] | None = Field(None, description="Explicit tool list (skips the planner)")


class ProposalDecision(BaseModel):
    operator_id: str = "ops-manager"
    notes: str | None = None


@router.get("/capabilities", response_model=ApiResponse[dict[str, Any]], summary="Tool registry & playbooks")
async def capabilities() -> ApiResponse[dict[str, Any]]:
    return api_success({"tools": list_tools(), "playbooks": [{"id": k, "label": v["label"], "steps": v["steps"], "triggers": v["match"][:4]} for k, v in PLAYBOOKS.items()]}, "Forge capabilities")


@router.post("/plan", response_model=ApiResponse[dict[str, Any]], summary="Preview the plan for a goal without running it")
async def plan(req: RunRequest) -> ApiResponse[dict[str, Any]]:
    return api_success(plan_for_goal(req.goal), "Plan")


@router.get("/runs", response_model=ApiResponse[list[dict[str, Any]]], summary="Recent runs")
async def runs(limit: int = Query(20, ge=1, le=100), _: Principal = Depends(get_principal)) -> ApiResponse[list[dict[str, Any]]]:
    out = await forge_engine.list_runs(limit)
    return api_success(out, f"{len(out)} runs", total=len(out))


@router.post("/runs", response_model=ApiResponse[dict[str, Any]], status_code=201, summary="Create (and in auto mode start) a run")
async def create_run(req: RunRequest, p: Principal = Depends(require_role("OPERATOR"))) -> ApiResponse[dict[str, Any]]:
    try:
        out = await forge_engine.create_run(req.goal, req.mode, p.org_id, p.email or p.full_name or "operator", req.tools)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return api_success(out, "Run started" if req.mode == "auto" else "Plan ready for approval", status_code=201)


@router.get("/stream", summary="Global Forge SSE feed")
async def global_stream(request: Request, replay: int = Query(20, ge=0, le=200)):
    async def gen():
        async for evt in event_bus.subscribe("forge", replay=replay):
            if await request.is_disconnected():
                break
            yield evt.sse

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/registry", response_model=ApiResponse[list[dict[str, Any]]], summary="Model registry")
async def registry(_: Principal = Depends(get_principal)) -> ApiResponse[list[dict[str, Any]]]:
    await forge_engine.ensure_registry_baseline()
    return api_success(await forge_engine.registry(), "Model registry")


@router.get("/proposals", response_model=ApiResponse[list[dict[str, Any]]], summary="Pending improvement proposals (HITL)")
async def proposals(_: Principal = Depends(get_principal)) -> ApiResponse[list[dict[str, Any]]]:
    items = [a.model_dump(mode="json") for a in hitl_manager.list_pending_actions(action_type="APPLY_IMPROVEMENT")]
    return api_success(items, f"{len(items)} proposals pending")


@router.post("/proposals/{action_id}/approve", response_model=ApiResponse[dict[str, Any]], summary="Approve and apply an improvement proposal")
async def approve_proposal(action_id: str, req: ProposalDecision, p: Principal = Depends(require_role("ADMIN"))) -> ApiResponse[dict[str, Any]]:
    try:
        return api_success(await forge_engine.apply_proposal(action_id, req.operator_id, p.org_id), "Proposal applied")
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.post("/proposals/{action_id}/reject", response_model=ApiResponse[dict[str, Any]], summary="Reject an improvement proposal")
async def reject_proposal(action_id: str, req: ProposalDecision, p: Principal = Depends(require_role("ADMIN"))) -> ApiResponse[dict[str, Any]]:
    try:
        res = hitl_manager.reject_action(action_id, req.operator_id, req.notes or "Rejected")
    except Exception as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return api_success(res.model_dump(mode="json"), "Proposal rejected")


@router.get("/runs/{run_id}", response_model=ApiResponse[dict[str, Any]], summary="Run detail with steps, logs, metrics, report")
async def run_detail(run_id: str, _: Principal = Depends(get_principal)) -> ApiResponse[dict[str, Any]]:
    try:
        return api_success(await forge_engine.get_run(run_id), "Run")
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.get("/runs/{run_id}/stream", summary="Per-run SSE stream")
async def run_stream(run_id: str, request: Request, replay: int = Query(50, ge=0, le=200)):
    async def gen():
        async for evt in event_bus.subscribe(f"forge:{run_id}", replay=replay):
            if await request.is_disconnected():
                break
            yield evt.sse

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/runs/{run_id}/approve", response_model=ApiResponse[dict[str, Any]], summary="Start a plan_only run")
async def approve_run(run_id: str, p: Principal = Depends(require_role("OPERATOR"))) -> ApiResponse[dict[str, Any]]:
    try:
        await forge_engine.start(run_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return api_success(await forge_engine.get_run(run_id), "Run started")


@router.post("/runs/{run_id}/cancel", response_model=ApiResponse[dict[str, Any]], summary="Cancel a run")
async def cancel_run(run_id: str, _: Principal = Depends(require_role("OPERATOR"))) -> ApiResponse[dict[str, Any]]:
    return api_success(await forge_engine.cancel(run_id), "Run cancelled")
