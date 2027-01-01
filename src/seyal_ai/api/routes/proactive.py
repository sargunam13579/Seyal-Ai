"""
Seyal AI Proactive Worker Daemon REST API Routes.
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
    """Trigger an immediate check for due reminders and low battery alerts."""
    return await get_proactive_daemon().check_now()
