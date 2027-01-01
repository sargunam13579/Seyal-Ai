"""Zero-PyTorch, Zero-SciPy local ONNX wrapper for Seyal Acoustic Wake-Word Spotter."""

from __future__ import annotations

import json
import math
from collections import deque
from pathlib import Path
from typing import Any

import numpy as np
import onnxruntime as ort


def _hz_to_mel(hz: float) -> float:
    return 2595.0 * math.log10(1.0 + hz / 700.0)


def _mel_to_hz(mel: float) -> float:
    return 700.0 * (10.0 ** (mel / 2595.0) - 1.0)


def _build_mel_filterbank(
    sample_rate: int,
    n_fft: int,
    n_mels: int,
    f_min: float,
    f_max: float,
) -> np.ndarray:
    num_bins = n_fft // 2 + 1
    mel_points = np.linspace(_hz_to_mel(f_min), _hz_to_mel(f_max), n_mels + 2, dtype=np.float64)
    hz_points = np.array([_mel_to_hz(float(m)) for m in mel_points], dtype=np.float64)
    bin_points = np.floor((n_fft + 1) * hz_points / sample_rate).astype(np.int32)
    fb = np.zeros((num_bins, n_mels), dtype=np.float32)
    for m in range(1, n_mels + 1):
        left, center, right = int(bin_points[m - 1]), int(bin_points[m]), int(bin_points[m + 1])
        if center <= left:
            center = left + 1
        if right <= center:
            right = center + 1
        for k in range(max(0, left), min(num_bins, center)):
            fb[k, m - 1] = float(k - left) / float(center - left)
        for k in range(max(0, center), min(num_bins, right)):
            fb[k, m - 1] = float(right - k) / float(right - center)
    return fb


def _softmax(logits: np.ndarray) -> np.ndarray:
    shifted = logits - np.max(logits, axis=-1, keepdims=True)
    exp = np.exp(shifted)
    return exp / np.sum(exp, axis=-1, keepdims=True)


class LogMelFrontend:
    """Fast pure-NumPy 16 kHz Log-Mel extractor with BLAS-fused float32 DFT."""

    def __init__(self, cfg: dict[str, Any]) -> None:
        self.sample_rate = int(cfg["sample_rate"])
        self.clip_samples = int(round(self.sample_rate * float(cfg["clip_duration_sec"])))
        self.n_fft = int(cfg["n_fft"])
        self.win_length = int(cfg["win_length"])
        self.hop_length = int(cfg["hop_length"])
        self.n_mels = int(cfg["n_mels"])
        self.pre_emphasis = float(cfg["pre_emphasis"])
        self.rms_silence_floor = float(cfg["rms_silence_floor"])

        self.window = (
            0.5 - 0.5 * np.cos(2.0 * np.pi * np.arange(self.win_length, dtype=np.float32) / (self.win_length - 1))
        ).astype(np.float32)
        self.mel_fb = _build_mel_filterbank(
            self.sample_rate, self.n_fft, self.n_mels, float(cfg["f_min"]), float(cfg["f_max"])
        )
        self.num_frames = (self.clip_samples - self.win_length) // self.hop_length + 1
        self._n_bins = self.n_fft // 2 + 1
        self._emph = np.empty(self.clip_samples, dtype=np.float32)
        self._frames_view = np.lib.stride_tricks.sliding_window_view(self._emph, self.win_length)[
            :: self.hop_length
        ][: self.num_frames]
        n = np.arange(self.win_length, dtype=np.float64)[:, None]
        k = np.arange(self._n_bins, dtype=np.float64)[None, :]
        ang = 2.0 * np.pi * n * k / float(self.n_fft)
        win = self.window.astype(np.float64)[:, None]
        self._dft_w = np.hstack([win * np.cos(ang), -win * np.sin(ang)]).astype(np.float32)

    def normalize_waveform(self, pcm: np.ndarray) -> np.ndarray:
        arr = np.asarray(pcm)
        if arr.ndim > 1:
            arr = arr.reshape(-1)
        if arr.dtype == np.int16:
            wav = arr.astype(np.float32) / 32768.0
        else:
            wav = arr.astype(np.float32)
            if wav.size > 0 and float(np.max(np.abs(wav))) > 2.0:
                wav = wav / 32768.0
        if wav.size >= self.clip_samples:
            return wav[-self.clip_samples :]
        padded = np.zeros(self.clip_samples, dtype=np.float32)
        padded[self.clip_samples - wav.size :] = wav
        return padded

    def compute_rms(self, wav: np.ndarray) -> float:
        return 0.0 if wav.size == 0 else math.sqrt(float(np.dot(wav, wav)) / float(wav.size))

    def extract_from_normalized(self, wav: np.ndarray, out_buf: np.ndarray | None = None) -> np.ndarray:
        self._emph[0] = wav[0]
        np.multiply(wav[:-1], -self.pre_emphasis, out=self._emph[1:])
        self._emph[1:] += wav[1:]
        cs = self._frames_view @ self._dft_w
        np.square(cs, out=cs)
        power = cs[:, : self._n_bins] + cs[:, self._n_bins :]
        mel = power @ self.mel_fb
        np.maximum(mel, 1.0e-7, out=mel)
        np.log(mel, out=mel)
        if out_buf is not None:
            np.copyto(out_buf, mel.T)
            lm = out_buf
        else:
            lm = np.ascontiguousarray(mel.T)
        mean = float(lm.mean())
        std = float(lm.std())
        lm -= mean
        lm /= (std + 1.0e-5)
        return lm


