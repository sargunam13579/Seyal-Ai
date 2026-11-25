from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class PersonalRequest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    request_id: str = Field(..., description="Unique request identifier")
    user_input: str = Field(..., description="The user's conversational input")
    conversation_id: str = Field(..., description="Persistent conversation session ID")
    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="When the request was initiated",
    )
    session_type: str = Field("voice", description="Input modality: voice|text|command")
    requested_action: str | None = Field(
        None, description="Explicit action requested (remember|remind|dispatch|query)"
    )
    source_device: str = Field("laptop", description=" originating device")

    @field_validator("request_id")
    @classmethod
    def _request_id_not_empty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("request_id must not be empty")
        return v.strip()


class PersonalResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    request_id: str = Field(..., description="Correlates with the originating PersonalRequest")
    response_text: str = Field(..., description="The agent's spoken/written response")
    memory_updated: bool = Field(
        False, description="Whether any personal facts were stored/updated"
    )
    device_action: dict[str, Any] | None = Field(
        None, description="Cross-device dispatch spec if action was routed"
    )
    conversation_continued: bool = Field(
        True, description="Whether the conversation should continue"
    )
    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="When the response was generated",
    )

    @field_validator("response_text")
    @classmethod
    def _response_not_empty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("response_text must not be empty")
        return v.strip()


class ProactiveEvent(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    event_id: str = Field(..., description="Unique event identifier")
    event_type: str = Field(..., description="Type of event (reminder|calendar|system|security)")
    trigger_time: datetime = Field(
        ..., description="When the event triggers"
    )
    user_input: str | None = Field(None, description="Associated user message, if any")
    priority: str = Field(
        "normal", description="Priority level: normal|urgent|critical"
    )
    dispatched: bool = Field(
        False, description="Whether a notification was already sent"
    )
    acknowledged: bool = Field(
        False, description="Whether the user has acknowledged this event"
    )

    @field_validator("event_id")
    @classmethod
    def _event_id_not_empty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("event_id must not be empty")
        return v.strip()


class MemoryRecord(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    memory_id: str = Field(..., description="Unique memory identifier")
    user_input: str = Field(..., description="The original statement or fact")
    memory_type: str = Field(
        "episodic", description="Type: episodic|semantic|preference|procedural"
    )
    confidence: float = Field(
        1.0, ge=0.0, le=1.0, description="Confidence score (how certain we are about this fact)"
    )
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="When the memory was first stored",
    )
    last_accessed: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="When the memory was last accessed",
    )
    source_device: str = Field("laptop", description="Device where the fact was originally stated")
    sensitive: bool = Field(
        False, description="Whether this fact contains sensitive information (passwords, tokens, etc.)"
    )

    @field_validator("confidence")
    @classmethod
    def _confidence_range(cls, v: float) -> float:
        return max(0.0, min(1.0, v))

    @field_validator("memory_type")
    @classmethod
    def _memory_type_valid(cls, v: str) -> str:
        valid_types = {"episodic", "semantic", "preference", "procedural"}
        if v not in valid_types:
            raise ValueError(f"memory_type must be one of {valid_types}")
        return v


class DeviceRequest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    request_id: str = Field(..., description="Unique dispatch request ID")
    target_device: str = Field(..., description="phone|laptop|tablet|watch")
    action_type: str = Field(..., description="Type of action (call|sms|open_app|execute_task|send_file)")
    action_payload: dict[str, Any] = Field(
        {}, description="Action-specific parameters (phone number, task ID, file path, etc.)")
    authorization_verified: bool = Field(
        False, description="Whether user authorization was confirmed"
    )
    dispatched_at: datetime | None = Field(
        None, description="When the dispatch occurred"
    )
    completed: bool = Field(
        False, description="Whether the action completed successfully"
    )