"""Zero-PyTorch local ONNX wrapper for Seyal Task Splitter & Universal Shortcut Engine."""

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

SPAN_TOKEN_RE = re.compile(
    r"[A-Za-z0-9\u0B80-\u0BFF\u0900-\u097F_%+:\\/-]+(?:\.[A-Za-z0-9\u0B80-\u0BFF\u0900-\u097F_+]+)*|[,;&.?!]"
)
SUBTASK_TOKEN_RE = re.compile(r"[a-z0-9\u0B80-\u0BFF\u0900-\u097F]+|[+.%?]")


def _stable_hash(text: str) -> int:
    return zlib.crc32(text.encode("utf-8")) & 0xFFFFFFFF


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text).lower().strip())


def _softmax(logits: np.ndarray) -> np.ndarray:
    shifted = logits - np.max(logits, axis=-1, keepdims=True)
    exp = np.exp(shifted)
    return exp / np.sum(exp, axis=-1, keepdims=True)


class SpanWordCharTokenizer:
    def __init__(
        self,
        word_vocab: dict[str, int],
        max_tokens: int = 48,
        chars_per_token: int = 10,
        char_buckets: int = 4096,
    ) -> None:
        self.word_vocab = word_vocab
        self.max_tokens = max_tokens
        self.chars_per_token = chars_per_token
        self.char_buckets = char_buckets

    def _hash_char(self, ngram: str) -> int:
        return (_stable_hash(ngram) % (self.char_buckets - 1)) + 1

    def encode_text(self, text: str) -> tuple[np.ndarray, np.ndarray, list[tuple[str, int, int]]]:
        spans: list[tuple[str, int, int]] = []
        for m in SPAN_TOKEN_RE.finditer(text):
            spans.append((unicodedata.normalize("NFKC", m.group(0)).lower(), m.start(), m.end()))
            if len(spans) >= self.max_tokens:
                break
        w_ids = np.zeros(self.max_tokens, dtype=np.int64)
        c_ids = np.zeros((self.max_tokens, self.chars_per_token), dtype=np.int64)
        for i, (tok, _, _) in enumerate(spans):
            w_ids[i] = self.word_vocab.get(tok, UNK_ID)
            padded = f"<{tok}>"
            plen = len(padded)
            k = 0
            if plen <= 4:
                c_ids[i, k] = self._hash_char(padded)
                k += 1
            for n in (3, 4):
                if plen < n or k >= self.chars_per_token:
                    continue
                for start in range(plen - n + 1):
                    if k >= self.chars_per_token:
                        break
                    c_ids[i, k] = self._hash_char(padded[start : start + n])
                    k += 1
        return w_ids, c_ids, spans

    @classmethod
    def load(cls, path: Path) -> SpanWordCharTokenizer:
        d = json.loads(path.read_text(encoding="utf-8"))
        return cls(
            word_vocab=d["word_vocab"],
            max_tokens=int(d["max_tokens"]),
            chars_per_token=int(d["chars_per_token"]),
            char_buckets=int(d["char_buckets"]),
        )


