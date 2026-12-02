"""Forge voice endpoints: persona/engine config, conversational turns, neural speech synthesis."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field

from app.core.api_response import ApiResponse, api_success
from app.core.config import settings
from app.core.events import event_bus
from app.tenancy.deps import get_principal
from app.tenancy.service import Principal
from app.voice.agent import TOOL_SPOKEN, voice_agent
from app.voice.tts import piper_engine

router = APIRouter()

PERSONA = {
    "name": "Forge",
    "tagline": "Your AI engineer — calm, precise, a little warm.",
    "style": {"rate": 1.03, "pitch": 0.92, "volume": 1.0},
    # Browser voices tried in order; the first one installed on the user's device wins.
    "preferred_voices": [
        "Microsoft Andrew Online (Natural)",
        "Microsoft Ryan Online (Natural)",
        "Microsoft Guy Online (Natural)",
        "Microsoft Prabhat Online (Natural)",
        "Microsoft Christopher Online (Natural)",
        "Google UK English Male",
        "Google US English",
        "Daniel",
        "Alex",
    ],
    "lang": "en",
    "earcons": True,
    "narration": {
        "tools": TOOL_SPOKEN,
    },
}


class ConverseRequest(BaseModel):
    text: str = Field(..., max_length=1000)
    session_id: str | None = None


class SpeakRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=1200)


@router.get("/config", response_model=ApiResponse[dict[str, Any]], summary="Voice persona and available speech engines")
async def config() -> ApiResponse[dict[str, Any]]:
    piper = piper_engine.status()
    return api_success(
        {
            "persona": {**PERSONA, "name": settings.VOICE_NAME},
            "engines": {
                "recognition": {"name": "browser", "note": "Web Speech API — Chrome and Edge"},
                "synthesis": [
                    {"name": "piper", "available": piper["available"], "detail": piper, "kind": "on-prem neural voice"},
                    {"name": "browser", "available": True, "kind": "device voice with Forge persona"},
                ],
                "active_synthesis": "piper" if piper["available"] else "browser",
            },
        },
        "Voice configuration",
    )


@router.post("/converse", response_model=ApiResponse[dict[str, Any]], summary="One conversational turn with Forge")
async def converse(req: ConverseRequest, p: Principal = Depends(get_principal)) -> ApiResponse[dict[str, Any]]:
    out = await voice_agent.converse(req.text, req.session_id, p.org_id, p.email or p.full_name or "operator")
    return api_success(out, out["intent"] or "ok")


@router.post("/speak", summary="Synthesize speech with the on-prem neural voice (audio/wav)", responses={200: {"content": {"audio/wav": {}}}, 503: {"description": "Neural voice not installed — use browser speech"}})
async def speak(req: SpeakRequest) -> Response:
    if not piper_engine.available:
        raise HTTPException(503, "On-prem neural voice is not installed; the client should use browser speech.")
    try:
        import asyncio

        audio = await asyncio.to_thread(piper_engine.synthesize, req.text)
    except Exception as exc:
        raise HTTPException(503, f"Neural voice failed: {exc}") from exc
    return Response(content=audio, media_type="audio/wav", headers={"Cache-Control": "no-store"})


@router.get("/sessions/{session_id}", response_model=ApiResponse[dict[str, Any]], summary="Conversation history for a voice session")
async def session(session_id: str) -> ApiResponse[dict[str, Any]]:
    s = voice_agent.sessions.get(session_id)
    if not s:
        raise HTTPException(404, "Session not found")
    return api_success({"id": s.id, "turns": s.turns, "pending_confirmation": bool(s.pending)}, "Session")


@router.get("/stream", summary="SSE feed of voice turns (for a second screen / audit)")
async def stream(request: Request, replay: int = Query(0, ge=0, le=50)):
    async def gen():
        async for evt in event_bus.subscribe("voice", replay=replay):
            if await request.is_disconnected():
                break
            yield evt.sse

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
