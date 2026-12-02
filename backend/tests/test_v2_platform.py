"""Tests for TravelOps AI v2: TravelOps-LM, model router, security primitives, event bus,
Forge planner and the v2 HTTP surface. DB-backed endpoints are skipped when PostgreSQL is
not reachable so the suite stays green on a laptop without Docker."""

from __future__ import annotations

import asyncio
import json
import socket
import time

import pytest

from app.core.events import EventBus
from app.forge.engine import PLAYBOOKS, plan_for_goal
from app.forge.tools import REGISTRY
from app.lm.data_gen import CorpusGenerator, format_example, format_prompt
from app.lm.service import LMService, RuleEngine
from app.lm.tokenizer import BPETokenizer
from app.tenancy import plans
from app.tenancy.security import create_jwt, decode_jwt, generate_api_key, hash_api_key, hash_password, verify_password


def _postgres_up() -> bool:
    try:
        with socket.create_connection(("localhost", 5432), timeout=0.5):
            return True
    except OSError:
        return False


needs_db = pytest.mark.skipif(not _postgres_up(), reason="PostgreSQL not reachable")


# --------------------------------------------------------------------- corpus
def test_corpus_is_deterministic_and_well_formed():
    a = [e.to_record() for e in CorpusGenerator(3).generate(200)]
    b = [e.to_record() for e in CorpusGenerator(3).generate(200)]
    assert a == b
    tasks = {r["task"] for r in a}
    assert tasks == {"understand", "triage", "policy", "tool_call"}
    for r in a:
        if r["task"] != "policy":
            json.loads(r["target"])  # structured targets must be valid JSON


def test_triage_targets_follow_policy():
    gen = CorpusGenerator(11)
    for _ in range(300):
        ex = gen.triage()
        t = ex.meta
        if "event=CANCELLATION" in ex.prompt:
            assert t["severity"] == "CRITICAL" and t["action"] == "REBOOK" and t["needs_human_approval"] is True


# ------------------------------------------------------------------ tokenizer
def test_bpe_tokenizer_roundtrip(tmp_path):
    texts = [format_example(e) for e in CorpusGenerator(5).generate(400)]
    tok = BPETokenizer()
    tok.train(texts, vocab_size=600)
    assert tok.vocab_size == 600
    s = texts[0]
    ids = tok.encode(s)
    assert len(ids) < len(s)  # compression
    assert tok.decode(ids, skip_special=False) == s
    tok.save(tmp_path / "t.json")
    assert BPETokenizer.load(tmp_path / "t.json").encode(s) == ids


# ---------------------------------------------------------------- rule engine
@pytest.mark.parametrize(
    "q,intent,ents",
    [
        ("find flights from mumbai to dubai tomorrow", "flight_search", {"origin": "BOM", "destination": "DXB"}),
        ("my flight AI915 got cancelled, rebook me", "disruption_rebooking", {"flight": "AI915"}),
        ("what is the emirates baggage allowance", "policy_qa", {"airline": "EK", "policy_type": "BAGGAGE"}),
        ("hotels in singapore next week", "hotel_search", {"destination": "SIN"}),
    ],
)
def test_rule_engine_understand(q, intent, ents):
    out = RuleEngine().understand(q)
    assert out["intent"] == intent
    for k, v in ents.items():
        assert out["entities"].get(k) == v


def test_service_falls_back_to_rules_without_weights(tmp_path):
    svc = LMService(model_dir=str(tmp_path / "missing"))
    r = svc.understand("search delhi to london next week")
    assert r["provider"] == "rules"
    assert r["entities"]["origin"] == "DEL" and r["entities"]["destination"] == "LHR"
    t = svc.triage({"event_type": "CANCELLATION", "hours_to_departure": 1})
    assert t["severity"] == "CRITICAL" and t["priority"] == "P0"
    assert svc.tool_call("retrain the ranking model")["tool"] == "retrain_ranker"
    assert svc.model_card()["status"] == "rules_only"


def test_trained_model_produces_valid_json_when_present():
    from app.lm.service import lm_service

    if not lm_service.available:
        pytest.skip("TravelOps-LM weights not present")
    rt = lm_service.runtime
    text, n, conf = rt.complete(format_prompt("understand", "find flights from mumbai to dubai tomorrow"), 80)
    data = json.loads(text)
    assert data["intent"] == "flight_search"
    assert data["entities"]["origin"] == "BOM" and data["entities"]["destination"] == "DXB"
    assert 0 < conf <= 1 and n > 5


# ------------------------------------------------------------------ security
def test_password_hashing():
    h = hash_password("s3cret-pass")
    assert verify_password("s3cret-pass", h)
    assert not verify_password("wrong", h)
    assert h != hash_password("s3cret-pass")  # salted


def test_jwt_roundtrip_and_tamper_and_expiry():
    tok = create_jwt({"sub": "u1", "org": "o1"})
    assert decode_jwt(tok)["sub"] == "u1"
    h, p, s = tok.split(".")
    assert decode_jwt(f"{h}.{p}x.{s}") is None
    expired = create_jwt({"sub": "u1"}, expires_minutes=-1)
    assert decode_jwt(expired) is None


