"""
Seyal AI Notification & Webhook Dispatcher.

Handles outbound webhook notifications (Discord, Telegram, Slack, custom HTTP endpoints),
quiet-hours & Do-Not-Disturb enforcement, permission checks, EventBus task hooks,
and persistent local notification event history.
"""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from seyal_ai.core.config import get_settings
from seyal_ai.utils.events import Event, get_event_bus
from seyal_ai.utils.logging import get_logger

log = get_logger("notifications.dispatcher")

_DEFAULT_PREFS: dict[str, Any] = {
    "desktopNotifications": True,
    "soundAlerts": True,
    "soundVolume": 80,
    "soundPreset": "cyber-crystal",
    "bannerPosition": "top-right",
    "toastDurationSeconds": 5,
    "taskCompleted": True,
    "needsApproval": True,
    "taskFailed": True,
    "milestoneSteps": False,
    "doNotDisturb": False,
    "quietHoursEnabled": True,
    "quietHoursStart": "22:00",
    "quietHoursEnd": "08:00",
    "autoMuteScreenControl": True,
    "fullScreenSuppress": True,
    "webhookEnabled": False,
    "webhookUrl": "",
    "dailySummary": True,
    "mobilePushEnabled": True,
}


def _resolve_data_dir(data_dir: Path | None = None) -> Path:
    if data_dir is not None:
        return Path(data_dir)
    return get_settings().resolved_data_dir


def _get_history_file(data_dir: Path | None = None) -> Path:
    return _resolve_data_dir(data_dir) / "notification_history.json"


def load_notification_preferences(data_dir: Path | None = None) -> dict[str, Any]:
    """Load persisted notification preferences from settings_overrides.json."""
    prefs = dict(_DEFAULT_PREFS)
    overrides_path = _resolve_data_dir(data_dir) / "settings_overrides.json"
    if overrides_path.exists():
        try:
            data = json.loads(overrides_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("notifications"), dict):
                prefs.update(data["notifications"])
        except Exception as exc:
            log.debug("Notice reading notification preferences: %s", exc)
    return prefs


def is_in_quiet_hours(
    prefs: dict[str, Any],
    now: datetime | None = None,
) -> bool:
    """Return True if quiet hours are enabled and *now* falls inside [start, end)."""
    if not prefs.get("quietHoursEnabled", False):
        return False

    start_raw = str(prefs.get("quietHoursStart", "22:00") or "22:00")
    end_raw = str(prefs.get("quietHoursEnd", "08:00") or "08:00")
    try:
        sh, sm = (int(p) for p in start_raw.split(":")[:2])
        eh, em = (int(p) for p in end_raw.split(":")[:2])
    except (ValueError, TypeError):
        return False

    current = now or datetime.now()
    cur_mins = current.hour * 60 + current.minute
    start_mins = sh * 60 + sm
    end_mins = eh * 60 + em

    if start_mins == end_mins:
        return False
    if start_mins < end_mins:
        return start_mins <= cur_mins < end_mins
    # Overnight wrap (e.g. 22:00 -> 08:00)
    return cur_mins >= start_mins or cur_mins < end_mins


def load_notification_history(
    limit: int = 50,
    data_dir: Path | None = None,
) -> list[dict[str, Any]]:
    """Load recent notification events (newest first) from local persistent storage."""
    fp = _get_history_file(data_dir)
    if not fp.exists():
        return []
    try:
        data = json.loads(fp.read_text(encoding="utf-8"))
        items = data.get("items", [])
        if not isinstance(items, list):
            return []
        recent = items[-limit:] if limit > 0 else items
        return list(reversed(recent))
    except Exception as e:
        log.debug("Notice reading notification history: %s", e)
        return []


