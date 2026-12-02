"""Forge voice agent: a spoken, conversational front-end to the whole platform.

Every turn takes a transcript (from speech recognition or typed) and returns:

* ``say``      — what Forge speaks: short, natural, numbers written for the ear
* ``display``  — an optional richer text for the screen
* ``action``   — what happened (run started, proposal applied, …) so the UI can react
* ``expect_reply`` — whether Forge asked a question (hands-free mode re-opens the mic)

Irreversible actions (applying improvements, approving rebookings) are never executed on
the first utterance: Forge reads back what it is about to do and waits for a spoken "yes".
That keeps the human-in-the-loop guarantee intact for voice.
"""

from __future__ import annotations

import re
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from app.agents.hitl import hitl_manager
from app.core.events import event_bus
from app.core.logging import logger
from app.disruptions.service import SCENARIOS, disruption_service
from app.forge.engine import forge_engine, plan_for_goal
from app.lm.service import lm_service
from app.tenancy.service import tenancy

TOOL_SPOKEN = {
    "audit_data": "audit the data",
    "rebuild_rag_index": "rebuild the search index",
    "sync_graph": "sync the knowledge graph",
    "evaluate_rag": "evaluate retrieval quality",
    "retrain_ranker": "retrain the ranking model",
    "evaluate_ranking": "evaluate the ranking model",
    "evaluate_agents": "test the agents",
    "evaluate_lm": "evaluate TravelOps-LM",
    "benchmark_latency": "benchmark latency",
    "drift_check": "check fare drift",
    "generate_report": "write the report",
    "propose_improvements": "recommend improvements",
    "promote_model": "promote the model",
}
ORDINALS = {"first": 0, "1st": 0, "one": 0, "1": 0, "second": 1, "2nd": 1, "two": 1, "2": 1, "third": 2, "3rd": 2, "three": 2, "3": 2, "fourth": 3, "four": 3, "4": 3, "last": -1}
YES = re.compile(r"^\s*(yes|yeah|yep|yup|sure|ok(ay)?|confirm(ed)?|do it|go ahead|proceed|absolutely|please do|approve(d)?|correct|affirmative)\b", re.I)
NO = re.compile(r"^\s*(no|nope|nah|cancel|stop|don'?t|never ?mind|abort|wait|hold on|reject)\b", re.I)


def spoken_pct(x: float | None, digits: int = 0) -> str:
    if x is None:
        return "not measured yet"
    return f"{x * 100:.{digits}f} percent"


def spoken_inr(n: float | None) -> str:
    n = float(n or 0)
    if n >= 1e7:
        return f"{n / 1e7:.1f} crore rupees"
    if n >= 1e5:
        return f"{n / 1e5:.1f} lakh rupees"
    return f"{n:,.0f} rupees"


def for_ear(text: str) -> str:
    """Rewrite on-screen notation into something a speech engine reads naturally."""
    t = text
    t = re.sub(r"\bINR\s?(\d[\d,]*\d|\d)", lambda m: spoken_inr(float(m.group(1).replace(",", ""))), t)
    t = re.sub(r"(\d+)\s?kg\b", r"\1 kilos", t)
    t = re.sub(r"NDCG@(\d)", r"N-D-C-G at \1", t)
    t = re.sub(r"P@(\d)|precision@(\d)", lambda m: f"precision at {m.group(1) or m.group(2)}", t)
    t = t.replace("≥", " at least ").replace("≤", " at most ").replace(">", " more than ").replace("<", " less than ")
    t = re.sub(r"(\d+(?:\.\d+)?)\s?%", r"\1 percent", t)
    t = re.sub(r"\b0\.(\d{2})\d+\b", r"0.\1", t)  # 0.9214 -> 0.92
    t = re.sub(r"\bms\b", "milliseconds", t)
    t = re.sub(r"\s*→\s*", ", which means ", t).replace("->", " to ")
    t = re.sub(r"\s*\([^)]{1,40}\)", "", t)  # parentheticals read badly aloud
    t = re.sub(r"[*_`#]|\[\d+\]", "", t)
    t = re.sub(r"\s{2,}", " ", t)
    return t.strip()


