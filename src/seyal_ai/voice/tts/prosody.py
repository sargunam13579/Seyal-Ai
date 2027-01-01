"""Seyal AI Voice — Emotion-Aware Prosody & Male/Female Voice Profiles."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class EmotionStyle:
    """Prosody adjustments derived from the sentiment/tone of a spoken reply."""

    emotion: str  # "neutral" | "cheerful" | "urgent" | "empathetic" | "calm"
    rate_delta_pct: int = 0
    pitch_delta_pct: int = 0
    pitch_delta_hz: int = 0


_URGENT_PATTERNS = re.compile(
    r"\b(warning|danger|critical|emergency|blocked|alert|stopped immediately|security risk|"
    r"error|cannot proceed|denied|unsafe|kill switch|niruthu|aapathu|stop!)\b",
    re.IGNORECASE,
)

_EMPATHETIC_PATTERNS = re.compile(
    r"\b(sorry|apologize|unfortunately|couldn'?t|unable to|failed|missed|sad|tired|"
    r"paravailla|kavalai|mannichidunga|kashtam|worried|frustrated)\b",
    re.IGNORECASE,
)

_CHEERFUL_PATTERNS = re.compile(
    r"\b(vanakkam|welcome|great|awesome|done|completed|success|ready|super|perfect|"
    r"nalla|semma|happy|congrats|hello|hey there|good morning|good evening)\b|[!😊🎉✨👍🚀]",
    re.IGNORECASE,
)

_CALM_PATTERNS = re.compile(
    r"\b(step \d|first,|second,|here is how|explain|summary|note that|overview|details)\b",
    re.IGNORECASE,
)

# Canonical Male/Female voice presets across Tamil, Indian English, and Global Neural profiles
VOICE_GENDER_PROFILES: dict[str, dict[str, str]] = {
    "tamil": {
        "female": "ta-IN-PallaviNeural",
        "male": "ta-IN-ValluvarNeural",
    },
    "indian_english": {
        "female": "en-IN-NeerjaNeural",
        "male": "en-IN-PrabhatNeural",
    },
    "global": {
        "female": "en-US-AvaMultilingualNeural",
        "male": "en-US-AndrewMultilingualNeural",
    },
    "winrt_tamil": {
        "female": "Microsoft Valluvar",  # Only installed offline Tamil OneCore voice on Windows
        "male": "Microsoft Valluvar",
    },
    "winrt_indian_english": {
        "female": "Microsoft Heera",
        "male": "Microsoft Ravi",
    },
    "winrt_global": {
        "female": "Microsoft Zira",
        "male": "Microsoft Mark",
    },
}

_MALE_TOKENS = (
    "male",
    "valluvar",
    "ravi",
    "prabhat",
    "andrew",
    "brian",
    "david",
    "mark",
    "george",
    "guy",
    "madhur",
    "midhun",
    "michael",
)

_EXPLICIT_WINRT_NAMES = (
    "valluvar",
    "heera",
    "ravi",
    "david",
    "zira",
    "mark",
    "george",
    "susan",
    "hazel",
)


def is_male_voice(voice_id: str | None) -> bool:
    """Return True if the requested voice identifier maps to a male preset."""
    vl = (voice_id or "").lower().strip()
    if "female" in vl:
        return False
    return any(tok in vl for tok in _MALE_TOKENS)


def detect_speech_emotion(text: str) -> EmotionStyle:
    """Classify reply sentiment/tone in <1ms to drive natural TTS rate & pitch prosody."""
    clean = (text or "").strip()
    if not clean:
        return EmotionStyle(emotion="neutral")

    if _URGENT_PATTERNS.search(clean):
        return EmotionStyle(emotion="urgent", rate_delta_pct=7, pitch_delta_pct=2, pitch_delta_hz=2)

    if _EMPATHETIC_PATTERNS.search(clean):
        return EmotionStyle(emotion="empathetic", rate_delta_pct=-7, pitch_delta_pct=-4, pitch_delta_hz=-3)

    if _CHEERFUL_PATTERNS.search(clean):
        return EmotionStyle(emotion="cheerful", rate_delta_pct=5, pitch_delta_pct=4, pitch_delta_hz=3)

    if len(clean) > 140 or _CALM_PATTERNS.search(clean):
        return EmotionStyle(emotion="calm", rate_delta_pct=-3, pitch_delta_pct=0, pitch_delta_hz=0)

    return EmotionStyle(emotion="neutral")


def resolve_winrt_voice_name(requested_voice: str = "auto", has_tamil: bool = False) -> str:
    """Map any requested voice ID/alias to an installed Windows OneCore WinRT DisplayName."""
    if has_tamil:
        return VOICE_GENDER_PROFILES["winrt_tamil"]["male"]

    vl = (requested_voice or "").lower().strip()

    # Honor explicit installed OneCore voice names directly
    for name in _EXPLICIT_WINRT_NAMES:
        if name in vl:
            return f"Microsoft {name.capitalize()}"

    # Indian English neural aliases -> offline Indian English OneCore voices
    if "en-in" in vl or "neerja" in vl or "prabhat" in vl or "indian" in vl:
        gender = "male" if is_male_voice(vl) else "female"
        return VOICE_GENDER_PROFILES["winrt_indian_english"][gender]

    # Explicit global US/UK aliases
    if any(tok in vl for tok in ("en-us", "en-gb", "andrew", "brian", "ava", "emma", "breeze")):
        gender = "male" if is_male_voice(vl) else "female"
        return VOICE_GENDER_PROFILES["winrt_global"][gender]

    # Default offline English voice: warm Indian English Heera / Ravi
    gender = "male" if is_male_voice(vl) else "female"
    return VOICE_GENDER_PROFILES["winrt_indian_english"][gender]
