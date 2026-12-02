"""Tests for the Forge voice agent: intent routing, confirmation safety, speech formatting, TTS slot."""

from __future__ import annotations

import socket

import pytest

from app.lm.service import LMService
from app.voice.agent import ForgeVoiceAgent, for_ear, spoken_inr, spoken_pct
from app.voice.tts import PiperEngine


def _postgres_up() -> bool:
    try:
        with socket.create_connection(("localhost", 5432), timeout=0.5):
            return True
    except OSError:
        return False


needs_db = pytest.mark.skipif(not _postgres_up(), reason="PostgreSQL not reachable")


def test_spoken_formatting():
    assert spoken_pct(0.9625) == "96 percent"
    assert spoken_pct(None) == "not measured yet"
    assert spoken_inr(1_420_000) == "14.2 lakh rupees"
    assert spoken_inr(27_400_000) == "2.7 crore rupees"
    assert spoken_inr(15200) == "15,200 rupees"
    said = for_ear("Candidate NDCG@3 0.9214 ≥ production; 6 routes drifted > 20%; INR 4500, change fee INR 0; 15 kg")
    assert "N-D-C-G at 3" in said and "0.92" in said and "at least" in said
    assert "more than 20 percent" in said and "4,500 rupees," in said and "15 kilos" in said


def test_numeric_fact_check_blocks_invented_amounts():
    facts = ["Emirates date change fee: AED 300 plus fare difference", "Emirates changes permitted up to 24h before departure"]
    assert LMService._unsupported_claims("Emirates charges AED 2500 plus fare difference [1].", facts) == ["2500"]
    assert LMService._unsupported_claims("Emirates charges AED 300; changes up to 24 hours [2].", facts) == []
    assert LMService._unsupported_claims("Emirates charges GBP 300.", facts) == ["GBP"]


def test_piper_slot_reports_missing_model(tmp_path):
    eng = PiperEngine(str(tmp_path / "nope.onnx"))
    st = eng.status()
    assert st["available"] is False and st["model_present"] is False


async def test_help_and_greeting_shapes():
    agent = ForgeVoiceAgent()
    r = await agent.converse("what can you do", None, None, "tester")
    assert r["intent"] == "help" and r["expect_reply"] is True and r["session_id"].startswith("vs_")
    r2 = await agent.converse("thanks forge", r["session_id"], None, "tester")
    assert r2["intent"] == "thanks" and r2["session_id"] == r["session_id"]
    assert len(agent.sessions[r["session_id"]].turns) == 2


async def test_confirmation_can_be_cancelled_without_side_effects():
    agent = ForgeVoiceAgent()
    s = agent.session("vs_test")
    s.pending = {"kind": "rebook", "ids": ["x"], "label": "rebook 1 traveler"}
    r = await agent.converse("no, cancel that", "vs_test", None, "tester")
    assert r["intent"] == "cancelled" and "Nothing was changed" in r["say"]
    assert agent.sessions["vs_test"].pending is None


@needs_db
async def test_voice_endpoints(async_client):
    from app.core.database import engine

    await engine.dispose()
    r = await async_client.get("/api/v1/voice/config")
    d = r.json()["data"]
    assert d["persona"]["name"] and d["engines"]["active_synthesis"] in ("piper", "browser")
    r = await async_client.post("/api/v1/voice/converse", json={"text": "how good is the model"})
    assert r.status_code == 200 and r.json()["data"]["intent"] == "model"
    r = await async_client.post("/api/v1/voice/speak", json={"text": "hello"})
    assert r.status_code in (200, 503)
