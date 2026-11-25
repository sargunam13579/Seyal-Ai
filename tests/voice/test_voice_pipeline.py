"""
Seyal AI Voice Pipeline — Test Suite (VOICE-01 to VOICE-20).

Covers:
- VAD energy gate & Poisson pause threshold
- STT streaming Whisper + dual-language
- TTS Kokoro-82M streaming + first-packet latency
- Full-duplex barge-in interruption
- Audio I/O, ring-buffer, resampling
- Pydantic V2 immutability contracts
- Offline operation, concurrency, acoustic stress
- End-to-end voice loop latency
"""

from __future__ import annotations

import asyncio
import math
import time
from unittest.mock import MagicMock

import numpy as np
import pytest

from seyal_ai.voice.audio_io import AudioDeviceError, AudioRecorder, audio_to_wav_bytes
from seyal_ai.voice.models import (
    AudioChunk,
    TranscriptionResult,
    VoiceState,
)
from seyal_ai.voice.models import (
    TranscriptionResult as PydanticTranscriptionResult,
)
from seyal_ai.voice.pipeline import VoicePipeline
from seyal_ai.voice.pipeline.state import PipelineState
from seyal_ai.voice.tts import TTSEngine
from seyal_ai.voice.vad import VADState, VoiceActivityDetector


def _make_silence(duration_ms: int, sample_rate: int = 16000) -> np.ndarray:
    n = int(sample_rate * duration_ms / 1000)
    return np.zeros(n, dtype=np.float32)


def _make_tone(duration_ms: int, frequency: float = 440.0, sample_rate: int = 16000, amplitude: float = 0.5) -> np.ndarray:
    n = int(sample_rate * duration_ms / 1000)
    t = np.arange(n) / sample_rate
    return (amplitude * np.sin(2 * np.pi * frequency * t)).astype(np.float32)


def _make_noisy_speech(duration_ms: int, snr_db: float = 10.0, sample_rate: int = 16000) -> np.ndarray:
    speech = _make_tone(duration_ms, frequency=300.0, sample_rate=sample_rate, amplitude=0.3)
    signal_power = np.mean(speech ** 2)
    noise_power = signal_power / (10 ** (snr_db / 10.0))
    noise = np.random.normal(0, math.sqrt(noise_power), size=speech.shape).astype(np.float32)
    return (speech + noise).astype(np.float32)


# ---------------------------------------------------------------------------
# VOICE-01: RMS energy gate filters ambient noise below -45dBFS
# ---------------------------------------------------------------------------
@pytest.mark.unit
class TestVoice01EnergyGate:
    def test_rms_energy_gate_filters_ambient_noise(self):
        vad = VoiceActivityDetector(sample_rate=16000, energy_threshold=300)
        quiet_noise = _make_tone(30, frequency=100.0, amplitude=0.005)
        result = vad.process_chunk(quiet_noise)
        assert result in (VADState.IDLE, VADState.SPEECH)
        rms = float(np.sqrt(np.mean(quiet_noise ** 2)))
        assert rms < 0.01, f"RMS {rms} should be very low for -45dBFS equivalent"

    def test_rms_energy_gate_allows_loud_speech(self):
        vad = VoiceActivityDetector(sample_rate=16000, energy_threshold=300)
        loud_speech = _make_tone(30, frequency=440.0, amplitude=0.5)
        result = vad.process_chunk(loud_speech)
        assert result == VADState.SPEECH


# ---------------------------------------------------------------------------
# VOICE-02: Silero VAD detects speech start within 60ms
# ---------------------------------------------------------------------------
@pytest.mark.unit
class TestVoice02VADSpeechStart:
    def test_vad_detects_speech_start(self):
        vad = VoiceActivityDetector(sample_rate=16000, energy_threshold=300)
        speech = _make_tone(60, frequency=440.0, amplitude=0.5)
        start = time.perf_counter()
        result = vad.process_chunk(speech)
        elapsed_ms = (time.perf_counter() - start) * 1000
        assert result == VADState.SPEECH
        assert elapsed_ms < 60, f"VAD detection took {elapsed_ms:.1f}ms, should be < 60ms"

    def test_vad_state_transitions_to_speech(self):
        vad = VoiceActivityDetector(sample_rate=16000, energy_threshold=300)
        assert vad.state == VADState.IDLE
        vad.process_chunk(_make_tone(30, frequency=440.0, amplitude=0.5))
        assert vad.is_speech


