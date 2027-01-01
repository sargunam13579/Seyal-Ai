from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from seyal_ai.features.life_os.calendar import LocalCalendar, detect_conflicts
from seyal_ai.features.life_os.device_dispatcher import DeviceDispatcher
from seyal_ai.features.life_os.manager import LifeOSManager
from seyal_ai.features.life_os.models import VaultRecord
from seyal_ai.features.life_os.proactive_scheduler import ProactiveScheduler
from seyal_ai.utils.logging import get_logger

log = get_logger("life_os.api")

router = APIRouter(prefix="/life_os", tags=["Life OS"])

_proactive_scheduler = ProactiveScheduler()
_vault_manager: LifeOSManager | None = None
_calendar: LocalCalendar | None = None


def _get_calendar() -> LocalCalendar:
    global _calendar
    if _calendar is None:
        _calendar = LocalCalendar.open_default()
    return _calendar


class CalendarEventCreateRequest(BaseModel):
    title: str
    start_time: datetime
    end_time: datetime
    description: str = ""
    location: str = ""


def _get_vault_manager() -> LifeOSManager:
    global _vault_manager
    if _vault_manager is None:
        _vault_manager = LifeOSManager(
            vault_storage_path=Path.home() / ".seyal_ai" / "life_os_vault.json"
        )
    return _vault_manager


class MorningBriefingRequest(BaseModel):
    calendar_events: list[dict[str, Any]] | None = None
    email_items: list[dict[str, Any]] | None = None
    location: str = ""
    weather_forecast: str | None = None
    completed_tasks: list[str] | None = None
    rollover_tasks: list[str] | None = None


class EveningBriefingRequest(BaseModel):
    calendar_events: list[dict[str, Any]] | None = None
    email_items: list[dict[str, Any]] | None = None
    completed_tasks: list[str] | None = None
    rollover_tasks: list[str] | None = None


class EmailTriageRequest(BaseModel):
    email_items: list[dict[str, Any]] = Field(default_factory=list)


class ScheduleCheckRequest(BaseModel):
    calendar_events: list[dict[str, Any]] = Field(default_factory=list)


class VaultStoreRequest(BaseModel):
    record_id: str
    category: str = "other"
    sensitive_data: dict[str, Any] = Field(default_factory=dict)
    pin: str


class VaultUnlockRequest(BaseModel):
    record_id: str
    pin: str


@router.get("/calendar", response_model=dict[str, Any])
async def list_calendar_events() -> dict[str, Any]:
    """List persisted local calendar events and any scheduling conflicts."""
    cal = _get_calendar()
    events = cal.list_all_events()
    serialized = [
        {
            k: (v.isoformat() if isinstance(v, datetime) else v)
            for k, v in ev.items()
        }
        for ev in events
    ]
    return {
        "count": len(serialized),
        "events": serialized,
        "conflicts": detect_conflicts(events),
    }


@router.post("/calendar", response_model=dict[str, Any])
async def create_calendar_event(request: CalendarEventCreateRequest) -> dict[str, Any]:
    """Create and persist a local calendar event."""
    if request.end_time <= request.start_time:
        raise HTTPException(status_code=400, detail="end_time must be after start_time")
    cal = _get_calendar()
    ev = cal.create_event(
        title=request.title,
        start=request.start_time,
        end=request.end_time,
        description=request.description,
        location=request.location,
    )
    return ev.model_dump(mode="json")


@router.delete("/calendar/{event_id}", response_model=dict[str, Any])
async def delete_calendar_event(event_id: str) -> dict[str, Any]:
    """Delete a persisted local calendar event by ID."""
    cal = _get_calendar()
    if cal.get_event(event_id) is None:
        raise HTTPException(status_code=404, detail="Calendar event not found")
    cal.delete_event(event_id)
    return {"deleted": True, "event_id": event_id}


