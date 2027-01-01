"""Seyal AI Voice — STT Transcript Sanitizer and Audio WAV Converter."""

from __future__ import annotations

import io
import re
import wave

import numpy as np

from seyal_ai.utils.logging import get_logger

log = get_logger("voice.stt.sanitizer")


def sanitize_transcribed_text(text: str) -> str:
    """Strip common STT hallucinations, subtitle metadata, JSON formatting, and timestamp artifacts."""
    if not text:
        return ""
    clean = text.strip()

    # Strip markdown code backticks if any
    clean = re.sub(r"^```(?:json)?\s*", "", clean)
    clean = re.sub(r"\s*```$", "", clean).strip()

    # Strip JSON or pseudo-JSON wrappers (e.g. {"text": "hello"} or {text: hello...})
    json_match = re.search(
        r'["\']?text["\']?\s*:\s*["\']?(.*?)(?:["\']?\s*,\s*["\']?language|["\']?\s*\}|$)',
        clean,
        re.DOTALL | re.IGNORECASE,
    )
    if json_match:
        extracted = json_match.group(1).strip()
        if extracted:
            clean = extracted

    # Clean leftover boundary braces, brackets, and quotes
    clean = re.sub(r'^[{\["\']+|[}\]"\'\s]+$', '', clean).strip()

    # Strip multi-line SRT / WebVTT timestamp ranges (e.g. "00:00:00.000 --> 00:00:01.000")
    clean = re.sub(
        r"\b\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d{1,3})?\s*-->\s*\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d{1,3})?\b",
        " ",
        clean,
    )
    # Strip inline bracketed timestamps (e.g. "[00:01.234]")
    clean = re.sub(r"\[\s*\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d{1,3})?\s*\]", " ", clean)
    clean = re.sub(r"\s+", " ", clean).strip()
    if not clean:
        return ""

    # Match pure timestamp patterns like 00:00, 00:00:00, [00:00.000], etc.
    if re.match(r"^\[?\s*\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d{1,3})?\s*\]?$", clean):
        log.info("Discarded acoustic timestamp hallucination: '%s'", clean)
        return ""
    # Match common YouTube / Whisper / Gemini subtitle artifacts & noise hallucination priors
    if re.match(r"^(subtitles? by|closed captions?|thank you for watching|amara\.org|subtitles created by|transcription by)\b", clean, re.IGNORECASE):
        log.info("Discarded subtitle metadata artifact: '%s'", clean)
        return ""
    # Match explicit or truncated silence / noise marker tokens (e.g. "[SILENCE", "SILENCE]", "(no speech)")
    if re.search(r"[\[\(]?\s*(silence|no speech|inaudible|background noise|blank_audio)\s*[\]\)]?", clean, re.IGNORECASE) and (
        len(clean) <= 24 or re.match(r"^[\[\(\s]*(silence|no speech|inaudible|background noise|music|blank_audio)[\]\)\s.]*$", clean, re.IGNORECASE)
    ):
        log.info("Discarded silence/noise marker: '%s'", clean)
        return ""
    if re.match(r"^[\[\(]?\s*music\s*[\]\)]?$", clean, re.IGNORECASE):
        log.info("Discarded silence/noise marker: '%s'", clean)
        return ""
    return clean


def _audio_to_wav_bytes(audio_data: np.ndarray, sample_rate: int = 16000) -> bytes:
    """Convert numpy array (int16 or float32) to in-memory 16-bit PCM WAV bytes."""
    if audio_data.dtype != np.int16:
        audio_int16 = (audio_data * 32767).astype(np.int16)
    else:
        audio_int16 = audio_data

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)  # 16-bit
        wf.setframerate(sample_rate)
        wf.writeframes(audio_int16.tobytes())
    buf.seek(0)
    return buf.read()
