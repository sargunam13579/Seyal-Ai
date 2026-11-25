"""
Seyal AI Voice — Pydantic V2 Audio Contracts.

Immutable, typed data structures for the voice pipeline:
- AudioChunk: PCM audio frame with monotonic timestamp
- TranscriptionResult: STT output with detected language
- VoiceState: Current voice pipeline state snapshot
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AudioChunk(BaseModel):
    """
    Immutable PCM audio chunk with a monotonic timestamp.

    Used to pass audio frames between VAD, STT, and pipeline stages
    without accidental mutation.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    samples: list[float] = Field(..., description="PCM audio samples as float32 list (-1.0 to 1.0)")
    sample_rate: int = Field(16000, ge=8000, le=48000, description="Audio sample rate in Hz")
    timestamp_ms: float = Field(..., ge=0, description="Capture timestamp in milliseconds")
    channel: int = Field(1, ge=1, le=2, description="Audio channel index")

    @field_validator("samples")
    @classmethod
    def _validate_samples(cls, v: list[float]) -> list[float]:
        if not v:
            raise ValueError("AudioChunk must contain at least one sample")
        for s in v:
            if abs(s) > 1.0:
                raise ValueError(f"Sample value {s} out of range [-1.0, 1.0]")
        return v

    @field_validator("timestamp_ms")
    @classmethod
    def _timestamp_monotonic(cls, v: float) -> float:
        if v < 0:
            raise ValueError("timestamp_ms must be non-negative")
        return v


class TranscriptionResult(BaseModel):
    """
    STT transcription result with detected language and confidence.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    text: str = Field(..., description="Transcribed text")
    language: str = Field("auto", description="Detected language code (en, ta, tanglish, hi, auto)")
    confidence: float = Field(1.0, ge=0.0, le=1.0, description="Transcription confidence score")
    timestamp_ms: float = Field(..., ge=0, description="Transcription timestamp in milliseconds")
    is_final: bool = Field(True, description="Whether this is a final or interim result")

    @field_validator("text")
    @classmethod
    def _text_not_empty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("Transcription text must not be empty")
        return v.strip()


class VoiceState(BaseModel):
    """
    Immutable snapshot of the current voice pipeline state.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    state: str = Field(..., description="Pipeline state (idle, listening, processing, speaking, stopped, error)")
    is_running: bool = Field(False, description="Whether the pipeline is currently running")
    language: str = Field("auto", description="Current voice language")
    stt_provider: str = Field("unknown", description="Active STT provider name")
    tts_provider: str = Field("unknown", description="Active TTS provider name")
    interrupt_enabled: bool = Field(True, description="Whether barge-in interruption is enabled")
    timestamp_ms: float = Field(..., ge=0, description="State snapshot timestamp in milliseconds")
