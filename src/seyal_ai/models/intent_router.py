"""Zero-PyTorch local ONNX wrapper for Seyal Intent Router."""

from __future__ import annotations

import json
import re
import unicodedata
import zlib
from pathlib import Path
from typing import Any

import numpy as np
import onnxruntime as ort

TOKEN_PATTERN = re.compile(r"[a-z0-9\u0B80-\u0BFF\u0900-\u097F]+|[+%?]")
PAD_ID = 0
UNK_ID = 1


def _stable_hash(text: str) -> int:
    return zlib.crc32(text.encode("utf-8")) & 0xFFFFFFFF


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text).lower().strip())


def _softmax(logits: np.ndarray) -> np.ndarray:
    shifted = logits - np.max(logits, axis=-1, keepdims=True)
    exp = np.exp(shifted)
    return exp / np.sum(exp, axis=-1, keepdims=True)


class IntentTokenizer:
    """Deterministic multilingual subword tokenizer (English/Tanglish/Tamil/Hindi)."""

    def __init__(
        self,
        word_vocab: dict[str, int],
        max_word_len: int = 32,
        max_bigram_len: int = 32,
        max_char_ngram_len: int = 96,
        bigram_buckets: int = 4096,
        char_ngram_buckets: int = 8192,
    ) -> None:
        self.word_vocab = word_vocab
        self.max_word_len = max_word_len
        self.max_bigram_len = max_bigram_len
        self.max_char_ngram_len = max_char_ngram_len
        self.bigram_buckets = bigram_buckets
        self.char_ngram_buckets = char_ngram_buckets

    def _hash_bigram(self, bigram: str) -> int:
        return (_stable_hash(bigram) % (self.bigram_buckets - 1)) + 1

    def _hash_char_ngram(self, ngram: str) -> int:
        return (_stable_hash(ngram) % (self.char_ngram_buckets - 1)) + 1

    def encode(self, text: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        tokens = TOKEN_PATTERN.findall(_normalize_text(text))
        word_ids = np.zeros(self.max_word_len, dtype=np.int64)
        bigram_ids = np.zeros(self.max_bigram_len, dtype=np.int64)
        char_ids = np.zeros(self.max_char_ngram_len, dtype=np.int64)

        for i, tok in enumerate(tokens[: self.max_word_len]):
            word_ids[i] = self.word_vocab.get(tok, UNK_ID)

        for b_idx in range(min(len(tokens) - 1, self.max_bigram_len)):
            bigram_ids[b_idx] = self._hash_bigram(f"{tokens[b_idx]}_{tokens[b_idx + 1]}")

        c_idx = 0
        for tok in tokens:
            if c_idx >= self.max_char_ngram_len:
                break
            padded = f"<{tok}>"
            plen = len(padded)
            if plen <= 4:
                char_ids[c_idx] = self._hash_char_ngram(padded)
                c_idx += 1
                if c_idx >= self.max_char_ngram_len:
                    break
            for n in (3, 4):
                if plen < n:
                    continue
                for start in range(plen - n + 1):
                    if c_idx >= self.max_char_ngram_len:
                        break
                    char_ids[c_idx] = self._hash_char_ngram(padded[start : start + n])
                    c_idx += 1
                if c_idx >= self.max_char_ngram_len:
                    break

        return word_ids, bigram_ids, char_ids

    @classmethod
    def load(cls, path: Path) -> IntentTokenizer:
        data = json.loads(path.read_text(encoding="utf-8"))
        return cls(
            word_vocab=data["word_vocab"],
            max_word_len=int(data["max_word_len"]),
            max_bigram_len=int(data["max_bigram_len"]),
            max_char_ngram_len=int(data["max_char_ngram_len"]),
            bigram_buckets=int(data["bigram_buckets"]),
            char_ngram_buckets=int(data["char_ngram_buckets"]),
        )


class SeyalIntentRouter:
    """Sub-millisecond CPU inference wrapper around seyal_intent_router.onnx."""

    def __init__(
        self,
        artifacts_dir: str | Path,
        confidence_threshold: float | None = None,
        intra_op_num_threads: int = 2,
    ) -> None:
        base = Path(artifacts_dir)
        self.tokenizer = IntentTokenizer.load(base / "tokenizer.json")
        meta = json.loads((base / "label_map.json").read_text(encoding="utf-8"))
        self.labels: dict[str, list[str]] = meta["labels"]
        self.confidence_threshold = (
            float(confidence_threshold)
            if confidence_threshold is not None
            else float(meta.get("confidence_threshold", 0.90))
        )

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = intra_op_num_threads
        opts.inter_op_num_threads = 1
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        self.session = ort.InferenceSession(
            str(base / "seyal_intent_router.onnx"),
            sess_options=opts,
            providers=["CPUExecutionProvider"],
        )

    def predict(self, text: str) -> dict[str, Any]:
        w, b, c = self.tokenizer.encode(text)
        outputs = self.session.run(
            None,
            {
                "word_ids": w[np.newaxis, :],
                "bigram_ids": b[np.newaxis, :],
                "char_ids": c[np.newaxis, :],
            },
        )
        p_route = _softmax(outputs[0][0])
        p_task = _softmax(outputs[1][0])
        p_action = _softmax(outputs[2][0])
        p_perm = _softmax(outputs[3][0])
        p_tier = _softmax(outputs[4][0])

        i_route = int(np.argmax(p_route))
        i_task = int(np.argmax(p_task))
        i_action = int(np.argmax(p_action))
        i_perm = int(np.argmax(p_perm))
        i_tier = int(np.argmax(p_tier))

        route_conf = float(p_route[i_route])
        tier_conf = float(p_tier[i_tier])
        is_empty = not bool(np.any(w != 0))
        return {
            "text": text,
            "route_intent": self.labels["route_intent"][i_route],
            "route_confidence": round(route_conf, 4),
            "task_type": self.labels["task_type"][i_task],
            "fast_action": self.labels["fast_action"][i_action],
            "fast_action_confidence": round(float(p_action[i_action]), 4),
            "permission_mode": self.labels["permission_mode"][i_perm],
            "complexity_tier": self.labels["complexity_tier"][i_tier],
            "complexity_confidence": round(tier_conf, 4),
            "should_fallback_to_cloud": bool(is_empty or route_conf < self.confidence_threshold),
        }