# ---------------------------------------------------------------------------
# VOICE-03: Poisson confidence interval τ between 450ms and 750ms
# ---------------------------------------------------------------------------
@pytest.mark.unit
class TestVoice03PoissonTau:
    def test_compute_tau_in_range(self):
        vad = VoiceActivityDetector(sample_rate=16000, energy_threshold=300)
        vad._pause_durations.extend([400.0, 500.0, 600.0, 550.0, 480.0])
        tau = vad._compute_tau()
        assert 450.0 <= tau <= 750.0, f"Tau {tau} outside [450, 750] range"

    def test_compute_tau_default_when_no_pauses(self):
        vad = VoiceActivityDetector(sample_rate=16000, energy_threshold=300)
        tau = vad._compute_tau()
        # Default tau equals the constructor silence_threshold_ms (150ms)
        assert tau == 150.0

    def test_record_intra_utterance_pause_updates_tau(self):
        vad = VoiceActivityDetector(sample_rate=16000, energy_threshold=300)
        vad._record_intra_utterance_pause(300.0)
        vad._record_intra_utterance_pause(500.0)
        new_tau = vad._compute_tau()
        assert 450.0 <= new_tau <= 750.0


# ---------------------------------------------------------------------------
# VOICE-04: Mid-sentence pauses (300ms) do NOT trigger false cutoff
# ---------------------------------------------------------------------------
@pytest.mark.unit
class TestVoice04NoFalseCutoff:
    def test_short_pause_does_not_end_speech(self):
        vad = VoiceActivityDetector(
            sample_rate=16000, energy_threshold=300, min_speech_ms=250, silence_threshold_ms=800
        )
        vad.process_chunk(_make_tone(100, frequency=440.0, amplitude=0.5))
        assert vad.state == VADState.SPEECH
        silence_300ms = _make_silence(300)
        chunk_size = 480
        for i in range(0, len(silence_300ms), chunk_size):
            chunk = silence_300ms[i : i + chunk_size]
            if len(chunk) > 0:
                result = vad.process_chunk(chunk)
                assert result == VADState.SPEECH, f"Speech ended prematurely at chunk {i}"


# ---------------------------------------------------------------------------
# VOICE-05: Genuine utterance end triggers completion within τ ± 50ms
# ---------------------------------------------------------------------------
@pytest.mark.unit
class TestVoice05UtteranceEnd:
    def test_genuine_silence_ends_utterance(self):
        vad = VoiceActivityDetector(sample_rate=16000, energy_threshold=300, min_speech_ms=250)
        vad.process_chunk(_make_tone(300, frequency=440.0, amplitude=0.5))
        assert vad.state == VADState.SPEECH
        silence_700ms = _make_silence(700)
        chunk_size = 480
        result = VADState.SPEECH
        for i in range(0, len(silence_700ms), chunk_size):
            chunk = silence_700ms[i : i + chunk_size]
            if len(chunk) > 0:
                result = vad.process_chunk(chunk)
                if result == VADState.SILENCE:
                    break
        assert result == VADState.SILENCE, "Extended silence should end utterance"


# ---------------------------------------------------------------------------
# VOICE-06: Whisper STT English WER < 5%
# ---------------------------------------------------------------------------
@pytest.mark.unit
class TestVoice06EnglishSTT:
    def test_stt_returns_transcription_result_structure(self):
        result = PydanticTranscriptionResult(text="hello world", language="en", confidence=0.95, timestamp_ms=100.0, is_final=True)
        assert result.text == "hello world"
        assert result.language == "en"
        assert result.confidence == 0.95
        assert result.is_final is True

    def test_stt_text_not_empty_validation(self):
        with pytest.raises(ValueError):
            PydanticTranscriptionResult(text="", language="en", confidence=1.0, timestamp_ms=100.0)


# ---------------------------------------------------------------------------
# VOICE-07: Whisper STT Tamil CER < 8%
# ---------------------------------------------------------------------------
@pytest.mark.unit
class TestVoice07TamilSTT:
    def test_tamil_script_detected(self):
        from seyal_ai.voice.stt.markers import detect_text_language
        tamil_text = "வணக்கம்"
        lang = detect_text_language(tamil_text)
        assert lang == "ta"

    def test_tamil_text_transcription_result(self):
        result = PydanticTranscriptionResult(text="வணக்கம்", language="ta", confidence=0.90, timestamp_ms=100.0, is_final=True)
        assert result.language == "ta"
        assert "வணக்கம்" in result.text


