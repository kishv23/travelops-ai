"""TravelOps-LM serving layer with rule-based graceful degradation.

The service exposes task-specific helpers (``understand``, ``triage``, ``tool_call``,
``policy_answer``) that always return a well-formed result: when the trained weights are
missing, the generated JSON is invalid, or confidence is below threshold, a deterministic
rule engine built from the same domain grammar takes over and the response is flagged with
``provider="rules"`` so callers and the UI can show which path answered.
"""

from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.core.logging import logger
from app.lm.data_gen import AIRLINES, AIRPORTS, POLICY_TYPES, format_prompt
from app.lm.model import LMRuntime

_CITY_INDEX: list[tuple[str, str]] = sorted(
    [(alias, code) for code, (_, aliases) in AIRPORTS.items() for alias in aliases],
    key=lambda x: -len(x[0]),
)
_AIRLINE_INDEX: list[tuple[str, str]] = sorted(
    [(alias, code) for code, (_, aliases) in AIRLINES.items() for alias in aliases],
    key=lambda x: -len(x[0]),
)


class RuleEngine:
    """Deterministic fallback mirroring the grammar TravelOps-LM was trained on."""

    FLIGHT_RE = re.compile(r"\b([A-Z0-9]{2})\s?(\d{3,4})\b", re.I)
    BOOKING_RE = re.compile(r"\b(BK-[A-Z]{3}-\d{4}|BK[A-Z0-9]{5,8})\b", re.I)

    def understand(self, text: str) -> dict[str, Any]:
        q = text.lower()
        ents: dict[str, Any] = {}
        cities = []
        for alias, code in _CITY_INDEX:
            m = re.search(rf"\b{re.escape(alias)}\b", q)
            if m and code not in [c for c, _ in cities]:
                cities.append((code, m.start()))
        cities.sort(key=lambda x: x[1])
        for alias, code in _AIRLINE_INDEX:
            if re.search(rf"\b{re.escape(alias)}\b", q):
                ents["airline"] = code
                break
        fm = self.FLIGHT_RE.search(text)
        if fm and fm.group(1).upper() in AIRLINES:
            ents["flight"] = f"{fm.group(1).upper()}{fm.group(2)}"
            ents["airline"] = fm.group(1).upper()
        bm = self.BOOKING_RE.search(text)
        if bm:
            ents["booking_ref"] = bm.group(1).upper()
        for pt, kws in POLICY_TYPES.items():
            if any(k in q for k in kws):
                ents["policy_type"] = pt
                break
        if any(k in q for k in ["rebook", "cancelled", "canceled", "delayed", "missed", "disruption", "reschedule", "diverted", "strike"]):
            intent, wf = "disruption_rebooking", "DISRUPTION_REBOOKING"
            if cities:
                ents["destination"] = cities[-1][0]
        elif any(k in q for k in ["hotel", "stay", "accommodation", "room", "resort"]):
            intent, wf = "hotel_search", "HOTEL"
            if cities:
                ents["destination"] = cities[0][0]
        elif "policy_type" in ents or any(k in q for k in ["policy", "rules", "fee", "terms"]):
            intent, wf = "policy_qa", "POLICY"
        elif any(k in q for k in ["status", "on time", "where is", "pnr"]):
            intent, wf = "status_check", "STATUS"
        elif q.strip() in {"hello", "hi", "hi there", "thanks", "thank you", "good morning", "ok great", "who are you?", "what can you do"}:
            intent, wf = "smalltalk", "CHAT"
        else:
            intent, wf = "flight_search", "SEARCH"
            if len(cities) >= 2:
                ents["origin"], ents["destination"] = cities[0][0], cities[1][0]
            elif len(cities) == 1:
                ents["destination"] = cities[0][0]
            for cabin in ["premium economy", "business", "first", "economy"]:
                if cabin in q:
                    ents["cabin"] = cabin.upper().replace(" ", "_")
                    break
        return {"intent": intent, "workflow": wf, "entities": ents}

    def triage(self, event: dict[str, Any]) -> dict[str, Any]:
        out = self._triage_raw(event)
        if out.get("provider") == "travelops_lm":
            floor = self.rules.triage(event)
            if self._SEVERITY_RANK.get(out.get("severity"), 0) < self._SEVERITY_RANK[floor["severity"]]:
                # Safety policy: the model may escalate, never de-escalate below the operating policy
                out["policy_guard"] = {"escalated_from": {k: out.get(k) for k in ("severity", "action", "priority")}}
                out.update({k: floor[k] for k in ("severity", "action", "priority", "needs_human_approval")})
            else:
                out["policy_guard"] = {"escalated_from": None}
        return out

    def _triage_raw(self, event: dict[str, Any]) -> dict[str, Any]:
        ev = str(event.get("event_type", event.get("event", "DELAY"))).upper()
        mins = int(event.get("delay_minutes", 0) or 0)
        conns = int(event.get("missed_connections", 0) or 0)
        hrs = float(event.get("hours_to_departure", 24) or 24)
        if ev in ("CANCELLATION", "DIVERSION") or (ev == "DELAY" and mins >= 180):
            sev, act = "CRITICAL", "REBOOK"
        elif (ev == "DELAY" and mins >= 90) or conns >= 10 or ev == "CREW_SHORTAGE":
            sev, act = "HIGH", "REBOOK" if conns > 0 else "NOTIFY"
        elif ev == "WEATHER" or (ev == "DELAY" and mins >= 45):
            sev, act = "MEDIUM", "NOTIFY"
        else:
            sev, act = "LOW", "MONITOR"
        pr = "P0" if act == "REBOOK" and hrs <= 2 else "P1" if sev in ("CRITICAL", "HIGH") else "P2" if sev == "MEDIUM" else "P3"
        return {"severity": sev, "action": act, "priority": pr, "needs_human_approval": act == "REBOOK"}

    def tool_call(self, text: str) -> dict[str, Any]:
        u = self.understand(text)
        q = text.lower()
        if any(k in q for k in ["eval", "benchmark"]):
            suite = next((s for s in ["rag", "ranking", "agent", "lm", "all"] if s in q), "all")
            return {"tool": "run_evaluation", "args": {"suite": suite}}
        if "retrain" in q or "ranker" in q:
            return {"tool": "retrain_ranker", "args": {}}
        if "index" in q:
            return {"tool": "rebuild_index", "args": {}}
        if "graph" in q or "neo4j" in q:
            return {"tool": "sync_graph", "args": {}}
        if "notify" in q or "send" in q:
            return {"tool": "notify_traveler", "args": {"booking_reference": u["entities"].get("booking_ref"), "channel": "email"}}
        if "rebook" in q or "propos" in q:
            return {"tool": "propose_rebooking", "args": {"booking_reference": u["entities"].get("booking_ref")}}
        if "booking_ref" in u["entities"]:
            return {"tool": "get_booking", "args": {"booking_reference": u["entities"]["booking_ref"]}}
        if u["workflow"] == "HOTEL":
            return {"tool": "search_hotels", "args": {"city": u["entities"].get("destination")}}
        e = u["entities"]
        return {"tool": "search_flights", "args": {k: e[k] for k in ("origin", "destination", "date") if k in e}}


