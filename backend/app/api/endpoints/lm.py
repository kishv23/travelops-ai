"""TravelOps-LM endpoints: model card, structured heads, generation, providers, evaluation."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, BackgroundTasks, HTTPException
from pydantic import BaseModel, Field

from app.core.api_response import ApiResponse, api_success
from app.lm.router import llm_router
from app.lm.service import lm_service

router = APIRouter()


class GenerateRequest(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=2000)
    task: str = Field("chat", description="understand | triage | policy | tool_call | chat")
    max_new_tokens: int = Field(96, ge=1, le=200)
    temperature: float = Field(0.0, ge=0.0, le=1.5)


class UnderstandRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=1000)


class TriageRequest(BaseModel):
    event: dict[str, Any]


class PolicyRequest(BaseModel):
    question: str
    facts: list[str] = Field(default_factory=list)


class FreeformRequest(BaseModel):
    prompt: str
    system: str = "You are TravelOps AI, a precise travel operations assistant."
    max_tokens: int = Field(300, ge=16, le=1500)


@router.get("/model-card", response_model=ApiResponse[dict[str, Any]], summary="TravelOps-LM model card")
async def model_card() -> ApiResponse[dict[str, Any]]:
    return api_success(lm_service.model_card(), "TravelOps-LM model card")


@router.get("/providers", response_model=ApiResponse[dict[str, Any]], summary="Model router chain and availability")
async def providers() -> ApiResponse[dict[str, Any]]:
    return api_success(
        {
            "providers": llm_router.providers(),
            "routing": {
                "structured_tasks": "travelops_lm",
                "freeform_chain": llm_router.freeform_chain(),
                "freeform_active": llm_router.route("freeform"),
            },
        },
        "Model router status",
    )


@router.post("/understand", response_model=ApiResponse[dict[str, Any]], summary="Intent + entity extraction (structured head)")
async def understand(req: UnderstandRequest) -> ApiResponse[dict[str, Any]]:
    return api_success(lm_service.understand(req.text), "Query understood")


@router.post("/triage", response_model=ApiResponse[dict[str, Any]], summary="Disruption triage (structured head)")
async def triage(req: TriageRequest) -> ApiResponse[dict[str, Any]]:
    return api_success(lm_service.triage(req.event), "Event triaged")


@router.post("/tool-call", response_model=ApiResponse[dict[str, Any]], summary="Operator instruction → tool call")
async def tool_call(req: UnderstandRequest) -> ApiResponse[dict[str, Any]]:
    return api_success(lm_service.tool_call(req.text), "Tool call generated")


@router.post("/policy", response_model=ApiResponse[dict[str, Any]], summary="Grounded policy answer from supplied facts")
async def policy(req: PolicyRequest) -> ApiResponse[dict[str, Any]]:
    return api_success(lm_service.policy_answer(req.question, req.facts), "Grounded answer generated")


@router.post("/generate", response_model=ApiResponse[dict[str, Any]], summary="Raw generation from TravelOps-LM")
async def generate(req: GenerateRequest) -> ApiResponse[dict[str, Any]]:
    try:
        return api_success(lm_service.generate(req.prompt, req.task, req.max_new_tokens, req.temperature), "Generated")
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/freeform", response_model=ApiResponse[dict[str, Any]], summary="Free-form completion via the router chain")
async def freeform(req: FreeformRequest) -> ApiResponse[dict[str, Any]]:
    return api_success(llm_router.complete_freeform(req.prompt, req.system, req.max_tokens), "Completed")


@router.get("/eval", response_model=ApiResponse[dict[str, Any]], summary="Latest TravelOps-LM evaluation report")
async def eval_report() -> ApiResponse[dict[str, Any]]:
    p = Path("data/evaluation/lm_eval_report.json")
    if not p.exists():
        return api_success({"status": "not_evaluated"}, "No evaluation report yet")
    return api_success(json.loads(p.read_text()), "Evaluation report")


def _run_eval() -> None:
    from app.lm.evaluate import evaluate

    rt = lm_service.runtime
    if rt is None:
        return
    rep = evaluate(rt, "data/lm/eval.jsonl", limit=200)
    Path("data/evaluation").mkdir(parents=True, exist_ok=True)
    Path("data/evaluation/lm_eval_report.json").write_text(json.dumps(rep, indent=2))


@router.post("/eval/run", response_model=ApiResponse[dict[str, Any]], summary="Run the TravelOps-LM evaluation suite")
async def run_eval(background: BackgroundTasks) -> ApiResponse[dict[str, Any]]:
    if not lm_service.available:
        raise HTTPException(status_code=503, detail="TravelOps-LM weights not loaded")
    if not Path("data/lm/eval.jsonl").exists():
        raise HTTPException(status_code=404, detail="data/lm/eval.jsonl missing — run app.lm.data_gen")
    background.add_task(_run_eval)
    return api_success({"status": "started"}, "Evaluation started in background")


@router.post("/reload", response_model=ApiResponse[dict[str, Any]], summary="Reload weights from disk")
async def reload_weights() -> ApiResponse[dict[str, Any]]:
    ok = lm_service.reload()
    return api_success({"loaded": ok}, "Reloaded" if ok else "Weights not found; rule engine active")
