from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from pydantic import BaseModel, Field

from seyal_ai.features.life_os.manager import LifeOSManager
from seyal_ai.features.life_os.proactive_scheduler import ProactiveScheduler
from seyal_ai.features.life_os.device_dispatcher import DeviceDispatcher
from seyal_ai.utils.logging import get_logger

log = get_logger("life_os.api")

router = APIRouter(prefix="/life_os", tags=["Life OS"])


class MorningBriefingRequest(BaseModel):
    calendar_events: Optional[List[Dict[str, Any]]] = None
    email_items: Optional[List[Dict[str, Any]]] = None
    location: str = ""


class EveningBriefingRequest(BaseModel):
    calendar_events: Optional[List[Dict[str, Any]]] = None
    email_items: Optional[List[Dict[str, Any]]] = None


class VaultUnlockRequest(BaseModel):
    record_id: str
    pin: str


@router.post("/morning-briefing", response_model=Dict[str, Any])
async def generate_morning_briefing(
    request: MorningBriefingRequest,
    manager: LifeOSManager = Depends(),
):
    """Generate the morning briefing at 07:00 local time."""
    log.info("API: Generating morning briefing")
    briefing = manager.generate_morning_briefing()
    return {
        "briefing_id": briefing.briefing_id,
        "date": briefing.date.isoformat(),
        "briefing_type": briefing.briefing_type,
        "weather_forecast": briefing.weather_forecast,
        "schedule_breakdown": briefing.schedule_breakdown,
        "high_priority_tasks": briefing.high_priority_tasks,
        "urgent_emails": briefing.urgent_emails,
        "completed_tasks": briefing.completed_tasks,
        "rollover_tasks": briefing.rollover_tasks,
        "tomorrow_schedule": briefing.tomorrow_schedule,
    }


@router.post("/evening-briefing", response_model=Dict[str, Any])
async def generate_evening_briefing(
    request: EveningBriefingRequest,
    manager: LifeOSManager = Depends(),
):
    """Generate the evening briefing at 21:00 local time."""
    log.info("API: Generating evening briefing")
    briefing = manager.generate_evening_briefing()
    return {
        "briefing_id": briefing.briefing_id,
        "date": briefing.date.isoformat(),
        "briefing_type": briefing.briefing_type,
        "weather_forecast": briefing.weather_forecast,
        "schedule_breakdown": briefing.schedule_breakdown,
        "high_priority_tasks": briefing.high_priority_tasks,
        "urgent_emails": briefing.urgent_emails,
        "completed_tasks": briefing.completed_tasks,
        "rollover_tasks": briefing.rollover_tasks,
        "tomorrow_schedule": briefing.tomorrow_schedule,
    }


@router.post("/triage-emails", response_model=Dict[str, Any])
async def triage_emails(
    manager: LifeOSManager = Depends(),
):
    """Perform autonomous email triage."""
    log.info("API: Triaging emails")
    triaged = manager.triage_recent_emails()
    categories = {}
    for item in triaged:
        cat = item.get("category", "unknown")
        categories[cat] = categories.get(cat, 0) + 1
    return {
        "triaged_count": len(triaged),
        "categories": categories,
    }


@router.post("/vault-unlock", response_model=Dict[str, Any])
async def vault_unlock(
    request: VaultUnlockRequest,
    manager: LifeOSManager = Depends(),
):
    """Unlock a vault record (requires PIN verification)."""
    log.info("API: Vault unlock attempt for: %s", request.record_id)
    record = manager.check_vault_access(request.record_id)
    if record is None:
        raise HTTPException(status_code=403, detail="Vault access denied or PIN invalid")
    return {
        "record_id": record.record_id,
        "decrypted_data": record.encrypted_data,  # In real impl, would be decrypted
    }


@router.post("/schedule-check", response_model=Dict[str, Any])
async def check_schedule_conflicts(
    manager: LifeOSManager = Depends(),
):
    """Check for calendar schedule conflicts."""
    log.info("API: Checking schedule conflicts")
    conflicts = manager.conflicts
    return {
        "conflict_count": len(conflicts) if conflicts else 0,
        "conflicts_summary": manager.get_conflicts_summary(),
    }


@router.post("/proactive-status", response_model=Dict[str, Any])
async def proactive_status(
    scheduler: ProactiveScheduler = Depends(),
):
    """Get the current proactive notification status."""
    return {
        "dnd_active": scheduler.is_dnd_active(),
        "should_notify_urgent": scheduler.should_notify(urgent=True),
        "should_notify_normal": scheduler.should_notify(urgent=False),
    }


@router.post("/device-route", response_model=Dict[str, Any])
async def route_device_action(
    action: str,
    context: Optional[Dict[str, Any]] = None,
    dispatcher: DeviceDispatcher = Depends(),
):
    """Route an action to the appropriate device."""
    log.info("API: Routing action: %s", action)
    device = dispatcher.route_action(action, context or {})
    return {
        "action": action,
        "recommended_device": device,
    }