"""Numpy inference engine for TravelOps-LM (no torch dependency at serving time).

Implements the same decoder-only architecture as torch_model.py with a KV cache so
that greedy decoding of ~60 tokens costs a few milliseconds per token on CPU.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from app.lm.tokenizer import BPETokenizer


def _gelu(x: np.ndarray) -> np.ndarray:
    return 0.5 * x * (1.0 + np.tanh(math.sqrt(2.0 / math.pi) * (x + 0.044715 * x**3)))


def _layer_norm(x: np.ndarray, w: np.ndarray, b: np.ndarray, eps: float = 1e-5) -> np.ndarray:
    mu = x.mean(-1, keepdims=True)
    var = x.var(-1, keepdims=True)
    return (x - mu) / np.sqrt(var + eps) * w + b


def _softmax(x: np.ndarray, axis: int = -1) -> np.ndarray:
    x = x - x.max(axis=axis, keepdims=True)
    e = np.exp(x)
    return e / e.sum(axis=axis, keepdims=True)


class NumpyLM:
    def __init__(self, weights: dict[str, np.ndarray], config: dict):
        self.w = weights
        self.cfg = config
        self.n_layer = config["n_layer"]
        self.n_head = config["n_head"]
        self.d = config["d_model"]
        self.n_ctx = config["n_ctx"]
        self.hd = self.d // self.n_head

    @classmethod
    def load(cls, model_dir: str | Path) -> NumpyLM:
        model_dir = Path(model_dir)
        cfg = json.loads((model_dir / "config.json").read_text())
        npz = np.load(model_dir / "weights.npz")
        return cls({k: npz[k] for k in npz.files}, cfg)

    # ----------------------------------------------------------------- forward
    def _block(self, i: int, x: np.ndarray, cache: list[dict] | None) -> np.ndarray:
        p = f"blocks.{i}."
        h = _layer_norm(x, self.w[p + "ln1.weight"], self.w[p + "ln1.bias"])
        qkv = h @ self.w[p + "attn.qkv.weight"].T + self.w[p + "attn.qkv.bias"]
        q, k, v = np.split(qkv, 3, axis=-1)
        t = x.shape[0]
        q = q.reshape(t, self.n_head, self.hd).transpose(1, 0, 2)
        k = k.reshape(t, self.n_head, self.hd).transpose(1, 0, 2)
        v = v.reshape(t, self.n_head, self.hd).transpose(1, 0, 2)
        if cache is not None:
            if "k" in cache[i]:
                k = np.concatenate([cache[i]["k"], k], axis=1)
                v = np.concatenate([cache[i]["v"], v], axis=1)
            cache[i]["k"], cache[i]["v"] = k, v
        tk = k.shape[1]
        att = (q @ k.transpose(0, 2, 1)) / math.sqrt(self.hd)
        # causal mask: query positions are the last t of tk keys
        mask = np.triu(np.ones((t, tk), dtype=bool), k=tk - t + 1)
        att = np.where(mask, -1e9, att)
        att = _softmax(att, -1)
        y = (att @ v).transpose(1, 0, 2).reshape(t, self.d)
        y = y @ self.w[p + "attn.proj.weight"].T + self.w[p + "attn.proj.bias"]
        x = x + y
        h = _layer_norm(x, self.w[p + "ln2.weight"], self.w[p + "ln2.bias"])
        h = _gelu(h @ self.w[p + "mlp.0.weight"].T + self.w[p + "mlp.0.bias"])
        h = h @ self.w[p + "mlp.2.weight"].T + self.w[p + "mlp.2.bias"]
        return x + h

    def forward(self, ids: list[int], cache: list[dict] | None = None, start_pos: int = 0) -> np.ndarray:
        """Return logits for the given token ids (shape [t, vocab])."""
        t = len(ids)
        pos = np.arange(start_pos, start_pos + t)
        x = self.w["wte.weight"][ids] + self.w["wpe.weight"][pos]
        for i in range(self.n_layer):
            x = self._block(i, x, cache)
        x = _layer_norm(x, self.w["ln_f.weight"], self.w["ln_f.bias"])
        return x @ self.w["wte.weight"].T

    # ---------------------------------------------------------------- decoding
    def generate(
        self,
        prompt_ids: list[int],
        max_new_tokens: int,
        end_id: int,
        temperature: float = 0.0,
        rng: np.random.Generator | None = None,
    ) -> tuple[list[int], list[float]]:
        """Greedy / sampled decoding with KV cache. Returns (new_ids, per-token log-probs)."""
        prompt_ids = prompt_ids[-(self.n_ctx - 1) :]
        cache: list[dict] = [{} for _ in range(self.n_layer)]
        logits = self.forward(prompt_ids, cache, 0)[-1]
        out: list[int] = []
        logps: list[float] = []
        pos = len(prompt_ids)
        rng = rng or np.random.default_rng(0)
        for _ in range(max_new_tokens):
            if temperature <= 0:
                nxt = int(np.argmax(logits))
            else:
                probs = _softmax(logits / temperature)
                nxt = int(rng.choice(len(probs), p=probs))
            lp = float(np.log(_softmax(logits)[nxt] + 1e-12))
            out.append(nxt)
            logps.append(lp)
            if nxt == end_id or pos >= self.n_ctx - 1:
                break
            logits = self.forward([nxt], cache, pos)[-1]
            pos += 1
        return out, logps


class LMRuntime:
    """Tokenizer + numpy model bundle."""

    def __init__(self, model_dir: str | Path):
        self.model_dir = Path(model_dir)
        self.tok = BPETokenizer.load(self.model_dir / "tokenizer.json")
        self.model = NumpyLM.load(self.model_dir)
        card_p = self.model_dir / "model_card.json"
        self.card = json.loads(card_p.read_text()) if card_p.exists() else {}

    def complete(self, prompt: str, max_new_tokens: int = 96, temperature: float = 0.0) -> tuple[str, int, float]:
        ids = self.tok.encode(prompt)
        out, logps = self.model.generate(ids, max_new_tokens, self.tok.end_id, temperature)
        text = self.tok.decode(out)
        conf = float(np.exp(np.mean(logps))) if logps else 0.0
        return text, len(out), conf
