"""Seyal AI Voice — Speech-to-Text (STT) Package.

Provides a provider-abstracted Multilingual STT engine with support for:
  - Gemini Multilingual Audio Transcriber (native code-switching, Tamil, Tanglish, Hindi, English)
  - Google Web Speech API (free, online fallback)
  - Vosk (offline, requires model download)

Supports automatic language detection and code-switching out of the box.
"""

from __future__ import annotations

from .engines import (
    BaseSTTProvider,
    FasterWhisperSTTProvider,
    GeminiMultilingualSTTProvider,
    GoogleWebSTTProvider,
    StreamingWhisperSTTProvider,
    STTEngine,
    STTError,
    TranscriptionResult,
    VoskSTTProvider,
    WhisperSTTProvider,
)
from .markers import _HINDI_MARKERS, _TANGLISH_MARKERS, detect_text_language
from .sanitizer import _audio_to_wav_bytes, sanitize_transcribed_text

__all__ = [
    "STTEngine",
    "TranscriptionResult",
    "STTError",
    "BaseSTTProvider",
    "FasterWhisperSTTProvider",
    "GeminiMultilingualSTTProvider",
    "GoogleWebSTTProvider",
    "VoskSTTProvider",
    "WhisperSTTProvider",
    "StreamingWhisperSTTProvider",
    "detect_text_language",
    "sanitize_transcribed_text",
    "_TANGLISH_MARKERS",
    "_HINDI_MARKERS",
    "_audio_to_wav_bytes",
]