def test_api_key_generation():
    plain, prefix, hashed = generate_api_key()
    assert plain.startswith("tok_") and plain.startswith(prefix)
    assert hash_api_key(plain) == hashed


def test_plan_catalogue():
    assert plans.limit_for("starter", "members") == 3
    assert plans.limit_for("enterprise", "members") is None
    assert plans.plan("does-not-exist")["name"] == "Starter"


# ----------------------------------------------------------------- event bus
def test_event_bus_history_and_subscribe():
    async def run():
        bus = EventBus(history=5)
        bus.bind_loop(asyncio.get_running_loop())
        got = []

        async def consume():
            async for e in bus.subscribe("x"):
                if e["type"] != "heartbeat":
                    got.append(e)
                    if len(got) == 2:
                        return

        task = asyncio.create_task(consume())
        await asyncio.sleep(0.05)
        bus.publish("x", "a", {"n": 1})
        bus.publish("y", "ignored")
        bus.publish("x", "b", {"n": 2})
        await asyncio.wait_for(task, 2)
        assert [e["type"] for e in got] == ["a", "b"]
        assert len(bus.history("*")) == 3

    asyncio.run(run())


# --------------------------------------------------------------------- forge
@pytest.mark.parametrize(
    "goal,playbook",
    [
        ("Run the full AI lifecycle", "full_lifecycle"),
        ("retrain the ranker please", "retrain"),
        ("re-index the RAG documents", "reindex"),
        ("evaluate for regressions", "evaluate"),
        ("check fare drift", "drift"),
    ],
)
def test_forge_planner_playbooks(goal, playbook):
    plan = plan_for_goal(goal)
    assert plan["playbook"] == playbook
    tools = [s["tool"] for s in plan["steps"]]
    assert tools == PLAYBOOKS[playbook]["steps"]
    assert all(t in REGISTRY for t in tools)
    assert plan["est_seconds"] > 0


def test_forge_planner_uses_lm_tool_head_for_unmatched_goal():
    plan = plan_for_goal("please sync neo4j")
    assert plan["playbook"] in ("custom", "reindex")
    assert plan["steps"][-1]["tool"] == "propose_improvements"


def test_forge_registry_flags_high_risk_tools():
    assert REGISTRY["promote_model"].requires_approval is True
    assert REGISTRY["audit_data"].requires_approval is False


# ------------------------------------------------------------------ http (no DB)
async def test_lm_endpoints(async_client):
    r = await async_client.post("/api/v1/lm/understand", json={"text": "find flights from delhi to doha next week"})
    assert r.status_code == 200
    d = r.json()["data"]
    assert d["intent"] == "flight_search" and d["entities"]["destination"] == "DOH"
    r = await async_client.get("/api/v1/lm/providers")
    names = [p["name"] for p in r.json()["data"]["providers"]]
    assert names[0] == "travelops_lm" and "template" in names
    r = await async_client.post("/api/v1/lm/triage", json={"event": {"event_type": "DELAY", "delay_minutes": 200}})
    assert r.json()["data"]["severity"] == "CRITICAL"


async def test_forge_static_endpoints(async_client):
    r = await async_client.get("/api/v1/forge/capabilities")
    assert r.status_code == 200 and len(r.json()["data"]["tools"]) >= 10
    r = await async_client.post("/api/v1/forge/plan", json={"goal": "retrain the ranking model"})
    assert r.json()["data"]["playbook"] == "retrain"


async def test_plans_and_scenarios(async_client):
    r = await async_client.get("/api/v1/plans")
    assert set(r.json()["data"]["plans"]) == {"starter", "pro", "enterprise"}
    r = await async_client.get("/api/v1/disruptions/scenarios")
    assert "storm_dxb" in r.json()["data"]


# --------------------------------------------------------------------- http (DB)
@needs_db
async def test_register_login_me_and_api_key(async_client):
    from app.core.database import engine

    await engine.dispose()  # pooled asyncpg connections are bound to a previous test's event loop
    email = f"qa{int(time.time() * 1000)}@example.com"
    r = await async_client.post("/api/v1/auth/register", json={"org_name": "QA Travel", "email": email, "full_name": "Q A", "password": "password123"})
    assert r.status_code == 201
    token = r.json()["data"]["token"]
    r = await async_client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r.json()["data"]["org"]["name"] == "QA Travel"
    assert r.json()["data"]["auth_method"] == "jwt"
    r = await async_client.post("/api/v1/auth/login", json={"email": email, "password": "nope-nope"})
    assert r.status_code == 401
    r = await async_client.post("/api/v1/orgs/current/api-keys", json={"name": "ci"}, headers={"Authorization": f"Bearer {token}"})
    key = r.json()["data"]["key"]
    r = await async_client.get("/api/v1/auth/me", headers={"X-API-Key": key})
    assert r.json()["data"]["auth_method"] == "api_key"