@router.post("/morning-briefing", response_model=dict[str, Any])
async def generate_morning_briefing(request: MorningBriefingRequest) -> dict[str, Any]:
    """Generate the morning briefing from provided or persisted calendar and email inputs."""
    events = (
        request.calendar_events
        if request.calendar_events is not None
        else _get_calendar().list_all_events()
    )
    manager = LifeOSManager(
        calendar_events=events,
        email_items=request.email_items or [],
        location=request.location,
        weather_forecast=request.weather_forecast,
    )
    briefing = manager.generate_morning_briefing(
        completed_tasks=request.completed_tasks,
        rollover_tasks=request.rollover_tasks,
    )
    return briefing.model_dump(mode="json")


@router.post("/evening-briefing", response_model=dict[str, Any])
async def generate_evening_briefing(request: EveningBriefingRequest) -> dict[str, Any]:
    """Generate the evening briefing from provided or persisted calendar and email inputs."""
    events = (
        request.calendar_events
        if request.calendar_events is not None
        else _get_calendar().list_all_events()
    )
    manager = LifeOSManager(
        calendar_events=events,
        email_items=request.email_items or [],
    )
    briefing = manager.generate_evening_briefing(
        completed_tasks=request.completed_tasks,
        rollover_tasks=request.rollover_tasks,
    )
    return briefing.model_dump(mode="json")


@router.post("/triage-emails", response_model=dict[str, Any])
async def triage_emails(request: EmailTriageRequest | None = None) -> dict[str, Any]:
    """Perform autonomous email triage over the supplied email items."""
    items = request.email_items if request else []
    manager = LifeOSManager(email_items=items)
    triaged = manager.triage_recent_emails()
    categories: dict[str, int] = {}
    for item in triaged:
        cat = str(item.get("category", "unknown"))
        categories[cat] = categories.get(cat, 0) + 1
    return {
        "triaged_count": len(triaged),
        "categories": categories,
        "emails": triaged,
    }


@router.post("/vault-store", response_model=dict[str, Any])
async def vault_store(request: VaultStoreRequest) -> dict[str, Any]:
    """Encrypt and store a VaultRecord protected by the configured PIN."""
    mgr = _get_vault_manager()
    mgr.vault_pin = request.pin
    record = VaultRecord(
        record_id=request.record_id,
        encrypted_data="",
        encryption_key_id="",
        record_type=request.category,
        category=request.category,
        sensitive_data=request.sensitive_data,
        description="",
        requires_master_unlock=True,
    )
    mgr.store_vault_record(record)
    return {"success": True, "record_id": record.record_id}


@router.post("/vault-unlock", response_model=dict[str, Any])
async def vault_unlock(request: VaultUnlockRequest) -> dict[str, Any]:
    """Unlock and decrypt a stored vault record after verifying PIN."""
    mgr = _get_vault_manager()
    record = mgr.check_vault_access(request.record_id, pin=request.pin)
    if record is None:
        raise HTTPException(status_code=403, detail="Vault access denied, record not found, or PIN invalid")
    return {
        "record_id": record.record_id,
        "category": record.category,
        "sensitive_data": record.sensitive_data,
    }


@router.post("/schedule-check", response_model=dict[str, Any])
async def check_schedule_conflicts(request: ScheduleCheckRequest | None = None) -> dict[str, Any]:
    """Check for calendar schedule conflicts."""
    events = request.calendar_events if request else []
    manager = LifeOSManager(calendar_events=events)
    return {
        "conflict_count": len(manager.conflicts),
        "conflicts_summary": manager.get_conflicts_summary(),
    }


@router.post("/proactive-status", response_model=dict[str, Any])
async def proactive_status() -> dict[str, Any]:
    """Get the current proactive notification status."""
    return {
        "dnd_active": _proactive_scheduler.is_dnd_active(),
        "should_notify_urgent": _proactive_scheduler.should_notify(urgent=True),
        "should_notify_normal": _proactive_scheduler.should_notify(urgent=False),
    }


@router.post("/device-route", response_model=dict[str, Any])
async def route_device_action(
    action: str,
    context: dict[str, Any] | None = None,
    paired_phone_connected: bool = False,
) -> dict[str, Any]:
    """Route an action to the appropriate device."""
    dispatcher = DeviceDispatcher(paired_phone_connected=paired_phone_connected)
    device = dispatcher.route_action(action, context or {})
    return {
        "action": action,
        "recommended_device": device,
    }