def spoken_list(items: list[str]) -> str:
    items = [i for i in items if i]
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def plural(n: int, one: str, many: str | None = None) -> str:
    return f"{n} {one if n == 1 else (many or one + 's')}"


@dataclass
class VoiceSession:
    id: str
    pending: dict[str, Any] | None = None
    last_run_id: str | None = None
    turns: list[dict[str, Any]] = field(default_factory=list)
    created: float = field(default_factory=time.time)


class ForgeVoiceAgent:
    def __init__(self) -> None:
        self.sessions: dict[str, VoiceSession] = {}

    # ------------------------------------------------------------- sessions
    def session(self, sid: str | None) -> VoiceSession:
        if sid and sid in self.sessions:
            return self.sessions[sid]
        s = VoiceSession(id=sid or f"vs_{uuid.uuid4().hex[:10]}")
        self.sessions[s.id] = s
        if len(self.sessions) > 500:  # simple LRU bound
            for k in sorted(self.sessions, key=lambda k: self.sessions[k].created)[:100]:
                self.sessions.pop(k, None)
        return s

    @staticmethod
    def reply(say: str, display: str | None = None, action: dict[str, Any] | None = None, expect_reply: bool = False, intent: str = "") -> dict[str, Any]:
        return {"say": say, "display": display or say, "action": action or {"type": "none"}, "expect_reply": expect_reply, "intent": intent}

    # ------------------------------------------------------------------ turn
    async def converse(self, text: str, session_id: str | None, org_id: str | None, operator: str) -> dict[str, Any]:
        s = self.session(session_id)
        q = (text or "").strip()
        t0 = time.perf_counter()
        try:
            out = await self._route(q, s, org_id, operator) if q else self.reply("I didn't catch that. Could you say it again?", intent="empty", expect_reply=True)
        except Exception as exc:  # never leave the operator in silence
            logger.warning(f"voice turn failed: {exc}")
            out = self.reply("Sorry, something went wrong on my side. The details are in the log — try that once more?", intent="error", expect_reply=True)
        out["say"] = for_ear(out["say"])
        out["session_id"] = s.id
        out["latency_ms"] = round((time.perf_counter() - t0) * 1000, 1)
        out["pending_confirmation"] = bool(s.pending)
        s.turns.append({"user": q, "forge": out["say"], "intent": out["intent"], "at": time.time()})
        s.turns = s.turns[-40:]
        tenancy.meter(org_id, "voice_turns")
        event_bus.publish("voice", "voice.turn", {"session_id": s.id, "intent": out["intent"], "user": q[:140], "say": out["say"][:200]})
        return out

    async def _route(self, q: str, s: VoiceSession, org_id: str | None, operator: str) -> dict[str, Any]:
        low = q.lower().strip().rstrip("?.!")

        # 1. confirmation of a pending irreversible action
        if s.pending:
            if YES.search(low):
                return await self._execute_pending(s, org_id, operator)
            if NO.search(low):
                what = s.pending.get("label", "that")
                s.pending = None
                return self.reply(f"Okay, I won't {what}. Nothing was changed.", intent="cancelled")
            # anything else: drop the pending action and handle the new request
            s.pending = None

        # 2. intents, most specific first
        if re.search(r"\b(help|what can you do|what do you do|commands|how do i use)\b", low):
            return self.reply(
                "I'm Forge, your AI engineer. You can say things like: run the full lifecycle, how's it going, how did the last run go, "
                "what do you recommend, apply the first one, any disruptions, run a sandstorm drill, approve all rebookings, or how good is the model.",
                intent="help",
                expect_reply=True,
            )
        if re.fullmatch(r"(hi|hello|hey|hey forge|hi forge|hello forge|good (morning|afternoon|evening)|forge)( there)?", low):
            return await self._greet(org_id)
        if re.search(r"\b(thanks|thank you|cheers|great job|nice work|well done)\b", low):
            return self.reply("Anytime. I'll keep an eye on things.", intent="thanks")

        if re.search(r"\b(stop|cancel|abort|kill)\b.*\b(run|job|it|forge)\b", low):
            return await self._cancel_run(s)

        if re.search(r"\b(simulate|drill|sandstorm|storm|strike|fog|crew shortage)\b", low):
            return await self._drill(low, org_id)

        if re.search(r"\b(approve|accept|confirm|rebook)\b.*\b(rebook|rebookings|travell?ers|passengers|everyone|disruption)", low) or re.search(r"\brebook (everyone|all|them)\b", low):
            return await self._ask_approve_rebookings(s)

        if re.search(r"\b(apply|approve|ship|accept|promote|go ahead with|do)\b.*\b(first|second|third|fourth|last|1st|2nd|3rd|one|two|three|all|everything|recommendation|proposal|it|that)\b", low) and not re.search(r"\b(reject|decline|skip)\b", low):
            return await self._ask_apply(low, s)
        if re.search(r"\b(reject|decline|skip|dismiss)\b", low):
            return await self._reject(low, s, operator)

        if re.search(r"\b(recommend|recommendation|recommendations|proposal|proposals|suggest|what should (i|we)|improve)\b", low) and not re.search(r"\b(run|start|kick)\b", low):
            return await self._proposals(s)

        if re.search(r"\b(how did|how'?d|results?|summary|summari[sz]e|report|what did you find|findings|outcome)\b", low):
            return await self._summary(s)
        if re.search(r"\b(status|progress|how'?s it going|how is it going|where are we|are you done|still running|what are you doing)\b", low):
            return await self._status(s)

        policy_q = re.search(r"\b(policy|policies|penalty|fee|fees|charge|allowance|baggage|luggage|refund|rules|fare rules)\b", low)
        if policy_q:
            return await self._copilot(q)

        if re.search(r"\b(disruptions?|delays?|cancell?ations?|what'?s happening|what is happening|what'?s going on|any (problems|issues|alerts)|operations?|network)\b", low) and not re.search(r"\b(my flight|rebook me)\b", low):
            return await self._disruptions()

        if re.search(r"\b(model|travelops[- ]?lm|accuracy|how good|how accurate|exact match|latency)\b", low) and not re.search(r"\b(retrain|train)\b", low):
            return self._model()
        if re.search(r"\b(registry|in production|which ranker|which model)\b", low):
            return await self._registry()

        if re.search(r"\b(run|start|kick off|launch|execute|do|begin|trigger|perform|go)\b", low) and re.search(
            r"\b(forge|lifecycle|eval|evaluat|retrain|train|re-?index|index|health|check|drift|benchmark|audit|graph|ranker|ranking|pipeline|everything)", low
        ):
            return await self._start_run(q, s, org_id, operator)
        if re.search(r"\b(retrain|re-?index|evaluate|benchmark|health check|drift)\b", low):
            return await self._start_run(q, s, org_id, operator)

        # 3. travel question → copilot
        return await self._copilot(q)

    # -------------------------------------------------------------- handlers
    async def _greet(self, org_id: str | None) -> dict[str, Any]:
        st = await disruption_service.stats()
        props = hitl_manager.list_pending_actions(action_type="APPLY_IMPROVEMENT")
        bits = []
        if st["active"]:
            bits.append(f"{plural(st['active'], 'active disruption')} affecting {plural(st['passengers_affected'], 'traveler')}")
        if props:
            bits.append(f"{plural(len(props), 'improvement')} waiting for your approval")
        status = ("Right now there are " + spoken_list(bits) + ".") if bits else "Everything is calm right now."
        return self.reply(f"Hey! Forge here. {status} What would you like to do?", intent="greeting", expect_reply=True)

    async def _start_run(self, q: str, s: VoiceSession, org_id: str | None, operator: str) -> dict[str, Any]:
        goal = q.strip()
        if re.fullmatch(r"(run|start|go|kick off|launch)( (forge|it|everything))?", goal.lower().strip(" .!")):
            goal = "Run the full AI lifecycle and tell me what to improve"
        plan = plan_for_goal(goal)
        run = await forge_engine.create_run(goal, "auto", org_id, f"{operator} (voice)")
        s.last_run_id = run["id"]
        names = [TOOL_SPOKEN.get(st["tool"], st["tool"].replace("_", " ")) for st in plan["steps"] if st["tool"] not in ("generate_report", "propose_improvements")]
        preview = spoken_list(names[:3]) + (", and more" if len(names) > 3 else "")
        tenancy.audit(org_id, operator, "USER", "voice.run_started", "forge_run", run["id"], {"goal": goal, "via": "voice"})
        return self.reply(
            f"On it. I've planned {plural(len(plan['steps']), 'step')}: I'll {preview}. It should take about {max(5, plan['est_seconds'])} seconds. I'll talk you through it.",
            display=f"Started **{plan['playbook'].replace('_', ' ')}** run with {len(plan['steps'])} steps.",
            action={"type": "run_started", "run_id": run["id"], "steps": len(plan["steps"])},
            intent="start_run",
        )

    async def _latest_run(self, s: VoiceSession) -> dict[str, Any] | None:
        if s.last_run_id:
            try:
                return await forge_engine.get_run(s.last_run_id)
            except LookupError:
                pass
        runs = await forge_engine.list_runs(1)
        return await forge_engine.get_run(runs[0]["id"]) if runs else None

    async def _status(self, s: VoiceSession) -> dict[str, Any]:
        run = await self._latest_run(s)
        if not run:
            return self.reply("There's no Forge run yet. Want me to run the full lifecycle?", intent="status", expect_reply=True)
        if run["status"] == "RUNNING":
            cur = next((st for st in run["steps"] if st.get("status") == "RUNNING"), None)
            doing = TOOL_SPOKEN.get(cur["tool"], cur["tool"]) if cur else "wrapping up"
            return self.reply(
                f"Still running — {run['progress']['done']} of {run['progress']['total']} steps done. Right now I'm working to {doing}.",
                action={"type": "show_run", "run_id": run["id"]},
                intent="status",
            )
        return await self._summary(s)

    async def _summary(self, s: VoiceSession) -> dict[str, Any]:
        run = await self._latest_run(s)
        if not run:
            return self.reply("I haven't run anything yet. Shall I run the full lifecycle?", intent="summary", expect_reply=True)
        if run["status"] == "RUNNING":
            return await self._status(s)
        m = run.get("metrics", {})
        steps = run.get("steps", [])
        failed = [st["tool"] for st in steps if st.get("status") == "FAILED"]
        secs = sum((st.get("duration_ms") or 0) for st in steps) / 1000
        lines = [f"The last run finished {plural(len(steps), 'step')} in {secs:.0f} seconds{' with ' + plural(len(failed), 'failure') if failed else ', all green'}."]
        if "lm.exact_match" in m:
            lines.append(f"TravelOps-LM scored {spoken_pct(m['lm.exact_match'])} exact match, with {m.get('lm.latency_p50_ms', 0):.0f} millisecond latency.")
        if "ranker.candidate_ndcg_at_3" in m:
            c, p = m["ranker.candidate_ndcg_at_3"], m.get("ranker.production_ndcg_at_3", 0)
            verdict = "matches" if abs(c - p) < 1e-6 else ("beats" if c > p else "trails")
            lines.append(f"The retrained ranker {verdict} production at {spoken_pct(c, 1)} N-D-C-G.")
        if "rag.precision_at_3" in m:
            lines.append(f"Retrieval precision is {spoken_pct(m['rag.precision_at_3'])}.")
        if m.get("drift.routes_drifting"):
            lines.append(f"{plural(int(m['drift.routes_drifting']), 'route')} show fare drift.")
        props = [p for p in (run.get("artifacts", {}).get("proposals") or []) if p.get("hitl_action_id")]
        pending_ids = {a.action_id for a in hitl_manager.list_pending_actions(action_type="APPLY_IMPROVEMENT")}
        open_props = [p for p in props if p["hitl_action_id"] in pending_ids]
        if open_props:
            lines.append(f"I have {plural(len(open_props), 'recommendation')}. Want to hear {'it' if len(open_props) == 1 else 'them'}?")
            s.pending = None
            return self.reply(" ".join(lines), action={"type": "show_run", "run_id": run["id"]}, intent="summary", expect_reply=True)
        return self.reply(" ".join(lines), action={"type": "show_run", "run_id": run["id"]}, intent="summary")

    def _pending_props(self) -> list[Any]:
        """Open recommendations, newest first per title (older duplicates are superseded)."""
        latest: dict[str, Any] = {}
        for a in sorted(hitl_manager.list_pending_actions(action_type="APPLY_IMPROVEMENT"), key=lambda a: a.created_at):
            latest[a.summary] = a
        return sorted(latest.values(), key=lambda a: a.created_at)

    async def _proposals(self, s: VoiceSession) -> dict[str, Any]:
        props = self._pending_props()
        if not props:
            return self.reply("No open recommendations right now. Everything I measured is within targets.", intent="proposals")
        parts = [f"{['First', 'Second', 'Third', 'Fourth', 'Fifth'][i] if i < 5 else f'Number {i + 1}'}: {p.summary}. {p.details.get('impact', '') if p.details.get('impact') not in (None, '—') else ''}" for i, p in enumerate(props[:4])]
        more = f" And {plural(len(props) - 4, 'more')} on screen." if len(props) > 4 else ""
        return self.reply(
            f"I have {plural(len(props), 'recommendation')}. " + " ".join(parts) + more + " Say, for example, apply the first one.",
            display="\n".join(f"{i + 1}. **{p.summary}** — {p.details.get('why', '')}" for i, p in enumerate(props)),
            action={"type": "show_proposals"},
            intent="proposals",
            expect_reply=True,
        )

    def _pick(self, low: str, items: list[Any]) -> list[Any]:
        if re.search(r"\b(all|everything|every one|both)\b", low):
            return items
        for word, idx in ORDINALS.items():
            if re.search(rf"\b{re.escape(word)}\b", low):
                try:
                    return [items[idx]]
                except IndexError:
                    return []
        return items[:1] if len(items) == 1 else []

    async def _ask_apply(self, low: str, s: VoiceSession) -> dict[str, Any]:
        props = self._pending_props()
        if not props:
            return self.reply("There's nothing waiting to be applied.", intent="apply")
        chosen = self._pick(low, props)
        if not chosen:
            return self.reply(f"Which one? I have {plural(len(props), 'recommendation')} — say first, second, or all.", intent="apply", expect_reply=True)
        names = spoken_list([p.summary for p in chosen])
        high = any(p.risk_level in ("HIGH", "CRITICAL") for p in chosen)
        s.pending = {"kind": "apply", "ids": [p.action_id for p in chosen], "label": f"apply {names}"}
        return self.reply(
            f"Just to confirm: {names}.{' This is a high-risk change.' if high else ''} Shall I go ahead?",
            action={"type": "confirm", "label": names},
            intent="confirm_apply",
            expect_reply=True,
        )

    async def _ask_approve_rebookings(self, s: VoiceSession) -> dict[str, Any]:
        items = await disruption_service.list(None, 100)
        pending = [p for d in items for p in d.get("proposals", []) if p["status"] == "PENDING"]
        if not pending:
            return self.reply("There are no rebookings waiting for approval.", intent="rebook")
        pending = pending[:15]
        cost = sum(p.get("cost_delta") or 0 for p in pending)
        s.pending = {"kind": "rebook", "ids": [p["id"] for p in pending], "label": f"rebook {plural(len(pending), 'traveler')}"}
        return self.reply(
            f"I have {plural(len(pending), 'rebooking')} ready, with a total fare difference of {spoken_inr(cost)}. Approve all of them?",
            action={"type": "confirm", "label": f"{len(pending)} rebookings"},
            intent="confirm_rebook",
            expect_reply=True,
        )

    async def _execute_pending(self, s: VoiceSession, org_id: str | None, operator: str) -> dict[str, Any]:
        p, s.pending = s.pending, None
        who = f"{operator} (voice)"
        if p["kind"] == "apply":
            done = []
            for aid in p["ids"]:
                try:
                    r = await forge_engine.apply_proposal(aid, who, org_id)
                    done.append(r)
                except Exception as exc:
                    logger.warning(f"voice apply failed for {aid}: {exc}")
            if not done:
                return self.reply("I couldn't apply that — it may have expired. Check the Forge page.", intent="apply_failed")
            promoted = [d["result"].get("promoted") for d in done if isinstance(d.get("result"), dict) and d["result"].get("promoted")]
            extra = f" Version {promoted[0]} is now live in production." if promoted else ""
            return self.reply(f"Done. {plural(len(done), 'improvement')} applied and logged to the audit trail.{extra}", action={"type": "applied", "count": len(done)}, intent="applied")
        if p["kind"] == "rebook":
            ok = 0
            for pid in p["ids"]:
                try:
                    await disruption_service.decide_proposal(pid, True, who, "Approved by voice", org_id)
                    ok += 1
                except Exception as exc:
                    logger.info(f"voice rebook skip {pid}: {exc}")
            st = await disruption_service.stats()
            return self.reply(
                f"Done — {plural(ok, 'traveler')} rebooked. You've now protected {spoken_inr(st.get('revenue_protected'))} in total.",
                action={"type": "rebooked", "count": ok},
                intent="rebooked",
            )
        return self.reply("Okay.", intent="noop")

    async def _reject(self, low: str, s: VoiceSession, operator: str) -> dict[str, Any]:
        props = self._pending_props()
        chosen = self._pick(low, props)
        if not chosen:
            return self.reply("Which recommendation should I dismiss? Say first, second, or all.", intent="reject", expect_reply=True)
        for p in chosen:
            try:
                hitl_manager.reject_action(p.action_id, f"{operator} (voice)", "Dismissed by voice")
            except Exception:
                pass
        return self.reply(f"Dismissed {plural(len(chosen), 'recommendation')}.", action={"type": "rejected", "count": len(chosen)}, intent="rejected")

    async def _cancel_run(self, s: VoiceSession) -> dict[str, Any]:
        run = await self._latest_run(s)
        if not run or run["status"] != "RUNNING":
            return self.reply("Nothing is running right now.", intent="cancel_run")
        await forge_engine.cancel(run["id"])
        return self.reply("Stopped. The partial results are saved on the Forge page.", action={"type": "show_run", "run_id": run["id"]}, intent="cancel_run")

    async def _disruptions(self) -> dict[str, Any]:
        st = await disruption_service.stats()
        if not st["active"]:
            return self.reply("All quiet — no active disruptions on the network.", intent="disruptions")
        items = [d for d in await disruption_service.list(None, 30) if d["status"] != "RESOLVED"]
        rank = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}
        items.sort(key=lambda d: rank.get(d["severity"], 9))
        top = [f"{d['airline_name']} {d['flight_number'][2:]} from {d['origin_city']} to {d['destination_city']}, {d['event_type'].lower().replace('_', ' ')}" for d in items[:2]]
        say = (
            f"There {'is' if st['active'] == 1 else 'are'} {plural(st['active'], 'active disruption')}, {st['critical']} critical, touching {plural(st['passengers_affected'], 'traveler')} "
            f"and {spoken_inr(st['revenue_at_risk'])} of bookings. The most urgent: {spoken_list(top)}."
        )
        if st["proposals_pending"]:
            say += f" I've drafted {plural(st['proposals_pending'], 'rebooking')}. Want me to approve them?"
        return self.reply(say, action={"type": "navigate", "to": "/disruptions"}, intent="disruptions", expect_reply=bool(st["proposals_pending"]))

    async def _drill(self, low: str, org_id: str | None) -> dict[str, Any]:
        key = "random"
        for k, words in {"storm_dxb": ("sandstorm", "storm", "dubai"), "strike_lhr": ("strike", "heathrow", "london"), "fog_del": ("fog", "delhi"), "crew_ai": ("crew", "air india")}.items():
            if any(w in low for w in words):
                key = k
                break
        events = await disruption_service.simulate(key, 3, org_id)
        crit = sum(1 for e in events if e["severity"] == "CRITICAL")
        props = sum(len(e.get("proposals", [])) for e in events)
        return self.reply(
            f"{SCENARIOS[key]['label']} drill started. {plural(len(events), 'flight')} hit, {crit} critical. "
            + (f"I've already drafted {plural(props, 'rebooking')} for your approval." if props else "No rebookings needed yet — I'll keep watching."),
            action={"type": "navigate", "to": "/disruptions"},
            intent="drill",
        )

    def _model(self) -> dict[str, Any]:
        c = lm_service.model_card()
        ev = c.get("evaluation") or {}
        if c.get("status") != "loaded":
            return self.reply("TravelOps-LM weights aren't loaded right now, so the rule engine is answering. Everything still works.", intent="model")
        return self.reply(
            f"TravelOps-LM is our own {c.get('parameters', 0) / 1e6:.1f} million parameter model. On {ev.get('examples', 'the')} held-out examples it gets {spoken_pct(ev.get('overall_exact_match'))} exactly right, "
            f"with an entity F1 of {spoken_pct(ev.get('entity_f1'))}, at about {(ev.get('latency_ms') or {}).get('p50', 0):.0f} milliseconds per answer.",
            action={"type": "navigate", "to": "/models"},
            intent="model",
        )

    async def _registry(self) -> dict[str, Any]:
        await forge_engine.ensure_registry_baseline()
        reg = await forge_engine.registry()
        prod = [r for r in reg if r["stage"] == "production"]
        say = "In production: " + spoken_list([f"{r['model_name'].replace('_', ' ')} version {r['version']}" for r in prod]) + "." if prod else "Nothing is registered yet."
        return self.reply(say, intent="registry")

    async def _copilot(self, q: str) -> dict[str, Any]:
        from app.agents.orchestrator import agent_orchestrator
        from app.agents.state import AgentChatRequest

        und = lm_service.understand(q)
        if und.get("intent") == "smalltalk":
            return self.reply("I'm here. Ask me to run Forge, check disruptions, or anything about a trip.", intent="smalltalk", expect_reply=True)
        res = await agent_orchestrator.chat_async(AgentChatRequest(query=q), db=None)
        d = res.model_dump()
        say = self._speak_copilot(d)
        return self.reply(say, display=d.get("response_message"), action={"type": "copilot", "workflow": d.get("workflow"), "thread_id": d.get("thread_id")}, intent=f"copilot_{str(d.get('workflow', '')).lower()}")

    @staticmethod
    def _speak_copilot(d: dict[str, Any]) -> str:
        if d.get("flight_results"):
            best = d["flight_results"][0]["offer"]
            n = len(d["flight_results"])
            stops = "non-stop" if best.get("stops") == 0 else f"{best.get('stops')} stop"
            return f"I found {plural(n, 'option')} from {best['origin_airport']} to {best['destination_airport']}. The best is {best['airline_name']} {best['flight_number']}, {stops}, at {spoken_inr(best['total_price'])}. Details are on screen."
        if d.get("hotel_results"):
            h = d["hotel_results"][0]
            return f"The top pick is {h['name']}, {h.get('star_rating')} stars, at {spoken_inr(h['price_per_night'])} a night."
        if d.get("pending_action") and d.get("requires_human_confirmation"):
            pa = d["pending_action"]
            return f"I've prepared a change: {pa.get('summary')}. It needs your approval in the Copilot."
        pr = d.get("policy_response") or {}
        facts = pr.get("facts") or []
        if facts:
            lead = re.sub(r"\s*\([^)]*\):", ":", facts[0])
            more = " There are more details on screen." if len(facts) > 1 else ""
            return f"Here's what the policy says. {lead}.{more}"
        if pr.get("synthesis_provider") == "grounding-guard":
            return pr.get("grounded_answer") or "I don't have that in the knowledge base, so I won't guess."
        text = pr.get("grounded_answer") or d.get("response_message") or "Done."
        if "Policy documentation" in text or len(text) > 600:
            return "I found the relevant policy documents — I've put the key passages on screen."
        text = re.sub(r"\[\d+\]|[*_`#>]|\(relevance [^)]*\)", "", text)
        text = re.sub(r"INR\s?(\d[\d,]*)", lambda m: spoken_inr(float(m.group(1).replace(",", ""))), text)
        sentences = re.split(r"(?<=[.!?])\s+", text.strip())
        return " ".join(sentences[:2])[:400]


voice_agent = ForgeVoiceAgent()