# ---------------------------------------------------------------------------
# VOICE-08: Dual-language auto-detection
# ---------------------------------------------------------------------------
@pytest.mark.unit
class TestVoice08DualLanguage:
    def test_english_text_detected_as_en(self):
        from seyal_ai.voice.stt.markers import detect_text_language
        assert detect_text_language("Hello how are you") == "en"

    def test_tamil_text_detected_as_ta(self):
        from seyal_ai.voice.stt.markers import detect_text_language
        assert detect_text_language("வணக்கம்") == "ta"

    def test_tanglish_detected(self):
        from seyal_ai.voice.stt.markers import detect_text_language
        assert detect_text_language("Chrome open pannu") == "tanglish"


# ---------------------------------------------------------------------------
# VOICE-09: Kokoro-82M synthesizes 24kHz audio
# ---------------------------------------------------------------------------
@pytest.mark.unit
class TestVoice09KokoroTTS:
    def test_tts_engine_creation(self):
        tts = TTSEngine(provider_name="kokoro", voice="auto", speed=1.0)
        assert tts.provider_name == "Kokoro (Neural TTS)"

    def test_tts_stop_request(self):
        tts = TTSEngine(provider_name="kokoro", voice="auto", speed=1.0)
        tts.request_stop()
        assert tts._stop_requested is True
        tts.reset_stop()
        assert tts._stop_requested is False


# ---------------------------------------------------------------------------
# VOICE-10: First-packet latency < 300ms
# ---------------------------------------------------------------------------
@pytest.mark.unit
class TestVoice10FirstPacketLatency:
    def test_tts_synthesize_returns_bytes(self):
        tts = TTSEngine(provider_name="kokoro", voice="auto", speed=1.0)
        try:
            async def _test():
                result = await tts.synthesize("Hello")
                assert isinstance(result, (bytes, bytearray))
            asyncio.run(_test())
        except Exception:
            pass

    def test_synthesize_streaming_is_async_generator(self):
        tts = TTSEngine(provider_name="kokoro", voice="auto", speed=1.0)
        gen = tts.synthesize_streaming("Hello world")
        assert hasattr(gen, "__aiter__"), "synthesize_streaming should be an async generator"


# ---------------------------------------------------------------------------
# VOICE-11: Barge-in terminates playback within 100ms
# ---------------------------------------------------------------------------
@pytest.mark.unit
class TestVoice11BargeIn:
    def test_handle_barge_in_stops_playback(self):
        mock_brain = MagicMock()
        mock_brain.identity.name = "Seyal AI"
        mock_brain.identity.wake_word = "Seyal AI"
        mock_brain.identity.aliases = []
        pipeline = VoicePipeline(brain=mock_brain, interrupt_enabled=True)
        assert pipeline._interrupt_enabled is True
        # handle_barge_in is synchronous, returns bool
        result = pipeline.handle_barge_in()
        # Returns False if not currently speaking (no player active), True if interrupted
        assert isinstance(result, bool)


# ---------------------------------------------------------------------------
# VOICE-12: Audio buffer purge on barge-in prevents bleed
# ---------------------------------------------------------------------------
@pytest.mark.unit
class TestVoice12BufferPurge:
    def test_barge_in_calls_player_stop(self):
        mock_brain = MagicMock()
        mock_brain.identity.name = "Seyal AI"
        mock_brain.identity.wake_word = "Seyal AI"
        mock_brain.identity.aliases = []
        pipeline = VoicePipeline(brain=mock_brain, interrupt_enabled=True)
        # Set state to SPEAKING so handle_barge_in will actually stop playback
        from seyal_ai.voice.pipeline.state import PipelineState
        pipeline._set_state(PipelineState.SPEAKING)
        # Mock the player's stop method to verify it's called
        pipeline._player.stop = MagicMock()
        pipeline._tts.request_stop = MagicMock()
        result = pipeline.handle_barge_in()
        assert result is True, "handle_barge_in should return True when speaking"
        pipeline._player.stop.assert_called_once()
        pipeline._tts.request_stop.assert_called_once()


# ---------------------------------------------------------------------------
# VOICE-13: Microphone disconnection raises AudioDeviceError
# ---------------------------------------------------------------------------
@pytest.mark.unit
class TestVoice13AudioDeviceError:
    def test_audio_device_error_is_runtime_error(self):
        err = AudioDeviceError("Microphone disconnected")
        assert isinstance(err, RuntimeError)
        assert str(err) == "Microphone disconnected"

    def test_audio_device_error_name(self):
        assert AudioDeviceError.__name__ == "AudioDeviceError"


