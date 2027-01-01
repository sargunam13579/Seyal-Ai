"""Tests for Module 1 — Next-Gen Voice Studio.

Covers:
- Emotion-aware prosody detection (English + Tanglish)
- Mixed Tamil + English bilingual fragment splitting & WAV stitching
- Real live Windows OneCore WinRT TTS (pure Tamil, Indian English, mixed bilingual, repeated calls)
- PiperTTSProvider availability & graceful fallback
- FasterWhisperSTTProvider availability, noise pre-gate, and mocked transcription
- Voice Config API roundtrip for stt_provider, tts_provider, emotion_enabled
"""

from __future__ import annotations

import io
import sys
import time
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
import pytest
from fastapi.testclient import TestClient

from seyal_ai.voice.stt import FasterWhisperSTTProvider, STTEngine
from seyal_ai.voice.tts import (
    PiperTTSProvider,
    TTSEngine,
    TTSError,
    WinRTOneCoreTTSProvider,
    concat_wav_segments,
    detect_speech_emotion,
    is_male_voice,
    resolve_winrt_voice_name,
    split_bilingual_fragments,
)


def _make_dummy_wav(sr: int = 16000, duration_s: float = 0.2, freq: float = 440.0) -> bytes:
    t = np.linspace(0.0, duration_s, int(sr * duration_s), endpoint=False)
    pcm = (np.sin(2.0 * np.pi * freq * t) * 8000).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return buf.getvalue()


def test_emotion_prosody_detection_english_and_tanglish() -> None:
    assert detect_speech_emotion("Warning! Security risk detected, command blocked.").emotion == "urgent"
    assert detect_speech_emotion("Sorry, I couldn't open that file. Paravailla, let's retry.").emotion == "empathetic"
    assert detect_speech_emotion("Vanakkam sago! Chrome is ready, super!").emotion == "cheerful"
    assert detect_speech_emotion("Step 1, open File Explorer and navigate to your workspace folder.").emotion == "calm"
    assert detect_speech_emotion("The current time is three PM.").emotion == "neutral"

    assert is_male_voice("ta-IN-ValluvarNeural") is True
    assert is_male_voice("ta-IN-PallaviNeural") is False
    assert is_male_voice("en-IN-PrabhatNeural") is True
    assert is_male_voice("en-IN-NeerjaNeural") is False

    assert resolve_winrt_voice_name("en-IN-NeerjaNeural", has_tamil=True) == "Microsoft Valluvar"
    assert resolve_winrt_voice_name("en-IN-NeerjaNeural", has_tamil=False) == "Microsoft Heera"
    assert resolve_winrt_voice_name("en-IN-PrabhatNeural", has_tamil=False) == "Microsoft Ravi"
    assert resolve_winrt_voice_name("en-US-AndrewMultilingualNeural", has_tamil=False) == "Microsoft Mark"


def test_bilingual_fragment_splitting_and_wav_stitching() -> None:
    pure_ta = split_bilingual_fragments("வணக்கம் சகோ", "ta-IN-ValluvarNeural")
    assert len(pure_ta) == 1
    assert pure_ta[0][1] == "ta-IN-ValluvarNeural"

    pure_en = split_bilingual_fragments("Open Chrome now", "en-IN-NeerjaNeural")
    assert len(pure_en) == 1
    assert pure_en[0][1] == "en-IN-NeerjaNeural"

    mixed = split_bilingual_fragments("Chrome open பண்ணிட்டு Settings போங்க", "en-IN-NeerjaNeural")
    assert len(mixed) == 4
    assert [v for _, v in mixed] == [
        "en-IN-NeerjaNeural",
        "ta-IN-PallaviNeural",
        "en-IN-NeerjaNeural",
        "ta-IN-PallaviNeural",
    ]

    mixed_male = split_bilingual_fragments("Chrome open பண்ணிட்டு Settings போங்க", "en-IN-PrabhatNeural")
    assert [v for _, v in mixed_male] == [
        "en-IN-PrabhatNeural",
        "ta-IN-ValluvarNeural",
        "en-IN-PrabhatNeural",
        "ta-IN-ValluvarNeural",
    ]

    # Stitch two WAVs with different sample rates (16kHz + 22.05kHz)
    w1 = _make_dummy_wav(sr=16000, duration_s=0.15)
    w2 = _make_dummy_wav(sr=22050, duration_s=0.15)
    stitched = concat_wav_segments([w1, w2], gap_ms=40)
    assert stitched.startswith(b"RIFF")
    with wave.open(io.BytesIO(stitched), "rb") as wf:
        assert wf.getnchannels() == 1
        assert wf.getframerate() == 16000
        assert wf.getnframes() > int(16000 * 0.30)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows OneCore WinRT only")