class LMService:
    def __init__(self, model_dir: str | None = None):
        self.model_dir = Path(model_dir or settings.LM_MODEL_DIR)
        self.rules = RuleEngine()
        self._runtime: LMRuntime | None = None
        self._lock = threading.Lock()
        self._load_error: str | None = None
        self.stats = {"calls": 0, "lm_calls": 0, "rule_fallbacks": 0, "tokens_generated": 0, "total_latency_ms": 0.0}

    # ----------------------------------------------------------------- loading
    @property
    def available(self) -> bool:
        return self.runtime is not None

    @property
    def runtime(self) -> LMRuntime | None:
        if self._runtime is None and self._load_error is None:
            with self._lock:
                if self._runtime is None and self._load_error is None:
                    try:
                        if (self.model_dir / "weights.npz").exists():
                            self._runtime = LMRuntime(self.model_dir)
                            logger.info(f"TravelOps-LM loaded from {self.model_dir} ({self._runtime.card.get('parameters')} params)")
                        else:
                            self._load_error = f"no weights at {self.model_dir}"
                            logger.warning(f"TravelOps-LM weights not found at {self.model_dir}; using rule engine")
                    except Exception as exc:  # pragma: no cover
                        self._load_error = str(exc)
                        logger.error(f"TravelOps-LM failed to load: {exc}")
        return self._runtime

    def reload(self) -> bool:
        with self._lock:
            self._runtime = None
            self._load_error = None
        return self.runtime is not None

    # ---------------------------------------------------------------- generic
    def _complete(self, task: str, prompt: str, max_new_tokens: int = 110, temperature: float = 0.0) -> tuple[str, float, float]:
        rt = self.runtime
        if rt is None:
            raise RuntimeError("TravelOps-LM unavailable")
        t0 = time.perf_counter()
        text, n_tok, conf = rt.complete(format_prompt(task, prompt), max_new_tokens, temperature)
        ms = (time.perf_counter() - t0) * 1000
        self.stats["lm_calls"] += 1
        self.stats["tokens_generated"] += n_tok
        self.stats["total_latency_ms"] += ms
        return text.strip(), conf, ms

    def _structured(self, task: str, prompt: str, validator, fallback) -> dict[str, Any]:
        self.stats["calls"] += 1
        if self.runtime is not None:
            try:
                text, conf, ms = self._complete(task, prompt)
                data = json.loads(text)
                if validator(data) and conf >= settings.LM_MIN_CONFIDENCE:
                    return {**data, "confidence": round(conf, 3), "provider": "travelops_lm", "latency_ms": round(ms, 1)}
                logger.info(f"TravelOps-LM low-confidence/invalid output for {task} (conf={conf:.2f}); falling back to rules")
            except Exception as exc:
                logger.info(f"TravelOps-LM {task} error: {exc}; falling back to rules")
        self.stats["rule_fallbacks"] += 1
        data = fallback()
        return {**data, "confidence": 1.0, "provider": "rules", "latency_ms": 0.1}

    # ------------------------------------------------------------------ tasks
    def understand(self, text: str) -> dict[str, Any]:
        out = self._structured(
            "understand",
            text,
            lambda d: isinstance(d, dict) and "intent" in d and "workflow" in d and isinstance(d.get("entities"), dict),
            lambda: self.rules.understand(text),
        )
        if out.get("provider") == "travelops_lm":
            out = self._ground_entities(text, out)
        return out

    _SEVERITY_RANK = {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "CRITICAL": 3}

    # ------------------------------------------------------- entity grounding
    @staticmethod
    def _mentions(text: str, aliases: list[str]) -> bool:
        q = text.lower()
        return any(re.search(rf"\b{re.escape(a)}\b", q) for a in aliases)

    def _grounded(self, text: str, key: str, value: Any) -> bool:
        v = str(value)
        if key in ("origin", "destination"):
            return v in AIRPORTS and self._mentions(text, AIRPORTS[v][1] + [v.lower()])
        if key == "airline":
            return v in AIRLINES and (self._mentions(text, AIRLINES[v][1]) or bool(re.search(rf"\b{re.escape(v)}\s?\d{{2,4}}\b", text, re.I)))
        if key in ("flight", "booking_ref"):
            return v.replace(" ", "").lower() in text.replace(" ", "").lower()
        if key == "policy_type":
            return v in POLICY_TYPES and self._mentions(text, POLICY_TYPES[v] + [v.lower().replace("_", " ")])
        if key == "cabin":
            return v.lower().replace("_", " ") in text.lower()
        return True  # dates, counts: trust the model

    def _ground_entities(self, text: str, out: dict[str, Any]) -> dict[str, Any]:
        """Verify every entity the model produced is supported by the input text.

        Small models can hallucinate a plausible-but-wrong code (e.g. a different airline) with
        high confidence on out-of-distribution phrasing. Each entity is checked against the
        domain lexicon; unsupported values are replaced by the lexicon match or dropped, and
        lexicon matches the model missed are added. Corrections are reported for transparency.
        """
        rule_out = self.rules.understand(text)
        rules = rule_out["entities"]
        ents = dict(out.get("entities") or {})
        corrected, added = [], []
        # Intent consistency: the generic classes can't override explicit lexical evidence
        if out.get("intent") in ("flight_search", "smalltalk") and rule_out["intent"] in ("hotel_search", "disruption_rebooking", "policy_qa"):
            corrected.append({"field": "intent", "model": out.get("intent"), "grounded": rule_out["intent"]})
            out["intent"], out["workflow"] = rule_out["intent"], rule_out["workflow"]
            for k in ("origin", "destination"):
                if k in ents and k not in rules:
                    ents.pop(k)
        for k in list(ents):
            if not self._grounded(text, k, ents[k]):
                if k in rules and rules[k] != ents[k]:
                    corrected.append({"field": k, "model": ents[k], "grounded": rules[k]})
                    ents[k] = rules[k]
                else:
                    corrected.append({"field": k, "model": ents[k], "grounded": None})
                    ents.pop(k)
        for k in ("origin", "destination", "airline", "flight", "booking_ref", "cabin", "policy_type"):
            if k == "policy_type" and out.get("intent") != "policy_qa":
                continue
            if k in rules and k not in ents:
                ents[k] = rules[k]
                added.append(k)
        out["entities"] = ents
        out["grounding"] = {"verified": True, "corrected": corrected, "added": added}
        return out

    def triage(self, event: dict[str, Any]) -> dict[str, Any]:
        out = self._triage_raw(event)
        if out.get("provider") == "travelops_lm":
            floor = self.rules.triage(event)
            if self._SEVERITY_RANK.get(out.get("severity"), 0) < self._SEVERITY_RANK[floor["severity"]]:
                # Safety policy: the model may escalate, never de-escalate below the operating policy
                out["policy_guard"] = {"escalated_from": {k: out.get(k) for k in ("severity", "action", "priority")}}
                out.update({k: floor[k] for k in ("severity", "action", "priority", "needs_human_approval")})
            else:
                out["policy_guard"] = {"escalated_from": None}
        return out

    def _triage_raw(self, event: dict[str, Any]) -> dict[str, Any]:
        desc = (
            f"event={str(event.get('event_type', 'DELAY')).upper()} flight={event.get('flight_number', 'XX000')} "
            f"route={event.get('origin', '???')}-{event.get('destination', '???')} delay_minutes={int(event.get('delay_minutes', 0) or 0)} "
            f"affected_passengers={int(event.get('affected_passengers', 0) or 0)} hours_to_departure={int(event.get('hours_to_departure', 24) or 24)} "
            f"missed_connections={int(event.get('missed_connections', 0) or 0)}"
        )
        return self._structured(
            "triage",
            desc,
            lambda d: isinstance(d, dict) and {"severity", "action", "priority"} <= set(d),
            lambda: self.rules.triage(event),
        )

    def tool_call(self, text: str) -> dict[str, Any]:
        return self._structured(
            "tool_call",
            text,
            lambda d: isinstance(d, dict) and "tool" in d and isinstance(d.get("args"), dict),
            lambda: self.rules.tool_call(text),
        )

    def policy_answer(self, question: str, facts: list[str]) -> dict[str, Any]:
        self.stats["calls"] += 1
        ctx = "\n".join(f"[{i + 1}] {f}" for i, f in enumerate(facts[:4]))
        prompt = f"FACTS:\n{ctx}\nQUESTION: {question}"
        if self.runtime is not None:
            try:
                text, conf, ms = self._complete("policy", prompt, max_new_tokens=120)
                unsupported = self._unsupported_claims(text, facts)
                if len(text) > 20 and conf >= settings.LM_MIN_CONFIDENCE and not unsupported:
                    cited = sorted({int(x) for x in re.findall(r"\[(\d+)\]", text) if int(x) <= len(facts)})
                    return {"answer": text, "citations": cited, "confidence": round(conf, 3), "provider": "travelops_lm", "latency_ms": round(ms, 1), "verified": True}
                if unsupported:
                    logger.info(f"TravelOps-LM policy answer rejected — unsupported claims {unsupported}; quoting facts instead")
                    self.stats["hallucinations_blocked"] = self.stats.get("hallucinations_blocked", 0) + 1
            except Exception as exc:
                logger.info(f"TravelOps-LM policy error: {exc}")
        self.stats["rule_fallbacks"] += 1
        answer = " ".join(f"{f.rstrip('.')} [{i + 1}]." for i, f in enumerate(facts[:2])) if facts else "No grounded facts were available for this question."
        return {"answer": answer, "citations": list(range(1, min(2, len(facts)) + 1)), "confidence": 1.0, "provider": "rules", "latency_ms": 0.1, "verified": True}

    _CURRENCIES = ("INR", "AED", "USD", "GBP", "EUR", "SGD", "QAR")

    @classmethod
    def _unsupported_claims(cls, text: str, facts: list[str]) -> list[str]:
        """Numbers, currencies and time windows in a generated answer must all appear in the facts."""
        src = " ".join(facts)
        src_nums = {n.replace(",", "") for n in re.findall(r"\d[\d,]*(?:\.\d+)?", src)}
        bad = [n for n in re.findall(r"\d[\d,]*(?:\.\d+)?", re.sub(r"\[\d+\]", "", text)) if n.replace(",", "") not in src_nums]
        bad += [c for c in cls._CURRENCIES if c in text and c not in src]
        return bad

    def generate(self, prompt: str, task: str = "chat", max_new_tokens: int = 96, temperature: float = 0.0) -> dict[str, Any]:
        self.stats["calls"] += 1
        if self.runtime is None:
            raise RuntimeError("TravelOps-LM weights are not available")
        text, conf, ms = self._complete(task, prompt, max_new_tokens, temperature)
        return {"text": text, "confidence": round(conf, 3), "provider": "travelops_lm", "latency_ms": round(ms, 1)}

    # ------------------------------------------------------------------- meta
    def model_card(self) -> dict[str, Any]:
        rt = self.runtime
        card = dict(rt.card) if rt else {"model_name": "TravelOps-LM", "status": "weights_missing", "detail": self._load_error}
        card["status"] = "loaded" if rt else "rules_only"
        card["safety_layers"] = [
            {"name": "Confidence fallback", "detail": f"outputs below {settings.LM_MIN_CONFIDENCE:.0%} mean token probability or with invalid JSON are answered by the deterministic engine"},
            {"name": "Grounding guard", "detail": "every extracted entity must be supported by the input text; unsupported values are corrected or dropped and reported"},
            {"name": "Numeric fact check", "detail": "every number and currency in a generated policy answer must appear in the source facts, otherwise the facts are quoted verbatim"},
            {"name": "Triage policy floor", "detail": "the model may escalate a disruption, never de-escalate it below the operating policy"},
            {"name": "Human-in-the-loop", "detail": "rebookings, refunds and model promotions execute only after an operator approves"},
        ]
        card["model_dir"] = str(self.model_dir)
        eval_p = Path("data/evaluation/lm_eval_report.json")
        if eval_p.exists():
            try:
                rep = json.loads(eval_p.read_text())
                card["evaluation"] = {k: v for k, v in rep.items() if k != "samples"}
                card["evaluation_samples"] = rep.get("samples", [])
            except Exception:
                pass
        card["runtime_stats"] = {
            **self.stats,
            "avg_latency_ms": round(self.stats["total_latency_ms"] / self.stats["lm_calls"], 1) if self.stats["lm_calls"] else None,
        }
        return card


lm_service = LMService()
