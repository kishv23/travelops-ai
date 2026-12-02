"""TravelOps-LM byte-level BPE tokenizer (owned implementation, no external dependencies).

Training works on a word-frequency table (classic Sennrich-style BPE) which keeps it fast
enough to train a ~2k vocabulary on a multi-megabyte corpus in pure Python.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

SPECIAL_TOKENS = [
    "<|pad|>",
    "<|end|>",
    "<|assistant|>",
    "<|task:understand|>",
    "<|task:triage|>",
    "<|task:policy|>",
    "<|task:tool_call|>",
    "<|task:chat|>",
]

# GPT-2 style pre-tokenisation: words, numbers, punctuation, whitespace kept with the next word
_PRETOK = re.compile(r" ?[A-Za-z]+| ?[0-9]+| ?[^\sA-Za-z0-9]+|\s+(?!\S)|\s+")
_SPECIAL_RE = re.compile("(" + "|".join(re.escape(t) for t in SPECIAL_TOKENS) + ")")


class BPETokenizer:
    def __init__(self) -> None:
        self.merges: dict[tuple[int, int], int] = {}
        self.vocab: dict[int, bytes] = {i: bytes([i]) for i in range(256)}
        self.special: dict[str, int] = {}
        self._cache: dict[str, list[int]] = {}

    # ------------------------------------------------------------------ props
    @property
    def vocab_size(self) -> int:
        return len(self.vocab) + len(self.special)

    @property
    def pad_id(self) -> int:
        return self.special["<|pad|>"]

    @property
    def end_id(self) -> int:
        return self.special["<|end|>"]

    # --------------------------------------------------------------- training
    def train(self, texts: list[str], vocab_size: int = 2048, verbose: bool = False) -> None:
        n_merges = vocab_size - 256 - len(SPECIAL_TOKENS)
        word_freq: Counter[tuple[int, ...]] = Counter()
        for t in texts:
            for part in _SPECIAL_RE.split(t):
                if not part or part in SPECIAL_TOKENS:
                    continue
                for w in _PRETOK.findall(part):
                    word_freq[tuple(w.encode("utf-8"))] += 1
        words: list[list[int]] = [list(w) for w in word_freq]
        freqs: list[int] = list(word_freq.values())

        def pair_counts() -> Counter[tuple[int, int]]:
            pc: Counter[tuple[int, int]] = Counter()
            for w, f in zip(words, freqs, strict=True):
                for a, b in zip(w, w[1:], strict=False):
                    pc[(a, b)] += f
            return pc

        pc = pair_counts()
        next_id = 256
        for i in range(n_merges):
            if not pc:
                break
            pair, cnt = pc.most_common(1)[0]
            if cnt < 2:
                break
            self.merges[pair] = next_id
            self.vocab[next_id] = self.vocab[pair[0]] + self.vocab[pair[1]]
            # apply merge to words that contain the pair, updating counts incrementally
            for idx, w in enumerate(words):
                if len(w) < 2:
                    continue
                j = 0
                changed = False
                while j < len(w) - 1:
                    if w[j] == pair[0] and w[j + 1] == pair[1]:
                        f = freqs[idx]
                        # remove old neighbouring pair counts
                        if j > 0:
                            pc[(w[j - 1], w[j])] -= f
                        if j + 2 < len(w):
                            pc[(w[j + 1], w[j + 2])] -= f
                        w[j : j + 2] = [next_id]
                        if j > 0:
                            pc[(w[j - 1], next_id)] += f
                        if j + 1 < len(w):
                            pc[(next_id, w[j + 1])] += f
                        changed = True
                    j += 1
                if changed:
                    pass
            del pc[pair]
            next_id += 1
            if verbose and i % 200 == 0:
                print(f"merge {i}/{n_merges}: {self.vocab[next_id - 1]!r} ({cnt})")
        for t in SPECIAL_TOKENS:
            self.special[t] = next_id
            next_id += 1
        self._cache.clear()

    # --------------------------------------------------------------- encoding
    def _encode_word(self, word: str) -> list[int]:
        if word in self._cache:
            return self._cache[word]
        ids = list(word.encode("utf-8"))
        while len(ids) >= 2:
            best = None
            best_rank = None
            for a, b in zip(ids, ids[1:], strict=False):
                r = self.merges.get((a, b))
                if r is not None and (best_rank is None or r < best_rank):
                    best, best_rank = (a, b), r
            if best is None:
                break
            new: list[int] = []
            j = 0
            while j < len(ids):
                if j < len(ids) - 1 and ids[j] == best[0] and ids[j + 1] == best[1]:
                    new.append(best_rank)  # type: ignore[arg-type]
                    j += 2
                else:
                    new.append(ids[j])
                    j += 1
            ids = new
        self._cache[word] = ids
        return ids

    def encode(self, text: str) -> list[int]:
        out: list[int] = []
        for part in _SPECIAL_RE.split(text):
            if not part:
                continue
            if part in self.special:
                out.append(self.special[part])
                continue
            for w in _PRETOK.findall(part):
                out.extend(self._encode_word(w))
        return out

    def decode(self, ids: list[int], skip_special: bool = True) -> str:
        inv_special = {v: k for k, v in self.special.items()}
        buf = bytearray()
        pieces: list[str] = []
        for i in ids:
            if i in inv_special:
                if buf:
                    pieces.append(buf.decode("utf-8", errors="replace"))
                    buf = bytearray()
                if not skip_special:
                    pieces.append(inv_special[i])
            else:
                buf.extend(self.vocab.get(i, b""))
        if buf:
            pieces.append(buf.decode("utf-8", errors="replace"))
        return "".join(pieces)

    # ------------------------------------------------------------ persistence
    def save(self, path: str | Path) -> None:
        data = {
            "merges": [[a, b, m] for (a, b), m in self.merges.items()],
            "special": self.special,
        }
        Path(path).write_text(json.dumps(data))

    @classmethod
    def load(cls, path: str | Path) -> BPETokenizer:
        tok = cls()
        data = json.loads(Path(path).read_text())
        for a, b, m in data["merges"]:
            tok.merges[(a, b)] = m
            tok.vocab[m] = tok.vocab[a] + tok.vocab[b]
        tok.special = data["special"]
        return tok
