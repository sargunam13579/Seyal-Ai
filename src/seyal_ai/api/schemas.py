"""
Seyal AI API — Pydantic Schemas.

Request and response models for the REST API endpoints.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# Chat
# ---------------------------------------------------------------------------


class ChatRequest(BaseModel):
    """Request body for the chat endpoint."""

    message: str = Field(..., min_length=1, description="The user's message.")
    conversation_id: str | None = Field(
        None, description="Optional conversation ID to continue an existing conversation."
    )


class ToolCallInfo(BaseModel):
    """Information about a tool call made during response generation."""

    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    result: str | None = None
    success: bool = True


class ChatResponse(BaseModel):
    """Response from the chat endpoint."""

    response: str
    conversation_id: str
    model_used: str | None = None
    tool_calls: list[ToolCallInfo] = Field(default_factory=list)


class ChatResetResponse(BaseModel):
    """Response from the chat reset endpoint."""

    message: str = "Conversation reset successfully."


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------


class HealthResponse(BaseModel):
    """Response from the health check endpoint."""

    status: str = "ok"
    version: str
    uptime_seconds: float
    llm_providers: list[str] = Field(default_factory=list)
    tool_count: int = 0
    database_status: str = "unknown"
    environment: str = "development"


# ---------------------------------------------------------------------------
# Voice (Phase 2)
# ---------------------------------------------------------------------------


class VoiceTranscribeResponse(BaseModel):
    """Response from the voice transcription endpoint."""

    text: str
    language: str = "en-US"
    provider: str = ""
    success: bool = True
    error: str | None = None


class VoiceSynthesizeRequest(BaseModel):
    """Request body for the voice synthesis endpoint."""

    text: str = Field(..., min_length=1, description="Text to synthesize to speech.")
    voice: str | None = Field(None, description="Override TTS voice.")
    speed: float | None = Field(None, ge=0.25, le=4.0, description="Speaking speed multiplier.")


class VoiceSynthesizeResponse(BaseModel):
    """Response from the voice synthesis endpoint."""

    success: bool = True
    audio_format: str = "mp3"
    duration_estimate_ms: int = 0
    error: str | None = None


class VoiceConfigResponse(BaseModel):
    """Current voice configuration and status."""

    enabled: bool = False
    running: bool = False
    state: str = "stopped"
    interaction_mode: str = "voice_and_text"
    language: str = "en-US"
    stt_provider: str = ""
    tts_provider: str = ""
    tts_voice: str = ""
    tts_speed: float = 1.0
    interrupt_enabled: bool = True
    auto_listen: bool = True
    auto_voice_response: bool = True
    emotion_enabled: bool = True
    vad_uses_silero: bool = False


class VoiceConfigUpdate(BaseModel):
    """Request to update voice configuration."""

    interaction_mode: str | None = Field(
        None,
        description="voice_and_text | voice_only | text_only | hands_free | push_to_talk",
    )
    tts_voice: str | None = Field(None, description="TTS voice identifier.")
    tts_speed: float | None = Field(None, ge=0.25, le=4.0, description="Speaking speed.")
    language: str | None = Field(None, description="Language code (e.g., en-US).")
    interrupt_enabled: bool | None = Field(
        None,
        description="Enable instant acoustic barge-in interruption while AI is speaking.",
    )
    auto_listen: bool | None = Field(
        None,
        description="Enable continuous hands-free VAD listening (False = Push-to-Talk).",
    )
    auto_voice_response: bool | None = Field(
        None,
        description="Automatically synthesize audio readout for assistant replies.",
    )
    stt_provider: str | None = Field(
        None,
        description="STT provider: multilingual_gemini | google_web | faster_whisper | vosk | whisper.",
    )
    tts_provider: str | None = Field(
        None,
        description="TTS provider: edge | winrt | piper | pyttsx3 | kokoro.",
    )
    emotion_enabled: bool | None = Field(
        None,
        description="Enable emotion-aware TTS prosody (rate & pitch adjustments).",
    )


class VoiceStatusResponse(BaseModel):
    """Response with detailed voice pipeline status."""

    pipeline: VoiceConfigResponse
    available_voices: list[dict[str, str]] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Identity & Wake Word (Phase 3)
# ---------------------------------------------------------------------------


class IdentityResponse(BaseModel):
    """Assistant identity information."""

    assistant_name: str
    user_name: str
    wake_word: str
    aliases: list[str] = Field(default_factory=list)
    all_wake_words: list[str] = Field(default_factory=list)
    require_wake_word: bool = False
    has_pending_confirmation: bool = False
    pending_action: str | None = None


class IdentityUpdateRequest(BaseModel):
    """Request body for updating identity settings."""

    assistant_name: str | None = Field(None, min_length=1, description="New assistant name.")
    user_name: str | None = Field(None, min_length=1, description="New user name.")
    wake_word: str | None = Field(None, min_length=1, description="New primary wake word.")
    aliases: list[str] | None = Field(None, description="Updated list of aliases.")
    require_wake_word: bool | None = Field(None, description="Require wake word in voice mode.")


class NameChangeRequest(BaseModel):
    """Request to initiate an assistant name change."""

    name: str = Field(..., min_length=1, description="The requested new name for the assistant.")


class NameChangeResponse(BaseModel):
    """Response from initiating a name change."""

    status: str = "pending_confirmation"
    current_name: str
    target_name: str
    confirmation_prompt: str


class ConfirmationRequest(BaseModel):
    """Request to confirm or reject a pending action."""

    confirmed: bool = Field(..., description="True to confirm, False to reject.")
    response_text: str | None = Field(
        None,
        description="Optional natural language response ('yes', 'no').",
    )


class ConfirmationResponse(BaseModel):
    """Response after handling a confirmation request."""

    status: str
    message: str
    confirmed: bool


class WakeWordDetectRequest(BaseModel):
    """Request to test wake word detection on input text."""

    text: str = Field(..., min_length=1, description="Text to analyze for wake word.")


class WakeWordDetectResponse(BaseModel):
    """Result of wake word detection."""

    matched: bool
    wake_word: str = ""
    prefix: str | None = None
    command: str = ""
    raw_text: str
