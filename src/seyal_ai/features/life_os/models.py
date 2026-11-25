from __future__ import annotations

from datetime import datetime, timezone, timedelta
from typing import Any, List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class CalendarEvent(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    event_id: str = Field(..., description="Unique event identifier")
    title: str = Field(..., description="Event title/summary")
    description: str = Field("", description="Optional event description")
    start_time: datetime = Field(..., description="Event start in RFC 5545/ISO 8601")
    end_time: datetime = Field(..., description="Event end in RFC 5545/ISO 8601")
    location: str = Field("", description="Optional event location")
    calendar_id: str = Field("default", description="Source calendar identifier")
    is_all_day: bool = Field(False, description="Whether the event spans the full day")
    conflict_flag: bool = Field(False, description="Whether this event overlaps with another")
    recurrence_rule: str | None = Field(None, description="iCalendar RRULE string for recurring events")


class EmailItem(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    message_id: str = Field(..., description="Unique Message-ID")
    thread_id: str = Field("", description="IMAP thread identifier")
    subject: str = Field(..., description="Email subject")
    sender: str = Field(..., description="Email sender address")
    recipients: str = Field("", description="Email recipient(s)")
    body_preview: str = Field("", description="First 200 chars of body")
    body_html: str = Field("", description="HTML version of body")
    category: str = Field("NEWSLETTER", description="Category: URGENT|ACTION_REQUIRED|NEWSLETTER|SPAM")
    is_read: bool = Field(False, description="Whether the email has been read")
    has_attachments: bool = Field(False, description="Whether the email has attachments")
    received_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), description="When the email was received")


class DailyBriefing(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    briefing_id: str = Field(..., description="Unique briefing identifier")
    date: datetime = Field(..., description="Date of the briefing")
    briefing_type: str = Field("morning", description="Type: morning|evening")
    weather_forecast: str = Field("", description="Weather summary")
    schedule_breakdown: str = Field("", description="Chronological schedule with travel buffers")
    high_priority_tasks: List[str] = Field(default_factory=list, description="Top priority tasks for the day")
    urgent_emails: List[str] = Field(default_factory=list, description="Urgent email subjects needing reply")
    completed_tasks: List[str] = Field(default_factory=list, description="Tasks completed today")
    rollover_tasks: List[str] = Field(default_factory=list, description="Tasks rolled over to tomorrow")
    tomorrow_schedule: List[str] = Field(default_factory=list, description="Tomorrow's morning schedule preview")
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), description="When the briefing was generated")


class VaultRecord(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    record_id: str = Field(..., description="Unique vault record identifier")
    encrypted_data: str = Field("", description="Base64-encoded AES-256-GCM encrypted data")
    encryption_key_id: str = Field("", description="Key identifier for vault decryption")
    record_type: str = Field("other", description="Type: financial|medical|passwords|other")
    category: str = Field("other", description="Sensitive record category")
    sensitive_data: dict[str, Any] = Field(default_factory=dict, description="Sensitive record contents")
    description: str = Field("", description="Optional human-readable description")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), description="When the record was created")
    last_accessed: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), description="When the record was last accessed")
    requires_master_unlock: bool = Field(True, description="Whether master PIN/biometric is required for decryption")