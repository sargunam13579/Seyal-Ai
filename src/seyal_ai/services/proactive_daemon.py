"""
Seyal AI Proactive Worker Daemon.

Runs quietly in the background (15s tick) so Seyal AI acts like a true proactive
personal worker instead of waiting passively for clicks:
1. Checks due one-time reminders in UserKnowledgeService, queues spoken alert,
   emits an EventBus event, and auto-clears the reminder.
2. Monitors laptop battery (<= 20% while unplugged), alerting at most once per 10 min.
3. Starts and stops the AutomationScheduler cleanly with the API lifespan.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections import deque
from pathlib import Path
from typing import Any

from seyal_ai.automation.scheduler import AutomationScheduler, get_automation_scheduler
from seyal_ai.services.user_knowledge_service import (
    UserKnowledgeService,
    get_user_knowledge_service,
)
from seyal_ai.utils.events import EventBus, get_event_bus
from seyal_ai.utils.logging import get_logger

log = get_logger("services.proactive_daemon")

LOW_BATTERY_THRESHOLD = 20
LOW_BATTERY_COOLDOWN_SEC = 600.0  # 10 minutes
DEFAULT_POLL_INTERVAL_SEC = 15.0


class ProactiveWorkerDaemon:
    """Background daemon delivering spoken reminders, battery alerts, and scheduled routines."""

    def __init__(
        self,
        hub_service: UserKnowledgeService | None = None,
        scheduler: AutomationScheduler | None = None,
        event_bus: EventBus | None = None,
        poll_interval_sec: float = DEFAULT_POLL_INTERVAL_SEC,
        data_dir: Path | None = None,
    ) -> None:
        self._data_dir = data_dir
        self._hub_service = hub_service
        self._scheduler = scheduler
        self._event_bus = event_bus or get_event_bus()
        self._poll_interval_sec = max(1.0, float(poll_interval_sec))

        self._alerts: deque[dict[str, Any]] = deque(maxlen=100)
        self._running = False
        self._task: asyncio.Task[None] | None = None
        self._last_check_ts: float | None = None
        self._last_battery_alert_ts: float = 0.0
        self._reminders_triggered: int = 0
        self._battery_alerts_sent: int = 0

    def _get_hub(self) -> UserKnowledgeService:
        if self._hub_service is not None:
            return self._hub_service
        if self._data_dir is not None:
            return get_user_knowledge_service(storage_path=self._data_dir / "user_knowledge_hub.json")
        from seyal_ai.core.config import get_settings

        return get_user_knowledge_service(
            storage_path=get_settings().resolved_data_dir / "user_knowledge_hub.json"
        )

    def _get_scheduler(self) -> AutomationScheduler:
        if self._scheduler is not None:
            return self._scheduler
        return get_automation_scheduler()

    @property
    def is_running(self) -> bool:
        return self._running

    async def start(self) -> None:
        """Start proactive polling loop and AutomationScheduler."""
        if self._running:
            return
        self._running = True
        try:
            await self._get_scheduler().start()
        except Exception as sched_err:
            log.debug("AutomationScheduler start notice: %s", sched_err)
        self._task = asyncio.create_task(self._loop())
        log.info("ProactiveWorkerDaemon started (poll=%.1fs)", self._poll_interval_sec)

    async def stop(self) -> None:
        """Stop proactive polling loop and AutomationScheduler cleanly."""
        self._running = False
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None
        try:
            await self._get_scheduler().stop()
        except Exception as sched_err:
            log.debug("AutomationScheduler stop notice: %s", sched_err)
        log.info("ProactiveWorkerDaemon stopped")

    async def _loop(self) -> None:
        while self._running:
            try:
                await self.check_now()
            except asyncio.CancelledError:
                break
            except Exception as exc:
                log.debug("ProactiveWorkerDaemon tick error: %s", exc)
            try:
                await asyncio.sleep(self._poll_interval_sec)
            except asyncio.CancelledError:
                break

    def push_alert(
        self,
        title: str,
        message: str,
        category: str = "reminder",
        priority: str = "normal",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Queue a proactive spoken alert for the Voice HUD."""
        alert = {
            "id": f"alert_{int(time.time())}_{uuid.uuid4().hex[:6]}",
            "title": title.strip(),
            "message": message.strip(),
            "category": category,
            "priority": priority,
            "created_at": time.time(),
            "acked": False,
            "metadata": dict(metadata or {}),
        }
        self._alerts.append(alert)
        return alert

    def get_alerts(self, include_acked: bool = False) -> list[dict[str, Any]]:
        if include_acked:
            return list(self._alerts)
        return [a for a in self._alerts if not a.get("acked", False)]

    def ack_alerts(self, alert_ids: list[str] | None = None) -> int:
        """Acknowledge specific alert IDs, or all unread alerts when alert_ids is None."""
        id_set = set(alert_ids) if alert_ids else None
        count = 0
        for alert in self._alerts:
            if alert.get("acked"):
                continue
            if id_set is None or alert.get("id") in id_set:
                alert["acked"] = True
                count += 1
        return count

    async def check_now(self, now_ts: float | None = None) -> dict[str, Any]:
        """Run a single proactive check cycle for due reminders and low battery."""
        current_ts = float(now_ts if now_ts is not None else time.time())
        self._last_check_ts = current_ts
        emitted: list[dict[str, Any]] = []

        # 1. Due one-time reminders -> emit spoken alert & auto-remove
        try:
            hub = self._get_hub()
            due_reminders = hub.get_due_reminders(now_ts=current_ts)
            for rem in due_reminders:
                rem_id = str(rem.get("id") or "")
                title = str(rem.get("title") or "Reminder").strip()
                notes = str(rem.get("notes") or "").strip()
                spoken = f"Reminder sago: {title}."
                if notes:
                    spoken += f" {notes}"
                alert = self.push_alert(
                    title=title,
                    message=spoken,
                    category="reminder",
                    priority="high",
                    metadata={"reminder_id": rem_id, "target_time": rem.get("target_time", "")},
                )
                emitted.append(alert)
                self._reminders_triggered += 1
                if rem_id:
                    hub.complete_and_remove_reminder(rem_id)
                await self._event_bus.emit(
                    "proactive.alert",
                    alert,
                    source="proactive_daemon",
                )
        except Exception as rem_err:
            log.debug("Reminder check notice: %s", rem_err)

        # 2. Low battery monitor (<= 20% while unplugged, max once per 10 min)
        try:
            if (current_ts - self._last_battery_alert_ts) >= LOW_BATTERY_COOLDOWN_SEC:
                battery_alert = self._check_low_battery()
                if battery_alert is not None:
                    self._last_battery_alert_ts = current_ts
                    self._battery_alerts_sent += 1
                    emitted.append(battery_alert)
                    await self._event_bus.emit(
                        "proactive.alert",
                        battery_alert,
                        source="proactive_daemon",
                    )
        except Exception as bat_err:
            log.debug("Battery check notice: %s", bat_err)

        return {
            "checked_at": current_ts,
            "new_alerts_count": len(emitted),
            "new_alerts": emitted,
        }

    def _check_low_battery(self) -> dict[str, Any] | None:
        try:
            import psutil

            batt = psutil.sensors_battery()
        except Exception:
            return None
        if batt is None:
            return None
        pct = int(round(batt.percent))
        if not batt.power_plugged and pct <= LOW_BATTERY_THRESHOLD:
            return self.push_alert(
                title="Low Battery",
                message=f"Battery warning sago: only {pct}% remaining. Please plug in the charger.",
                category="battery",
                priority="high",
                metadata={"percent": pct, "power_plugged": False},
            )
        return None

    def get_status(self) -> dict[str, Any]:
        hub_pending = 0
        try:
            hub_pending = len(self._get_hub().get_reminders())
        except Exception:
            pass
        return {
            "daemon_running": self._running,
            "poll_interval_sec": self._poll_interval_sec,
            "last_check_ts": self._last_check_ts,
            "unread_alerts_count": len(self.get_alerts(include_acked=False)),
            "total_alerts_cached": len(self._alerts),
            "pending_reminders_count": hub_pending,
            "reminders_triggered": self._reminders_triggered,
            "battery_alerts_sent": self._battery_alerts_sent,
        }


_daemon: ProactiveWorkerDaemon | None = None


def get_proactive_daemon(data_dir: Path | None = None) -> ProactiveWorkerDaemon:
    """Return the process-wide ProactiveWorkerDaemon singleton."""
    global _daemon
    if _daemon is None:
        _daemon = ProactiveWorkerDaemon(data_dir=data_dir)
    return _daemon
