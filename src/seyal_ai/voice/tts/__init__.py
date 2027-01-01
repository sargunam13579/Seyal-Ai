"""Seyal AI Voice — Text-to-Speech (TTS) Package.

Provides a provider-abstracted TTS engine with support for:
  - Edge TTS (online, high-quality Microsoft voices — default)
  - pyttsx3 (offline, uses Windows SAPI5 / espeak)

Supports interruption by splitting text into sentences and checking
a stop flag between each sentence.
"""

from __future__ import annotations

from .engines import (
    BaseTTSProvider,
    EdgeTTSProvider,
    KokoroTTSProvider,
    PiperTTSProvider,
    Pyttsx3TTSProvider,
    TTSEngine,
    TTSError,
    WinRTOneCoreTTSProvider,
    _edge_tts_cache,
)
from .prosody import (
    VOICE_GENDER_PROFILES,
    EmotionStyle,
    detect_speech_emotion,
    is_male_voice,
    resolve_winrt_voice_name,
)
from .sentence import (
    _split_sentences,
    concat_wav_segments,
    resolve_multilingual_voice,
    split_bilingual_fragments,
)

__all__ = [
    "TTSEngine",
    "BaseTTSProvider",
    "TTSError",
    "EdgeTTSProvider",
    "WinRTOneCoreTTSProvider",
    "PiperTTSProvider",
    "KokoroTTSProvider",
    "Pyttsx3TTSProvider",
    "EmotionStyle",
    "VOICE_GENDER_PROFILES",
    "detect_speech_emotion",
    "is_male_voice",
    "resolve_winrt_voice_name",
    "split_bilingual_fragments",
    "concat_wav_segments",
    "_split_sentences",
    "resolve_multilingual_voice",
    "_edge_tts_cache",
]