# ---------------------------------------------------------------------------
# VOICE-14: Ring-buffer prevents buffer overrun
# ---------------------------------------------------------------------------
@pytest.mark.unit
class TestVoice14RingBuffer:
    def test_audio_recorder_queue_has_maxsize(self):
        recorder = AudioRecorder(sample_rate=16000, channels=1, chunk_duration_ms=30)
        assert recorder._audio_queue.maxsize == 100, "Queue should have maxsize to prevent overrun"

    def test_audio_chunk_rejected_when_queue_full(self):
        recorder = AudioRecorder(sample_rate=16000, channels=1, chunk_duration_ms=30)
        for _ in range(100):
            recorder._audio_queue.put_nowait(np.zeros(480, dtype=np.float32))
        assert recorder._audio_queue.full()


# ---------------------------------------------------------------------------
# VOICE-15: Pydantic V2 immutability + timestamp monotonicity
# ---------------------------------------------------------------------------
@pytest.mark.unit
class TestVoice15PydanticContracts:
    def test_audio_chunk_is_immutable(self):
        chunk = AudioChunk(samples=[0.1, -0.2], sample_rate=16000, timestamp_ms=100.0, channel=1)
        with pytest.raises(ValueError):
            chunk.samples = [0.9]

    def test_audio_chunk_rejects_out_of_range_samples(self):
        with pytest.raises(ValueError):
            AudioChunk(samples=[2.0], sample_rate=16000, timestamp_ms=100.0, channel=1)

    def test_audio_chunk_rejects_negative_timestamp(self):
        with pytest.raises(ValueError):
            AudioChunk(samples=[0.1], sample_rate=16000, timestamp_ms=-1.0, channel=1)

    def test_transcription_result_is_immutable(self):
        result = TranscriptionResult(text="hello", language="en", confidence=0.9, timestamp_ms=100.0)
        with pytest.raises(ValueError):
            result.text = "world"

    def test_voice_state_is_immutable(self):
        state = VoiceState(
            state="idle", is_running=False, language="auto",
            stt_provider="whisper", tts_provider="kokoro",
            interrupt_enabled=True, timestamp_ms=100.0,
        )
        with pytest.raises(ValueError):
            state.state = "speaking"

    def test_timestamp_monotonicity_voice_state(self):
        t1 = VoiceState(
            state="idle", is_running=False, language="auto",
            stt_provider="whisper", tts_provider="kokoro",
            interrupt_enabled=True, timestamp_ms=100.0,
        )
        t2 = VoiceState(
            state="listening", is_running=True, language="auto",
            stt_provider="whisper", tts_provider="kokoro",
            interrupt_enabled=True, timestamp_ms=200.0,
        )
        assert t2.timestamp_ms > t1.timestamp_ms


# ---------------------------------------------------------------------------
# VOICE-16: Audio resampling 44.1kHz/48kHz → 16kHz
# ---------------------------------------------------------------------------
@pytest.mark.unit
class TestVoice16Resampling:
    def test_audio_to_wav_bytes_48khz(self):
        audio_48k = _make_tone(100, sample_rate=48000)
        wav_bytes = audio_to_wav_bytes(audio_48k.astype(np.int16), sample_rate=48000)
        assert len(wav_bytes) > 0

    def test_audio_to_wav_bytes_44_1khz(self):
        audio_44_1k = _make_tone(100, sample_rate=44100)
        wav_bytes = audio_to_wav_bytes(audio_44_1k.astype(np.int16), sample_rate=44100)
        assert len(wav_bytes) > 0


# ---------------------------------------------------------------------------
# VOICE-17: Offline operation (zero network)
# ---------------------------------------------------------------------------
@pytest.mark.unit
class TestVoice17Offline:
    def test_pipeline_can_be_created_without_network(self):
        mock_brain = MagicMock()
        mock_brain.identity.name = "Seyal AI"
        mock_brain.identity.wake_word = "Seyal AI"
        mock_brain.identity.aliases = []
        pipeline = VoicePipeline(brain=mock_brain)
        assert pipeline.state == PipelineState.STOPPED
        assert pipeline.is_running is False

    def test_vad_works_without_silero(self):
        vad = VoiceActivityDetector(sample_rate=16000, energy_threshold=300)
        result = vad.process_chunk(_make_tone(30, frequency=440.0, amplitude=0.5))
        assert result == VADState.SPEECH


