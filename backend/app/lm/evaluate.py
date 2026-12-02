"""Evaluation suite for TravelOps-LM: per-task accuracy, JSON validity, entity F1, latency."""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.lm.data_gen import format_prompt
from app.lm.model import LMRuntime


def _entity_prf(pred: dict, gold: dict) -> tuple[int, int, int]:
    p_items = {(k, str(v)) for k, v in (pred or {}).items()}
    g_items = {(k, str(v)) for k, v in (gold or {}).items()}
    tp = len(p_items & g_items)
    return tp, len(p_items) - tp, len(g_items) - tp


def evaluate(runtime: LMRuntime, eval_path: str | Path, limit: int | None = 400) -> dict[str, Any]:
    recs = [json.loads(l) for l in Path(eval_path).read_text().splitlines()]
    if limit:
        # stratified: take round-robin by task
        by_task: dict[str, list] = {}
        for r in recs:
            by_task.setdefault(r["task"], []).append(r)
        recs = []
        per = max(1, limit // max(1, len(by_task)))
        for t, rs in by_task.items():
            recs.extend(rs[:per])
    stats: dict[str, dict[str, Any]] = {}
    latencies: list[float] = []
    tp = fp = fn = 0
    samples: list[dict[str, Any]] = []
    for r in recs:
        task = r["task"]
        s = stats.setdefault(task, {"n": 0, "exact": 0, "json_valid": 0, "field_hits": 0, "field_total": 0})
        s["n"] += 1
        t0 = time.perf_counter()
        text, _, conf = runtime.complete(format_prompt(task, r["prompt"]), max_new_tokens=110)
        latencies.append((time.perf_counter() - t0) * 1000)
        text = text.strip()
        if text == r["target"].strip():
            s["exact"] += 1
        if task in ("understand", "triage", "tool_call"):
            try:
                pred = json.loads(text)
                s["json_valid"] += 1
            except Exception:
                pred = {}
            gold = r["meta"] if task != "tool_call" else {"tool": r["meta"]["tool"], "args": r["meta"]["args"]}
            for k, v in gold.items():
                if k in ("entities", "args"):
                    a, b, c = _entity_prf(pred.get(k, {}), v)
                    tp, fp, fn = tp + a, fp + b, fn + c
                else:
                    s["field_total"] += 1
                    if pred.get(k) == v:
                        s["field_hits"] += 1
        else:  # policy — grounded answer: check all numbers from the gold answer are present
            import re

            gold_nums = set(re.findall(r"\d+", r["target"]))
            pred_nums = set(re.findall(r"\d+", text))
            s["field_total"] += 1
            if gold_nums <= pred_nums:
                s["field_hits"] += 1
            s["json_valid"] += 1  # n/a for free text; keep rate 100 for display
        if len(samples) < 12 and s["n"] <= 3:
            samples.append({"task": task, "prompt": r["prompt"][:160], "prediction": text[:220], "target": r["target"][:220], "confidence": round(conf, 3)})

    per_task = {}
    for t, s in stats.items():
        per_task[t] = {
            "n": s["n"],
            "exact_match": round(s["exact"] / s["n"], 4),
            "json_valid_rate": round(s["json_valid"] / s["n"], 4),
            "field_accuracy": round(s["field_hits"] / s["field_total"], 4) if s["field_total"] else None,
        }
    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
    overall_exact = sum(s["exact"] for s in stats.values()) / max(1, len(recs))
    lat_sorted = sorted(latencies)
    report = {
        "model": runtime.card.get("model_name", "TravelOps-LM"),
        "version": runtime.card.get("version"),
        "evaluated_at": datetime.now(UTC).isoformat(),
        "examples": len(recs),
        "overall_exact_match": round(overall_exact, 4),
        "entity_precision": round(prec, 4),
        "entity_recall": round(rec, 4),
        "entity_f1": round(f1, 4),
        "latency_ms": {
            "p50": round(lat_sorted[len(lat_sorted) // 2], 1),
            "p95": round(lat_sorted[int(len(lat_sorted) * 0.95)], 1),
            "mean": round(sum(latencies) / len(latencies), 1),
        },
        "per_task": per_task,
        "samples": samples,
    }
    return report


if __name__ == "__main__":
    import sys

    model_dir = sys.argv[1] if len(sys.argv) > 1 else "ml/models/travelops_lm"
    rt = LMRuntime(model_dir)
    rep = evaluate(rt, "data/lm/eval.jsonl")
    Path("data/evaluation").mkdir(parents=True, exist_ok=True)
    Path("data/evaluation/lm_eval_report.json").write_text(json.dumps(rep, indent=2))
    print(json.dumps({k: v for k, v in rep.items() if k != "samples"}, indent=2))
