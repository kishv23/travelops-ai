"""Train TravelOps-LM from scratch and export portable numpy weights + model card.

Usage (from repo root):
    PYTHONPATH=backend python -m app.lm.train --minutes 35 --out ml/models/travelops_lm
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import time
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import torch

from app.lm.data_gen import format_example, format_prompt, write_corpus
from app.lm.tokenizer import BPETokenizer
from app.lm.torch_model import LMConfig, TravelOpsLM


def build_dataset(tok: BPETokenizer, records: list[dict], n_ctx: int) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
    """Encode records into fixed-length tensors with a loss mask over the target span only."""
    xs, ys, ms = [], [], []
    pad = tok.pad_id
    for r in records:
        prompt_ids = tok.encode(format_prompt(r["task"], r["prompt"]))
        target_ids = tok.encode(r["target"]) + [tok.end_id]
        ids = (prompt_ids + target_ids)[: n_ctx + 1]
        mask = ([0] * len(prompt_ids) + [1] * len(target_ids))[: n_ctx + 1]
        x = ids[:-1]
        y = ids[1:]
        m = mask[1:]
        padn = n_ctx - len(x)
        xs.append(x + [pad] * padn)
        ys.append(y + [pad] * padn)
        ms.append(m + [0] * padn)
    return torch.tensor(xs), torch.tensor(ys), torch.tensor(ms, dtype=torch.float32)


def export_numpy(model: TravelOpsLM, path: Path) -> None:
    sd = {k: v.detach().cpu().numpy().astype(np.float32) for k, v in model.state_dict().items()}
    np.savez_compressed(path, **sd)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data/lm")
    ap.add_argument("--out", default="ml/models/travelops_lm")
    ap.add_argument("--minutes", type=float, default=30.0, help="wall-clock training budget")
    ap.add_argument("--max-steps", type=int, default=6000)
    ap.add_argument("--batch", type=int, default=48)
    ap.add_argument("--lr", type=float, default=6e-4)
    ap.add_argument("--vocab", type=int, default=2048)
    ap.add_argument("--n-ctx", type=int, default=128)
    ap.add_argument("--d-model", type=int, default=256)
    ap.add_argument("--n-layer", type=int, default=4)
    ap.add_argument("--n-head", type=int, default=8)
    ap.add_argument("--seed", type=int, default=1337)
    ap.add_argument("--regen", action="store_true")
    ap.add_argument("--init-from", default=None, help="model dir with weights.npz + tokenizer.json to continue training from")
    args = ap.parse_args()

    torch.manual_seed(args.seed)
    random.seed(args.seed)
    torch.set_num_threads(max(1, os.cpu_count() or 1))

    data_dir = Path(args.data)
    data_dir.mkdir(parents=True, exist_ok=True)
    train_p, eval_p = data_dir / "train.jsonl", data_dir / "eval.jsonl"
    if args.regen or not train_p.exists():
        print("generating corpus…", write_corpus(str(train_p), str(eval_p)))
    train_recs = [json.loads(l) for l in train_p.read_text().splitlines()]
    eval_recs = [json.loads(l) for l in eval_p.read_text().splitlines()]

    if args.init_from:
        tok = BPETokenizer.load(Path(args.init_from) / "tokenizer.json")
    else:
        tok = BPETokenizer()
        tok.train([format_example(r) for r in train_recs], vocab_size=args.vocab)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    tok.save(out / "tokenizer.json")
    print(f"tokenizer trained: vocab={tok.vocab_size}")

    X, Y, M = build_dataset(tok, train_recs, args.n_ctx)
    Xe, Ye, Me = build_dataset(tok, eval_recs, args.n_ctx)
    print(f"train tokens={int(M.sum())} examples={len(X)} eval examples={len(Xe)}")

    cfg = LMConfig(vocab_size=tok.vocab_size, n_ctx=args.n_ctx, n_layer=args.n_layer, n_head=args.n_head, d_model=args.d_model)
    model = TravelOpsLM(cfg)
    if args.init_from:
        npz = np.load(Path(args.init_from) / "weights.npz")
        model.load_state_dict({k: torch.from_numpy(npz[k]) for k in npz.files})
        print(f"continued pre-training from {args.init_from}")
    print(f"model params={model.num_params():,}")
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, betas=(0.9, 0.95), weight_decay=0.1)

    budget_s = args.minutes * 60
    t0 = time.time()
    step = 0
    n = len(X)
    history: list[dict] = []
    prev_card = None
    if args.init_from and (Path(args.init_from) / "model_card.json").exists():
        prev_card = json.loads((Path(args.init_from) / "model_card.json").read_text())
        prev_hist = prev_card.get("training", {}).get("loss_curve", [])
        step_offset = prev_hist[-1]["step"] if prev_hist else 0
        minutes_offset = prev_card.get("training", {}).get("wall_clock_minutes", 0)
    else:
        prev_hist, step_offset, minutes_offset = [], 0, 0
    warmup = 100

    def lr_at(s: int, frac: float) -> float:
        if s < warmup:
            return args.lr * (s + 1) / warmup
        return args.lr * (0.1 + 0.9 * 0.5 * (1 + math.cos(math.pi * min(1.0, frac))))

    model.train()
    perm = torch.randperm(n)
    ptr = 0
    while step < args.max_steps:
        elapsed = time.time() - t0
        if elapsed > budget_s:
            break
        if ptr + args.batch > n:
            perm = torch.randperm(n)
            ptr = 0
        idx = perm[ptr : ptr + args.batch]
        ptr += args.batch
        for g in opt.param_groups:
            g["lr"] = lr_at(step, elapsed / budget_s)
        _, loss = model(X[idx], Y[idx], M[idx])
        opt.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        opt.step()
        step += 1
        if step % 25 == 0 or step == 1:
            rec = {"step": step + step_offset, "loss": round(loss.item(), 4), "lr": opt.param_groups[0]["lr"], "elapsed_s": round(elapsed, 1)}
            history.append(rec)
            print(json.dumps(rec), flush=True)
        if step % 300 == 0:
            export_numpy(model, out / "weights.npz")

    # ---- eval loss
    model.eval()
    with torch.no_grad():
        losses = []
        for i in range(0, len(Xe), 64):
            _, l = model(Xe[i : i + 64], Ye[i : i + 64], Me[i : i + 64])
            losses.append(float(l))
    eval_loss = float(np.mean(losses))
    print(f"eval loss={eval_loss:.4f} ppl={math.exp(eval_loss):.3f}")

    export_numpy(model, out / "weights.npz")
    (out / "config.json").write_text(json.dumps(cfg.to_dict(), indent=2))

    card = {
        "model_name": "TravelOps-LM",
        "version": datetime.now(UTC).strftime("%Y.%m.%d") + "-sm",
        "architecture": "decoder-only transformer, pre-LN, tied embeddings, learned positions",
        "config": cfg.to_dict(),
        "parameters": model.num_params(),
        "tokenizer": {"type": "byte-level BPE (own implementation)", "vocab_size": tok.vocab_size},
        "training": {
            "examples": len(X),
            "target_tokens": int(M.sum()),
            "steps": step + step_offset,
            "batch_size": args.batch,
            "wall_clock_minutes": round(minutes_offset + (time.time() - t0) / 60, 1),
            "stages": ([{"stage": "pre-training", "steps": step_offset, "minutes": minutes_offset}] if step_offset else []) + [{"stage": "continued training (augmented)" if step_offset else "pre-training", "steps": step, "minutes": round((time.time() - t0) / 60, 1)}],
            "hardware": f"CPU x{os.cpu_count()}",
            "optimizer": "AdamW(β=0.9/0.95, wd=0.1), cosine LR, warmup 100",
            "final_train_loss": history[-1]["loss"] if history else None,
            "eval_loss": round(eval_loss, 4),
            "eval_perplexity": round(math.exp(eval_loss), 3),
            "loss_curve": prev_hist + history,
        },
        "tasks": ["understand", "triage", "policy", "tool_call"],
        "data": {
            "source": "synthetic travel-operations grammar (app/lm/data_gen.py)",
            "train_examples": len(X),
            "eval_examples": len(Xe),
            "license": "proprietary — generated in-house",
        },
        "intended_use": "Structured understanding, disruption triage, grounded policy answers and tool-call generation inside TravelOps AI.",
        "limitations": "Small model trained on synthetic data; free-form generation is delegated to a larger model via the LLM router.",
        "trained_at": datetime.now(UTC).isoformat(),
    }
    (out / "model_card.json").write_text(json.dumps(card, indent=2))
    print("exported to", out)


if __name__ == "__main__":
    main()