def save_notification_event(
    event: dict[str, Any],
    data_dir: Path | None = None,
) -> None:
    """Save a notification event to persistent history (keeps latest 100 in chronological order)."""
    fp = _get_history_file(data_dir)
    fp.parent.mkdir(parents=True, exist_ok=True)
    existing: list[dict[str, Any]] = []
    if fp.exists():
        try:
            raw = json.loads(fp.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and isinstance(raw.get("items"), list):
                existing = raw["items"]
        except Exception:
            existing = []
    existing.append(event)
    existing = existing[-100:]
    try:
        fp.write_text(json.dumps({"items": existing}, indent=2), encoding="utf-8")
    except Exception as e:
        log.debug("Notice saving notification event: %s", e)


def clear_notification_history(data_dir: Path | None = None) -> None:
    """Clear local notification history."""
    fp = _get_history_file(data_dir)
    if fp.exists():
        try:
            fp.write_text('{"items": []}', encoding="utf-8")
        except Exception:
            pass


async def send_webhook_payload(
    webhook_url: str, payload: dict[str, Any]
) -> tuple[bool, int, float, str]:
    """
    POST notification payload to external webhook URL.
    Returns (success, status_code, latency_ms, error_message).
    """
    url = webhook_url.strip()
    if not (url.startswith("http://") or url.startswith("https://")):
        return False, 0, 0.0, "Webhook URL must start with http:// or https://"

    t0 = time.perf_counter()
    try:
        body: dict[str, Any]
        if "discord.com" in url:
            body = {
                "content": f"**[Seyal AI]** {payload.get('title', 'Notification')}\n{payload.get('detail', '')}",
            }
        elif "telegram.org" in url:
            body = {
                "text": f"🤖 *Seyal AI Notification*\n\n*{payload.get('title')}*\n{payload.get('detail')}",
                "parse_mode": "Markdown",
            }
        elif "slack.com" in url:
            body = {
                "text": f"*:robot_face: Seyal AI:* *{payload.get('title')}*\n{payload.get('detail')}",
            }
        else:
            body = payload

        async with httpx.AsyncClient(timeout=6.0) as client:
            resp = await client.post(url, json=body)
            latency_ms = round((time.perf_counter() - t0) * 1000, 1)
            if 200 <= resp.status_code < 300:
                return True, resp.status_code, latency_ms, ""
            return False, resp.status_code, latency_ms, f"HTTP Error {resp.status_code}: {resp.text[:150]}"
    except Exception as e:
        latency_ms = round((time.perf_counter() - t0) * 1000, 1)
        return False, 0, latency_ms, str(e)


async def dispatch_notification(
    title: str,
    detail: str,
    status: str = "info",  # "success" | "warning" | "error" | "info"
    webhook_url: str | None = None,
    event_type: str | None = None,  # "taskCompleted" | "needsApproval" | "taskFailed" | "milestoneSteps"
    data_dir: Path | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Record event in local history and forward to webhook when allowed by DND/Quiet Hours/triggers."""
    prefs = load_notification_preferences(data_dir=data_dir)
    now_iso = datetime.now(UTC).isoformat()
    event_id = str(uuid.uuid4())[:8]

    suppressed_reason: str | None = None
    if event_type and event_type in prefs and not prefs.get(event_type, True):
        suppressed_reason = f"Trigger '{event_type}' is disabled in Notification Settings."
    elif prefs.get("doNotDisturb", False):
        suppressed_reason = "Do Not Disturb (DND) is active."
    elif is_in_quiet_hours(prefs, now=now):
        suppressed_reason = (
            f"Quiet Hours active ({prefs.get('quietHoursStart', '22:00')} - "
            f"{prefs.get('quietHoursEnd', '08:00')})."
        )

    event: dict[str, Any] = {
        "id": event_id,
        "title": title,
        "detail": detail,
        "timestamp": now_iso,
        "status": status if status in ("success", "warning", "error", "info") else "info",
    }
    if suppressed_reason:
        event["suppressed"] = True
        event["suppressed_reason"] = suppressed_reason

    save_notification_event(event, data_dir=data_dir)

    effective_webhook = (
        webhook_url.strip()
        if webhook_url and webhook_url.strip()
        else (
            str(prefs.get("webhookUrl") or "").strip()
            if prefs.get("webhookEnabled", False)
            else ""
        )
    )

    webhook_result = None
    if effective_webhook and not suppressed_reason:
        payload = {
            "app": "Seyal AI Desktop",
            "event_id": event_id,
            "title": title,
            "detail": detail,
            "status": event["status"],
            "timestamp": now_iso,
        }
        success, code, lat, err = await send_webhook_payload(effective_webhook, payload)
        webhook_result = {
            "delivered": success,
            "status_code": code,
            "latency_ms": lat,
            "error": err,
        }
    elif effective_webhook and suppressed_reason:
        webhook_result = {
            "delivered": False,
            "suppressed": True,
            "reason": suppressed_reason,
        }

    return {
        "event": event,
        "suppressed": bool(suppressed_reason),
        "suppressed_reason": suppressed_reason,
        "webhook": webhook_result,
    }


def subscribe_notification_events(data_dir: Path | None = None) -> Callable[[], None]:
    """Subscribe to EventBus autonomous task events so alerts persist and forward automatically."""
    bus = get_event_bus()

    async def _on_task_finished(event: Event) -> None:
        goal = str(event.data.get("goal") or "Autonomous Task")
        narration = str(event.data.get("narration") or "Completed successfully.")
        await dispatch_notification(
            title=f"Task Completed: {goal[:60]}",
            detail=narration[:220],
            status="success",
            event_type="taskCompleted",
            data_dir=data_dir,
        )

    async def _on_task_question(event: Event) -> None:
        question = str(event.data.get("question") or "Operator approval required.")
        await dispatch_notification(
            title="Needs Operator Approval",
            detail=question[:220],
            status="warning",
            event_type="needsApproval",
            data_dir=data_dir,
        )

    bus.on("computer_use.finished", _on_task_finished)
    bus.on("computer_use.question", _on_task_question)

    def _unsubscribe() -> None:
        bus.off("computer_use.finished", _on_task_finished)
        bus.off("computer_use.question", _on_task_question)

    return _unsubscribe
