"""
Seyal AI Proactive Worker Daemon REST API Routes (Proactive 2.0).
"""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, Field

from seyal_ai.services.proactive_daemon import get_proactive_daemon

router = APIRouter(prefix="/proactive", tags=["proactive"])


class AckAlertsRequest(BaseModel):
    alert_ids: list[str] | None = Field(
        default=None,
        description="Specific alert IDs to acknowledge; omit to acknowledge all unread alerts.",
    )


class ProactiveConfigRequest(BaseModel):
    smart_checkins_enabled: bool | None = None
    silence_threshold_min: int | None = Field(default=None, ge=5, le=240)
    cooldown_min: int | None = Field(default=None, ge=10, le=360)
    quiet_hours_start: int | None = Field(default=None, ge=0, le=23)
    quiet_hours_end: int | None = Field(default=None, ge=0, le=23)
    clear_snooze: bool = False


class SnoozeCheckinsRequest(BaseModel):
    minutes: int = Field(default=60, ge=1, le=720)


class RecordActivityRequest(BaseModel):
    source: str = Field(default="frontend")


@router.get("/status")
async def get_proactive_status() -> dict:
    """Return proactive worker daemon status, pending reminders, and unread alert count."""
    return get_proactive_daemon().get_status()


@router.get("/alerts")
async def get_proactive_alerts(include_acked: bool = False) -> dict:
    """List proactive alerts waiting to be spoken or reviewed."""
    alerts = get_proactive_daemon().get_alerts(include_acked=include_acked)
    return {"alerts": alerts, "count": len(alerts)}


@router.post("/alerts/ack")
async def ack_proactive_alerts(body: AckAlertsRequest | None = None) -> dict:
    """Mark proactive alerts as acknowledged after speaking them."""
    ids = body.alert_ids if body is not None else None
    acked_count = get_proactive_daemon().ack_alerts(alert_ids=ids)
    return {"acked_count": acked_count, "remaining": len(get_proactive_daemon().get_alerts())}


@router.post("/check-now")
async def trigger_proactive_check_now() -> dict:
    """Trigger an immediate check for due reminders, battery, RAM, and smart check-ins."""
    return await get_proactive_daemon().check_now()


@router.get("/config")
async def get_proactive_config() -> dict:
    """Return persisted Smart Check-in settings and live snooze/quiet-hour status."""
    return get_proactive_daemon().get_checkin_config()


@router.post("/config")
async def update_proactive_config(body: ProactiveConfigRequest) -> dict:
    """Update Smart Check-in settings."""
    updates = body.model_dump(exclude_none=True, exclude={"clear_snooze"})
    if body.clear_snooze:
        updates["snooze_until_ts"] = None
    return get_proactive_daemon().update_checkin_config(**updates)


@router.post("/snooze")
async def snooze_proactive_checkins(body: SnoozeCheckinsRequest | None = None) -> dict:
    """Temporarily pause smart unprompted check-ins."""
    mins = body.minutes if body is not None else 60
    return get_proactive_daemon().snooze_checkins(minutes=mins)


@router.post("/checkin-now")
async def trigger_smart_checkin_now() -> dict:
    """Immediately generate and queue a context-aware smart check-in alert."""
    return await get_proactive_daemon().trigger_smart_checkin_now()


@router.post("/activity")
async def record_proactive_activity(body: RecordActivityRequest | None = None) -> dict:
    """Record user activity to reset the silence check-in timer."""
    src = body.source if body is not None else "frontend"
    ts = get_proactive_daemon().record_user_activity(source=src)
    return {"last_user_activity_ts": ts}
