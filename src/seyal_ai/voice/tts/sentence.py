"""Seyal AI Voice — TTS Sentence Splitting, Bilingual Mixing & WAV Stitching."""

from __future__ import annotations

import io
import re
import wave

import numpy as np

from .prosody import is_male_voice

_TAMIL_RE = re.compile(r"[\u0B80-\u0BFF]")
_LATIN_RE = re.compile(r"[A-Za-z]")
# Tokenize alternating runs of Tamil script vs non-Tamil script words
_TOKEN_RE = re.compile(r"[\u0B80-\u0BFF]+(?:\s+[\u0B80-\u0BFF]+)*|[^\u0B80-\u0BFF]+")


def _split_sentences(text: str) -> list[str]:
    """Split text into natural sentence chunks for interruptible TTS.

    Splits on sentence-ending punctuation while preserving the punctuation.
    Short fragments are merged with the previous sentence.
    """
    stripped = text.strip()
    if not stripped:
        return []

    # Split on sentence-ending punctuation
    raw = re.split(r"(?<=[.!?])\s+", stripped)
    if not raw:
        return [stripped]

    # Merge very short fragments (< 10 chars) with the previous sentence
    sentences: list[str] = []
    for part in raw:
        part = part.strip()
        if not part:
            continue
        if sentences and len(part) < 10:
            sentences[-1] = sentences[-1] + " " + part
        else:
            sentences.append(part)

    return sentences if sentences else [stripped]


def resolve_multilingual_voice(text: str, requested_voice: str = "auto") -> str:
    """Resolve the neural voice to use. If text contains Tamil script, automatically route
    to high-definition Tamil neural voices so Tamil characters are fully pronounced.
    """
    clean = text.strip()
    vl = (requested_voice or "").lower().strip()

    # Check if text contains Tamil Unicode script (U+0B80 to U+0BFF)
    has_tamil = bool(_TAMIL_RE.search(clean))
    if has_tamil and not vl.startswith("ta-"):
        return "ta-IN-ValluvarNeural" if is_male_voice(vl) else "ta-IN-PallaviNeural"

    if vl and vl not in ("", "auto", "default"):
        if vl in ("breeze", "en-us-avaneural"):
            return "en-US-AvaMultilingualNeural"
        return requested_voice

    # Fallback default if not specified
    return "en-US-AvaMultilingualNeural"


def split_bilingual_fragments(text: str, requested_voice: str = "auto") -> list[tuple[str, str]]:
    """Split mixed Tamil + English text into contiguous (fragment, voice_id) runs.

    Ensures Tamil words are spoken by a Tamil voice and English words by an
    Indian-English voice with matched gender for smooth bilingual speech.
    """
    clean = (text or "").strip()
    if not clean:
        return []

    has_tamil = bool(_TAMIL_RE.search(clean))
    has_latin = bool(_LATIN_RE.search(clean))
    if not (has_tamil and has_latin):
        return [(clean, resolve_multilingual_voice(clean, requested_voice))]

    male = is_male_voice(requested_voice)
    tamil_voice = "ta-IN-ValluvarNeural" if male else "ta-IN-PallaviNeural"
    en_voice = "en-IN-PrabhatNeural" if male else "en-IN-NeerjaNeural"

    fragments: list[tuple[str, str]] = []
    for raw_match in _TOKEN_RE.finditer(clean):
        seg = raw_match.group(0)
        if not seg:
            continue
        is_ta_seg = bool(_TAMIL_RE.search(seg))
        is_en_seg = bool(_LATIN_RE.search(seg))

        if not is_ta_seg and not is_en_seg:
            # Pure punctuation / whitespace attaches to the preceding run
            if fragments:
                prev_text, prev_voice = fragments[-1]
                fragments[-1] = (prev_text + seg, prev_voice)
            continue

        target_voice = tamil_voice if is_ta_seg else en_voice
        seg_clean = seg.strip()
        if not seg_clean:
            continue
        if fragments and fragments[-1][1] == target_voice:
            prev_text, _ = fragments[-1]
            fragments[-1] = (f"{prev_text} {seg_clean}".strip(), target_voice)
        else:
            fragments.append((seg_clean, target_voice))

    return [(t.strip(), v) for t, v in fragments if t.strip()]


def concat_wav_segments(wav_segments: list[bytes], gap_ms: int = 35) -> bytes:
    """Concatenate multiple RIFF WAV byte buffers into one seamless mono 16-bit WAV."""
    valid = [seg for seg in wav_segments if seg and seg.startswith(b"RIFF")]
    if not valid:
        return b""
    if len(valid) == 1:
        return valid[0]

    target_sr: int | None = None
    pcm_parts: list[np.ndarray] = []

    for wav_bytes in valid:
        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            sr = wf.getframerate()
            channels = wf.getnchannels()
            sampwidth = wf.getsampwidth()
            frames = wf.readframes(wf.getnframes())

        if sampwidth == 2:
            arr = np.frombuffer(frames, dtype=np.int16).astype(np.float32)
        elif sampwidth == 1:
            arr = (np.frombuffer(frames, dtype=np.uint8).astype(np.float32) - 128.0) * 256.0
        else:
            continue

        if channels > 1:
            arr = arr.reshape(-1, channels).mean(axis=1)

        if target_sr is None:
            target_sr = sr
        elif sr != target_sr and len(arr) > 1:
            new_len = max(1, int(round(len(arr) * (target_sr / float(sr)))))
            old_idx = np.linspace(0.0, 1.0, num=len(arr), dtype=np.float32)
            new_idx = np.linspace(0.0, 1.0, num=new_len, dtype=np.float32)
            arr = np.interp(new_idx, old_idx, arr).astype(np.float32)

        pcm_parts.append(np.clip(arr, -32768.0, 32767.0).astype(np.int16))

    if not pcm_parts or target_sr is None:
        return valid[0]

    gap_samples = int(target_sr * max(0, gap_ms) / 1000.0)
    gap = np.zeros(gap_samples, dtype=np.int16) if gap_samples > 0 else None

    stitched: list[np.ndarray] = []
    for idx, part in enumerate(pcm_parts):
        if idx > 0 and gap is not None:
            stitched.append(gap)
        stitched.append(part)

    merged = np.concatenate(stitched)
    out = io.BytesIO()
    with wave.open(out, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(target_sr)
        wf.writeframes(merged.tobytes())
    return out.getvalue()