class SubtaskSubwordTokenizer:
    def __init__(
        self,
        word_vocab: dict[str, int],
        max_word_len: int = 32,
        max_bigram_len: int = 32,
        max_char_ngram_len: int = 160,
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

    def encode_batch(self, texts: list[str]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        bs = len(texts)
        w_arr = np.zeros((bs, self.max_word_len), dtype=np.int64)
        b_arr = np.zeros((bs, self.max_bigram_len), dtype=np.int64)
        c_arr = np.zeros((bs, self.max_char_ngram_len), dtype=np.int64)
        for row, text in enumerate(texts):
            tokens = SUBTASK_TOKEN_RE.findall(_normalize_text(text))
            for i, tok in enumerate(tokens[: self.max_word_len]):
                w_arr[row, i] = self.word_vocab.get(tok, UNK_ID)
            for b_idx in range(min(len(tokens) - 1, self.max_bigram_len)):
                b_arr[row, b_idx] = self._hash_bigram(f"{tokens[b_idx]}_{tokens[b_idx + 1]}")
            c_idx = 0
            for tok in tokens:
                if c_idx >= self.max_char_ngram_len:
                    break
                padded = f"<{tok}>"
                plen = len(padded)
                if plen <= 4:
                    c_arr[row, c_idx] = self._hash_char(padded)
                    c_idx += 1
                    if c_idx >= self.max_char_ngram_len:
                        break
                for n in (3, 4):
                    if plen < n:
                        continue
                    for start in range(plen - n + 1):
                        if c_idx >= self.max_char_ngram_len:
                            break
                        c_arr[row, c_idx] = self._hash_char(padded[start : start + n])
                        c_idx += 1
                    if c_idx >= self.max_char_ngram_len:
                        break
        return w_arr, b_arr, c_arr

    @classmethod
    def load(cls, path: Path) -> SubtaskSubwordTokenizer:
        d = json.loads(path.read_text(encoding="utf-8"))
        return cls(
            word_vocab=d["word_vocab"],
            max_word_len=int(d["max_word_len"]),
            max_bigram_len=int(d["max_bigram_len"]),
            max_char_ngram_len=int(d["max_char_ngram_len"]),
            bigram_buckets=int(d["bigram_buckets"]),
            char_ngram_buckets=int(d["char_ngram_buckets"]),
        )


class SeyalTaskSplitterShortcut:
    """Splits compound commands, resolves 68 Windows shortcuts, and builds parallel waves."""

    def __init__(
        self,
        artifacts_dir: str | Path,
        shortcut_confidence_threshold: float | None = None,
        intra_op_num_threads: int = 2,
    ) -> None:
        base = Path(artifacts_dir)
        meta = json.loads((base / "label_map.json").read_text(encoding="utf-8"))
        self.splitter_tags: list[str] = meta["splitter_tags"]
        self.cls_labels: dict[str, list[str]] = meta["classifier_labels"]
        self.shortcut_threshold = (
            float(shortcut_confidence_threshold)
            if shortcut_confidence_threshold is not None
            else float(meta.get("shortcut_confidence_threshold", 0.80))
        )
        self.splitter_tok = SpanWordCharTokenizer.load(base / "splitter_tokenizer.json")
        self.cls_tok = SubtaskSubwordTokenizer.load(base / "classifier_tokenizer.json")

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = intra_op_num_threads
        opts.inter_op_num_threads = 1
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        self.splitter_sess = ort.InferenceSession(
            str(base / "seyal_task_splitter.onnx"),
            sess_options=opts,
            providers=["CPUExecutionProvider"],
        )
        self.cls_sess = ort.InferenceSession(
            str(base / "seyal_shortcut_classifier.onnx"),
            sess_options=opts,
            providers=["CPUExecutionProvider"],
        )

    def split_tasks(self, text: str) -> list[dict[str, Any]]:
        clean = text.strip()
        if not clean:
            return []
        w_ids, c_ids, spans = self.splitter_tok.encode_text(clean)
        if not spans:
            return [{"index": 0, "text": clean, "depends_on_previous": False, "boundary_confidence": 1.0}]

        logits = self.splitter_sess.run(
            None,
            {"word_ids": w_ids[np.newaxis, :], "char_ids": c_ids[np.newaxis, :, :]},
        )[0][0]
        probs = _softmax(logits[: len(spans)])
        pred_ids = np.argmax(probs, axis=-1)

        segments: list[dict[str, Any]] = []
        cur_start: int | None = None
        cur_end: int | None = None
        cur_dep = False
        cur_conf = 1.0

        def _flush() -> None:
            nonlocal cur_start, cur_end, cur_dep, cur_conf
            if cur_start is not None and cur_end is not None:
                slice_txt = clean[cur_start:cur_end].strip(" ,;&")
                if slice_txt:
                    segments.append(
                        {
                            "index": len(segments),
                            "text": slice_txt,
                            "depends_on_previous": bool(cur_dep),
                            "boundary_confidence": round(float(cur_conf), 4),
                        }
                    )
            cur_start = None
            cur_end = None
            cur_dep = False
            cur_conf = 1.0

        for idx, ((_, st, en), tag_id) in enumerate(zip(spans, pred_ids, strict=False)):
            tag = self.splitter_tags[int(tag_id)]
            conf = float(probs[idx, int(tag_id)])
            if tag == "O_DELIM":
                _flush()
            elif tag in ("B_NEW_INDEP", "B_NEW_SEQ"):
                _flush()
                cur_start = st
                cur_end = en
                cur_dep = tag == "B_NEW_SEQ"
                cur_conf = conf
            else:
                if cur_start is None:
                    cur_start = st
                    cur_dep = False
                    cur_conf = conf
                cur_end = en

        _flush()
        if not segments:
            return [{"index": 0, "text": clean, "depends_on_previous": False, "boundary_confidence": 1.0}]
        segments[0]["depends_on_previous"] = False
        return segments

    def classify_shortcut(self, text: str) -> dict[str, Any]:
        return self.classify_subtasks_batch([text])[0]

    def classify_subtasks_batch(self, texts: list[str]) -> list[dict[str, Any]]:
        if not texts:
            return []
        w_arr, b_arr, c_arr = self.cls_tok.encode_batch(texts)
        outs = self.cls_sess.run(None, {"word_ids": w_arr, "bigram_ids": b_arr, "char_ids": c_arr})
        results: list[dict[str, Any]] = []
        for i, txt in enumerate(texts):
            p_mode = _softmax(outs[0][i])
            p_key = _softmax(outs[1][i])
            p_mouse = _softmax(outs[2][i])
            i_mode = int(np.argmax(p_mode))
            i_key = int(np.argmax(p_key))
            i_mouse = int(np.argmax(p_mouse))

            exec_mode = self.cls_labels["execution_mode"][i_mode]
            raw_key = self.cls_labels["shortcut_key"][i_key]
            key_conf = float(p_key[i_key])
            mouse_override = self.cls_labels["mouse_override"][i_mouse] == "true"

            if mouse_override or exec_mode == "conversational" or key_conf < self.shortcut_threshold:
                final_key = "NONE"
            else:
                final_key = raw_key
            results.append(
                {
                    "text": txt,
                    "execution_mode": exec_mode,
                    "execution_mode_confidence": round(float(p_mode[i_mode]), 4),
                    "shortcut_key": final_key,
                    "shortcut_confidence": round(key_conf, 4),
                    "mouse_override": mouse_override,
                }
            )
        return results

    def analyze(self, text: str) -> dict[str, Any]:
        segments = self.split_tasks(text)
        if not segments:
            return {"text": text, "is_multi_task": False, "sub_tasks": [], "execution_plan_waves": []}
        classified = self.classify_subtasks_batch([s["text"] for s in segments])
        sub_tasks: list[dict[str, Any]] = []
        for seg, cls in zip(segments, classified, strict=False):
            sub_tasks.append(
                {
                    "index": seg["index"],
                    "text": seg["text"],
                    "depends_on_previous": seg["depends_on_previous"],
                    "boundary_confidence": seg["boundary_confidence"],
                    "execution_mode": cls["execution_mode"],
                    "execution_mode_confidence": cls["execution_mode_confidence"],
                    "shortcut_key": cls["shortcut_key"],
                    "shortcut_confidence": cls["shortcut_confidence"],
                    "mouse_override": cls["mouse_override"],
                }
            )

        waves: list[dict[str, Any]] = []
        bg_indices = [
            t["index"]
            for t in sub_tasks
            if t["execution_mode"] == "background_parallel" and not t["depends_on_previous"]
        ]
        placed: set[int] = set()
        if bg_indices:
            waves.append({"mode": "parallel", "task_indices": bg_indices})
            placed.update(bg_indices)
        for t in sub_tasks:
            if t["index"] not in placed:
                waves.append({"mode": "sequential", "task_indices": [t["index"]]})
                placed.add(t["index"])

        return {
            "text": text,
            "is_multi_task": len(sub_tasks) > 1,
            "sub_tasks": sub_tasks,
            "execution_plan_waves": waves,
        }