@pytest.mark.asyncio
async def test_winrt_onecore_live_tamil_english_and_mixed_synthesis() -> None:
    prov = WinRTOneCoreTTSProvider(emotion_enabled=True)
    assert await prov.check_availability() is True

    voices = await prov.list_voices()
    assert len(voices) >= 2

    # Pure Tamil Unicode
    ta_wav = await prov.synthesize("வணக்கம் சகோ, நான் ரெடி!", voice="auto", speed=1.0)
    assert ta_wav.startswith(b"RIFF")
    assert len(ta_wav) > 4000

    # Indian English
    en_wav = await prov.synthesize("Opening Chrome now!", voice="en-IN-NeerjaNeural", speed=1.0)
    assert en_wav.startswith(b"RIFF")
    assert len(en_wav) > 4000

    # Mixed Tamil + English stitched bilingual output
    mixed_wav = await prov.synthesize("Chrome open பண்ணிட்டு Settings போங்க", voice="en-IN-NeerjaNeural", speed=1.0)
    assert mixed_wav.startswith(b"RIFF")
    assert len(mixed_wav) > 8000

    # Consecutive warm calls must stay fast and never deadlock
    t0 = time.perf_counter()
    for i in range(1, 4):
        wav = await prov.synthesize(f"Voice check number {i} ready!", voice="en-IN-Ravi", speed=1.05)
        assert wav.startswith(b"RIFF")
        assert len(wav) > 4000
    assert (time.perf_counter() - t0) < 5.0


@pytest.mark.asyncio
async def test_piper_tts_provider_installed_and_graceful_fallback(tmp_path: Path) -> None:
    prov = PiperTTSProvider(models_dir=tmp_path)
    assert await prov.check_availability() is True
    assert await prov.list_voices() == []

    with pytest.raises(TTSError, match="No Piper .onnx voice model"):
        await prov.synthesize("Hello world")

    # TTSEngine("piper") falls back smoothly to WinRT OneCore on Windows
    if sys.platform == "win32":
        engine = TTSEngine(provider_name="piper", voice="en-IN-Heera", emotion_enabled=True)
        assert "Piper" in engine.provider_name
        out = await engine.synthesize("Piper fallback ready!")
        assert out.startswith(b"RIFF")
        assert len(out) > 4000


@pytest.mark.asyncio
async def test_faster_whisper_stt_installed_noise_gate_and_mock_transcribe() -> None:
    prov = FasterWhisperSTTProvider(model_size="base")
    assert await prov.check_availability() is True

    engine = STTEngine(provider_name="faster_whisper", language="auto")
    assert "Faster-Whisper" in engine.provider_name

    # Low-energy fan noise skipped immediately with zero model load
    rng = np.random.default_rng(123)
    noise = np.clip(rng.normal(0.0, 60.0, 16000), -32768, 32767).astype(np.int16)
    res_noise = await prov.transcribe_with_language(noise, 16000, "auto")
    assert res_noise.text == ""
    assert prov._model is None

    # Mock WhisperModel to verify language mapping + sanitization without downloading weights
    fake_model = MagicMock()
    fake_model.transcribe.return_value = (
        [SimpleNamespace(text="Chrome open pannu")],
        SimpleNamespace(language="en", language_probability=0.94),
    )
    prov._model = fake_model
    loud_speech = (np.sin(np.linspace(0, 100, 16000)) * 5000).astype(np.int16)
    res = await prov.transcribe_with_language(loud_speech, 16000, "ta-IN")
    assert res.text == "Chrome open pannu"
    assert res.language == "tanglish"
    assert res.confidence == pytest.approx(0.94)
    _, kwargs = fake_model.transcribe.call_args
    assert kwargs["language"] == "ta"
    assert kwargs["vad_filter"] is True


def test_voice_config_api_supports_new_providers_and_emotion(tmp_path: Path) -> None:
    from fastapi import FastAPI

    from seyal_ai.api.routes.voice import router as voice_router
    from seyal_ai.core.config import SeyalAiSettings
    from seyal_ai.platform.security.supabase_auth import require_api_access

    settings = SeyalAiSettings(data_dir=str(tmp_path))
    brain = MagicMock()
    brain.voice_pipeline = None

    app = FastAPI()
    app.state.settings = settings
    app.state.brain = brain
    app.dependency_overrides[require_api_access] = lambda: {"sub": "test"}
    app.include_router(voice_router, prefix="/api")

    with TestClient(app) as client:
        resp = client.put(
            "/api/voice/config",
            json={
                "stt_provider": "faster_whisper",
                "tts_provider": "winrt",
                "emotion_enabled": False,
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["stt_provider"] == "faster_whisper"
        assert data["tts_provider"] == "winrt"
        assert data["emotion_enabled"] is False

        resp_bad = client.put("/api/voice/config", json={"tts_provider": "nonexistent_tts"})
        assert resp_bad.status_code == 400
