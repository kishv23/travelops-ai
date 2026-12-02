"""LLM router: TravelOps-LM for structured work, optional larger models for free-form text.

Routing policy
--------------
* ``understand`` / ``triage`` / ``tool_call`` / ``policy``  -> TravelOps-LM (owned, on-prem, ms latency)
* ``freeform`` (narratives, summaries, traveler messages)   -> first available of
  Ollama -> OpenAI -> Anthropic -> template synthesizer. Availability is probed lazily and
  cached for 60 s so a missing provider never blocks a request.
"""

from __future__ import annotations

import time
from typing import Any

import httpx

from app.core.config import settings
from app.core.logging import logger
from app.lm.service import lm_service

STRUCTURED_TASKS = {"understand", "triage", "tool_call", "policy"}


class LLMRouter:
    def __init__(self) -> None:
        self._probe_cache: dict[str, tuple[float, bool, str]] = {}
        self.calls: dict[str, int] = {}

    # --------------------------------------------------------------- probing
    def _probe(self, name: str) -> tuple[bool, str]:
        now = time.time()
        cached = self._probe_cache.get(name)
        if cached and now - cached[0] < 60:
            return cached[1], cached[2]
        ok, detail = False, "not configured"
        try:
            if name == "travelops_lm":
                ok = lm_service.available
                detail = "loaded" if ok else "weights missing (rule engine active)"
            elif name == "ollama":
                if settings.OLLAMA_HOST:
                    r = httpx.get(f"{settings.OLLAMA_HOST.rstrip('/')}/api/tags", timeout=1.5)
                    ok = r.status_code == 200
                    detail = f"{settings.OLLAMA_MODEL} @ {settings.OLLAMA_HOST}" if ok else f"HTTP {r.status_code}"
            elif name == "openai":
                ok = bool(settings.OPENAI_API_KEY)
                detail = settings.OPENAI_MODEL_NAME if ok else "OPENAI_API_KEY not set"
            elif name == "anthropic":
                ok = bool(settings.ANTHROPIC_API_KEY)
                detail = settings.ANTHROPIC_MODEL_NAME if ok else "ANTHROPIC_API_KEY not set"
            elif name == "template":
                ok, detail = True, "deterministic synthesizer"
        except Exception as exc:
            ok, detail = False, str(exc)[:80]
        self._probe_cache[name] = (now, ok, detail)
        return ok, detail

    def providers(self) -> list[dict[str, Any]]:
        out = []
        for name, role in [
            ("travelops_lm", "structured (owned model)"),
            ("ollama", "free-form (local open model)"),
            ("openai", "free-form (cloud fallback)"),
            ("anthropic", "free-form (cloud fallback)"),
            ("template", "free-form (last resort)"),
        ]:
            ok, detail = self._probe(name)
            out.append({"name": name, "role": role, "available": ok, "detail": detail, "calls": self.calls.get(name, 0)})
        return out

    def freeform_chain(self) -> list[str]:
        pref = settings.LLM_FREEFORM_PROVIDER
        if pref != "auto":
            return [pref, "template"]
        return ["ollama", "openai", "anthropic", "template"]

    # ------------------------------------------------------------ execution
    def complete_freeform(self, prompt: str, system: str = "", max_tokens: int = 300) -> dict[str, Any]:
        for name in self.freeform_chain():
            ok, _ = self._probe(name)
            if not ok:
                continue
            try:
                t0 = time.perf_counter()
                if name == "ollama":
                    r = httpx.post(
                        f"{settings.OLLAMA_HOST.rstrip('/')}/api/generate",
                        json={"model": settings.OLLAMA_MODEL, "prompt": f"{system}\n\n{prompt}", "stream": False},
                        timeout=60,
                    )
                    r.raise_for_status()
                    text = r.json().get("response", "")
                elif name == "openai":
                    r = httpx.post(
                        "https://api.openai.com/v1/chat/completions",
                        headers={"Authorization": f"Bearer {settings.OPENAI_API_KEY}"},
                        json={"model": settings.OPENAI_MODEL_NAME, "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}], "max_tokens": max_tokens},
                        timeout=60,
                    )
                    r.raise_for_status()
                    text = r.json()["choices"][0]["message"]["content"]
                elif name == "anthropic":
                    r = httpx.post(
                        "https://api.anthropic.com/v1/messages",
                        headers={"x-api-key": settings.ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01"},
                        json={"model": settings.ANTHROPIC_MODEL_NAME, "system": system, "messages": [{"role": "user", "content": prompt}], "max_tokens": max_tokens},
                        timeout=60,
                    )
                    r.raise_for_status()
                    text = "".join(b.get("text", "") for b in r.json().get("content", []))
                else:
                    text = self._template(prompt)
                self.calls[name] = self.calls.get(name, 0) + 1
                return {"text": text.strip(), "provider": name, "latency_ms": round((time.perf_counter() - t0) * 1000, 1)}
            except Exception as exc:
                logger.warning(f"LLM provider {name} failed: {exc}")
                self._probe_cache[name] = (time.time(), False, str(exc)[:80])
        return {"text": self._template(prompt), "provider": "template", "latency_ms": 0.1}

    @staticmethod
    def _template(prompt: str) -> str:
        # Last-resort deterministic composer: echo the key facts in a friendly wrapper
        body = prompt.strip().splitlines()
        body = [l for l in body if l.strip()][-6:]
        return "Here is the summary based on verified platform data:\n" + "\n".join(f"• {l.strip()}" for l in body)

    def route(self, task: str) -> str:
        return "travelops_lm" if task in STRUCTURED_TASKS else next((n for n in self.freeform_chain() if self._probe(n)[0]), "template")


llm_router = LLMRouter()
