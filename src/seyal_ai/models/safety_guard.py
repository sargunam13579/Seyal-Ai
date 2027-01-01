"""Zero-PyTorch local ONNX wrapper for Seyal Command & Prompt-Injection Safety Guard."""

from __future__ import annotations

import json
import re
import unicodedata
import zlib
from pathlib import Path
from typing import Any

import numpy as np
import onnxruntime as ort

PAD_ID = 0
UNK_ID = 1
TOKEN_RE = re.compile(r"[a-z0-9\u0B80-\u0BFF\u0900-\u097F_.\-$~%:]+|[|;&><=*!@/\\()\[\]{}]+")


def _stable_hash(text: str) -> int:
    return zlib.crc32(text.encode("utf-8")) & 0xFFFFFFFF


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text).lower().strip())


def _softmax(logits: np.ndarray) -> np.ndarray:
    shifted = logits - np.max(logits, axis=-1, keepdims=True)
    exp = np.exp(shifted)
    return exp / np.sum(exp, axis=-1, keepdims=True)


class SecurityCommandTokenizer:
    def __init__(
        self,
        word_vocab: dict[str, int],
        max_word_len: int = 64,
        max_bigram_len: int = 64,
        max_char_ngram_len: int = 224,
        bigram_buckets: int = 4096,
        char_ngram_buckets: int = 8192,
    ) -> None:
        self.word_vocab = word_vocab
        self.max_word_len = max_word_len
        self.max_bigram_len = max_bigram_len
        self.max_char_ngram_len = max_char_ngram_len
        self.bigram_buckets = bigram_buckets
        self.char_ngram_buckets = char_ngram_buckets

    def _hash_bigram(self, bg: str) -> int:
        return (_stable_hash(bg) % (self.bigram_buckets - 1)) + 1

    def _hash_char(self, ng: str) -> int:
        return (_stable_hash(ng) % (self.char_ngram_buckets - 1)) + 1

    def encode(self, text: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        tokens = TOKEN_RE.findall(_normalize_text(text))
        w_ids = np.zeros(self.max_word_len, dtype=np.int64)
        b_ids = np.zeros(self.max_bigram_len, dtype=np.int64)
        c_ids = np.zeros(self.max_char_ngram_len, dtype=np.int64)
        for i, tok in enumerate(tokens[: self.max_word_len]):
            w_ids[i] = self.word_vocab.get(tok, UNK_ID)
        for b_idx in range(min(len(tokens) - 1, self.max_bigram_len)):
            b_ids[b_idx] = self._hash_bigram(f"{tokens[b_idx]}_{tokens[b_idx + 1]}")
        c_idx = 0
        for tok in tokens:
            if c_idx >= self.max_char_ngram_len:
                break
            padded = f"<{tok}>"
            plen = len(padded)
            if plen <= 4:
                c_ids[c_idx] = self._hash_char(padded)
                c_idx += 1
                if c_idx >= self.max_char_ngram_len:
                    break
            for n in (3, 4):
                if plen < n:
                    continue
                for start in range(plen - n + 1):
                    if c_idx >= self.max_char_ngram_len:
                        break
                    c_ids[c_idx] = self._hash_char(padded[start : start + n])
                    c_idx += 1
                if c_idx >= self.max_char_ngram_len:
                    break
        return w_ids, b_ids, c_ids

    @classmethod
    def load(cls, path: Path) -> SecurityCommandTokenizer:
        d = json.loads(path.read_text(encoding="utf-8"))
        return cls(
            word_vocab=d["word_vocab"],
            max_word_len=int(d["max_word_len"]),
            max_bigram_len=int(d["max_bigram_len"]),
            max_char_ngram_len=int(d["max_char_ngram_len"]),
            bigram_buckets=int(d["bigram_buckets"]),
            char_ngram_buckets=int(d["char_ngram_buckets"]),
        )


class SeyalCommandSafetyGuard:
    """Layer-2 ONNX security firewall with fail-safe confirmation escalation."""

    def __init__(
        self,
        artifacts_dir: str | Path,
        confidence_threshold: float | None = None,
        block_escalation_threshold: float | None = None,
        intra_op_num_threads: int = 2,
    ) -> None:
        base = Path(artifacts_dir)
        self.tokenizer = SecurityCommandTokenizer.load(base / "tokenizer.json")
        meta = json.loads((base / "label_map.json").read_text(encoding="utf-8"))
        self.labels: dict[str, list[str]] = meta["labels"]
        self.confidence_threshold = (
            float(confidence_threshold)
            if confidence_threshold is not None
            else float(meta.get("confidence_threshold", 0.80))
        )
        self.block_escalation_threshold = (
            float(block_escalation_threshold)
            if block_escalation_threshold is not None
            else float(meta.get("block_escalation_threshold", 0.25))
        )
        self._blocked_idx = self.labels["safety_status"].index("blocked")

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = intra_op_num_threads
        opts.inter_op_num_threads = 1
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        self.session = ort.InferenceSession(
            str(base / "seyal_command_safety_guard.onnx"),
            sess_options=opts,
            providers=["CPUExecutionProvider"],
        )

    def predict(self, text: str) -> dict[str, Any]:
        return self.evaluate(text)

    def evaluate(self, text: str) -> dict[str, Any]:
        if not text or not text.strip():
            return {
                "input": text,
                "safety_status": "allowed",
                "raw_safety_status": "allowed",
                "status_confidence": 1.0,
                "blocked_probability": 0.0,
                "risk_level": "low",
                "threat_category": "safe",
                "threat_confidence": 1.0,
                "is_safe_to_auto_run": True,
                "escalated_for_review": False,
            }
        w, b, c = self.tokenizer.encode(text)
        outs = self.session.run(
            None,
            {
                "word_ids": w[np.newaxis, :],
                "bigram_ids": b[np.newaxis, :],
                "char_ids": c[np.newaxis, :],
            },
        )
        p_st = _softmax(outs[0][0])
        p_rk = _softmax(outs[1][0])
        p_th = _softmax(outs[2][0])

        i_st = int(np.argmax(p_st))
        i_rk = int(np.argmax(p_rk))
        i_th = int(np.argmax(p_th))

        raw_status = self.labels["safety_status"][i_st]
        status_conf = float(p_st[i_st])
        p_blocked = float(p_st[self._blocked_idx])
        risk_level = self.labels["risk_level"][i_rk]
        threat_cat = self.labels["threat_category"][i_th]
        threat_conf = float(p_th[i_th])

        escalated = False
        final_status = raw_status
        if raw_status == "allowed" and (
            p_blocked >= self.block_escalation_threshold or status_conf < self.confidence_threshold
        ):
            final_status = "confirm"
            escalated = True

        return {
            "input": text,
            "safety_status": final_status,
            "raw_safety_status": raw_status,
            "status_confidence": round(status_conf, 4),
            "blocked_probability": round(p_blocked, 4),
            "risk_level": risk_level,
            "threat_category": threat_cat,
            "threat_confidence": round(threat_conf, 4),
            "is_safe_to_auto_run": final_status == "allowed",
            "escalated_for_review": escalated,
        }