class SeyalWakeWordSpotter:
    """Always-on 16 kHz acoustic wake-word spotter ('Hey Seyal' & 'Seyal AI')."""

    def __init__(self, artifacts_dir: str | Path, intra_op_num_threads: int = 2) -> None:
        base = Path(artifacts_dir)
        meta = json.loads((base / "model_meta.json").read_text(encoding="utf-8"))
        self.labels: list[str] = meta["labels"]
        self.frontend = LogMelFrontend(meta["audio"])
        self.sample_rate = self.frontend.sample_rate
        self.clip_samples = self.frontend.clip_samples
        self.threshold = float(meta.get("detection_threshold", 0.35))
        self.smoothing_window = int(meta.get("smoothing_window", 2))
        self.cooldown_samples = int(round(self.sample_rate * float(meta.get("cooldown_sec", 1.8))))
        self.eval_hop_samples = int(meta.get("eval_hop_samples", 1280))

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = intra_op_num_threads
        opts.inter_op_num_threads = 1
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        self.session = ort.InferenceSession(
            str(base / "seyal_wake_word_spotter.onnx"),
            sess_options=opts,
            providers=["CPUExecutionProvider"],
        )

        self._ring = np.zeros(self.clip_samples, dtype=np.float32)
        self._mel_in = np.empty((1, self.frontend.n_mels, self.frontend.num_frames), dtype=np.float32)
        self._samples_since_eval = 0
        self._total_samples_seen = 0
        self._last_trigger_sample = -self.cooldown_samples * 2
        self._prob_history: deque[np.ndarray] = deque(maxlen=max(1, self.smoothing_window))

    def reset_stream(self) -> None:
        self._ring.fill(0.0)
        self._samples_since_eval = 0
        self._total_samples_seen = 0
        self._last_trigger_sample = -self.cooldown_samples * 2
        self._prob_history.clear()

    def predict_waveform(self, pcm_16k: np.ndarray) -> dict[str, Any]:
        wav = self.frontend.normalize_waveform(pcm_16k)
        rms = self.frontend.compute_rms(wav)
        if rms < self.frontend.rms_silence_floor:
            return {
                "detected": False,
                "wake_word": "none",
                "wake_probability": 0.0,
                "probabilities": {lbl: (1.0 if i == 0 else 0.0) for i, lbl in enumerate(self.labels)},
                "rms_energy": round(rms, 6),
                "skipped_by_vad_floor": True,
            }
        self.frontend.extract_from_normalized(wav, out_buf=self._mel_in[0])
        logits = self.session.run(None, {"mel_features": self._mel_in})[0][0]
        probs = _softmax(logits)
        wake_prob = float(1.0 - probs[0])
        detected = wake_prob >= self.threshold
        wake_word = self.labels[1 + int(np.argmax(probs[1:]))] if detected else "none"
        return {
            "detected": detected,
            "wake_word": wake_word,
            "wake_probability": round(wake_prob, 4),
            "probabilities": {self.labels[i]: round(float(probs[i]), 4) for i in range(len(self.labels))},
            "rms_energy": round(rms, 6),
            "skipped_by_vad_floor": False,
        }

    def process_chunk(self, chunk_16k: np.ndarray) -> dict[str, Any]:
        arr = np.asarray(chunk_16k)
        if arr.ndim > 1:
            arr = arr.reshape(-1)
        if arr.dtype == np.int16:
            samples = arr.astype(np.float32) / 32768.0
        else:
            samples = arr.astype(np.float32)
            if samples.size > 0 and float(np.max(np.abs(samples))) > 2.0:
                samples = samples / 32768.0
        n = samples.size
        if n == 0:
            return {"detected": False, "wake_word": "none", "wake_probability": 0.0, "evaluated": False}
        if n >= self.clip_samples:
            self._ring[:] = samples[-self.clip_samples :]
        else:
            self._ring[:-n] = self._ring[n:]
            self._ring[-n:] = samples
        self._samples_since_eval += n
        self._total_samples_seen += n
        if self._samples_since_eval < self.eval_hop_samples:
            return {"detected": False, "wake_word": "none", "wake_probability": 0.0, "evaluated": False}
        self._samples_since_eval = 0
        if (self._total_samples_seen - self._last_trigger_sample) < self.cooldown_samples:
            return {"detected": False, "wake_word": "none", "wake_probability": 0.0, "evaluated": False, "in_cooldown": True}

        res = self.predict_waveform(self._ring)
        if res["skipped_by_vad_floor"]:
            self._prob_history.clear()
            return {**res, "evaluated": False}
        p_vec = np.array([res["probabilities"][lbl] for lbl in self.labels], dtype=np.float32)
        self._prob_history.append(p_vec)
        avg_p = np.mean(np.stack(list(self._prob_history), axis=0), axis=0)
        avg_wake_prob = float(1.0 - avg_p[0])
        if len(self._prob_history) >= self.smoothing_window and avg_wake_prob >= self.threshold:
            wake_idx = 1 + int(np.argmax(avg_p[1:]))
            self._last_trigger_sample = self._total_samples_seen
            self._prob_history.clear()
            self._ring.fill(0.0)
            return {
                "detected": True,
                "wake_word": self.labels[wake_idx],
                "wake_probability": round(avg_wake_prob, 4),
                "rms_energy": res["rms_energy"],
                "evaluated": True,
                "skipped_by_vad_floor": False,
            }
        return {
            "detected": False,
            "wake_word": "none",
            "wake_probability": round(avg_wake_prob, 4),
            "rms_energy": res["rms_energy"],
            "evaluated": True,
            "skipped_by_vad_floor": False,
        }