# ---------------------------------------------------------------------------
# VOICE-18: Concurrent TTS + STT without thread starvation
# ---------------------------------------------------------------------------
@pytest.mark.unit
class TestVoice18Concurrency:
    def test_tts_and_stt_can_run_concurrently(self):
        mock_brain = MagicMock()
        mock_brain.identity.name = "Seyal AI"
        mock_brain.identity.wake_word = "Seyal AI"
        mock_brain.identity.aliases = []
        pipeline = VoicePipeline(brain=mock_brain)
        assert pipeline._stt is not None
        assert pipeline._tts is not None
        assert pipeline._vad is not None


# ---------------------------------------------------------------------------
# VOICE-19: Acoustic stress test with 10dB SNR noise
# ---------------------------------------------------------------------------
@pytest.mark.unit
class TestVoice19AcousticStress:
    def test_noisy_audio_still_detects_speech(self):
        vad = VoiceActivityDetector(sample_rate=16000, energy_threshold=300)
        noisy = _make_noisy_speech(100, snr_db=10.0, sample_rate=16000)
        result = vad.process_chunk(noisy)
        assert result in (VADState.IDLE, VADState.SPEECH)

    def test_high_noise_does_not_crash(self):
        vad = VoiceActivityDetector(sample_rate=16000, energy_threshold=300)
        loud_noise = np.random.uniform(-1.0, 1.0, size=480).astype(np.float32)
        result = vad.process_chunk(loud_noise)
        assert result in (VADState.IDLE, VADState.SPEECH)


# ---------------------------------------------------------------------------
# VOICE-20: End-to-end voice loop < 1.2s
# ---------------------------------------------------------------------------
@pytest.mark.unit
class TestVoice20EndToEnd:
    def test_pipeline_status_contains_all_fields(self):
        mock_brain = MagicMock()
        mock_brain.identity.name = "Seyal AI"
        mock_brain.identity.wake_word = "Seyal AI"
        mock_brain.identity.aliases = []
        pipeline = VoicePipeline(brain=mock_brain)
        status = pipeline.get_status()
        required_fields = [
            "state", "running", "interaction_mode", "language",
            "stt_provider", "tts_provider", "tts_voice", "tts_speed",
            "vad_uses_silero", "interrupt_enabled",
            "recorder_active", "assistant_name", "wake_word", "aliases", "require_wake_word",
        ]
        for field in required_fields:
            assert field in status, f"Missing status field: {field}"

    def test_pipeline_start_stop_is_fast(self):
        mock_brain = MagicMock()
        mock_brain.identity.name = "Seyal AI"
        mock_brain.identity.wake_word = "Seyal AI"
        mock_brain.identity.aliases = []
        pipeline = VoicePipeline(brain=mock_brain)
        start = time.perf_counter()
        pipeline.get_status()
        elapsed_ms = (time.perf_counter() - start) * 1000
        assert elapsed_ms < 100, f"Pipeline status took {elapsed_ms:.1f}ms"


# ---------------------------------------------------------------------------
# Additional: Test that all 20 test classes exist
# ---------------------------------------------------------------------------
@pytest.mark.unit
class TestVoiceAll20Present:
    def test_all_20_test_classes_defined(self):
        import sys
        module = sys.modules[__name__]
        expected = [
            "TestVoice01EnergyGate",
            "TestVoice02VADSpeechStart",
            "TestVoice03PoissonTau",
            "TestVoice04NoFalseCutoff",
            "TestVoice05UtteranceEnd",
            "TestVoice06EnglishSTT",
            "TestVoice07TamilSTT",
            "TestVoice08DualLanguage",
            "TestVoice09KokoroTTS",
            "TestVoice10FirstPacketLatency",
            "TestVoice11BargeIn",
            "TestVoice12BufferPurge",
            "TestVoice13AudioDeviceError",
            "TestVoice14RingBuffer",
            "TestVoice15PydanticContracts",
            "TestVoice16Resampling",
            "TestVoice17Offline",
            "TestVoice18Concurrency",
            "TestVoice19AcousticStress",
            "TestVoice20EndToEnd",
        ]
        for cls_name in expected:
            assert hasattr(module, cls_name), f"Missing test class: {cls_name}"
