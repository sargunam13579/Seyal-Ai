"""
Seyal AI Proactive Worker Daemon (Proactive 2.0).

Runs quietly in the background (15s tick) so Seyal AI acts like a true proactive
personal worker instead of waiting passively for clicks:
1. Checks due one-time reminders in UserKnowledgeService (always fires, even in quiet hours).
2. Monitors laptop battery (<= 20% while unplugged, max once per 10 min).
3. Guards against high RAM usage (>= 90%, max once per 30 min, skipped during games/movies).
4. Smart Unprompted Check-ins: time-of-day + silence + active window + project/reminder-aware,
   with quiet hours (23:00–07:00), cooldown, snooze, persistence, and fullscreen suppression.
5. Starts and stops the AutomationScheduler cleanly with the API lifespan.
"""

from __future__ import annotations

import asyncio
import contextlib
import datetime
import json
import time
import uuid
from collections import deque
from collections.abc import Callable
from pathlib import Path
from typing import Any

from seyal_ai.automation.scheduler import AutomationScheduler, get_automation_scheduler
from seyal_ai.services.user_knowledge_service import (
    UserKnowledgeService,
    get_user_knowledge_service,
)
from seyal_ai.utils.events import Event, EventBus, get_event_bus
from seyal_ai.utils.logging import get_logger

log = get_logger("services.proactive_daemon")

LOW_BATTERY_THRESHOLD = 20
LOW_BATTERY_COOLDOWN_SEC = 600.0  # 10 minutes
DEFAULT_POLL_INTERVAL_SEC = 15.0

DEFAULT_SILENCE_THRESHOLD_MIN = 30
DEFAULT_CHECKIN_COOLDOWN_MIN = 45
DEFAULT_QUIET_HOURS_START = 23
DEFAULT_QUIET_HOURS_END = 7
HIGH_RAM_THRESHOLD = 90.0
HIGH_RAM_COOLDOWN_SEC = 1800.0  # 30 minutes

_SUPPRESS_WINDOW_KEYWORDS: tuple[str, ...] = (
    "valorant",
    "counter-strike",
    "cs2",
    "gta",
    "minecraft",
    "elden ring",
    "fortnite",
    "steam",
    "netflix",
    "prime video",
    "hotstar",
    "vlc media player",
    "zoom meeting",
    "microsoft teams",
    "google meet",
)
_CODING_WINDOW_KEYWORDS: tuple[str, ...] = (
    "visual studio code",
    "vs code",
    "pycharm",
    "cursor",
    "intellij",
    "powershell",
    "windows terminal",
    "cmd.exe",
    ".py",
    ".ts",
    ".tsx",
    "antigravity",
)
_STUDY_WINDOW_KEYWORDS: tuple[str, ...] = (
    ".pdf",
    "word",
    "notion",
    "obsidian",
    "powerpoint",
    "excel",
    "docs",
    "slides",
)
_BROWSER_WINDOW_KEYWORDS: tuple[str, ...] = (
    "chrome",
    "edge",
    "firefox",
    "brave",
    "opera",
    "youtube",
)


def _default_config() -> dict[str, Any]:
    return {
        "smart_checkins_enabled": True,
        "silence_threshold_min": DEFAULT_SILENCE_THRESHOLD_MIN,
        "cooldown_min": DEFAULT_CHECKIN_COOLDOWN_MIN,
        "quiet_hours_start": DEFAULT_QUIET_HOURS_START,
        "quiet_hours_end": DEFAULT_QUIET_HOURS_END,
        "snooze_until_ts": None,
    }


def _clamp_int(value: Any, low: int, high: int, fallback: int) -> int:
    try:
        return max(low, min(high, int(value)))
    except Exception:
        return fallback


class ProactiveWorkerDaemon:
    """Background daemon delivering reminders, battery/RAM guards, and smart check-ins."""

    def __init__(
        self,
        hub_service: UserKnowledgeService | None = None,
        scheduler: AutomationScheduler | None = None,
        event_bus: EventBus | None = None,
        poll_interval_sec: float = DEFAULT_POLL_INTERVAL_SEC,
        data_dir: Path | None = None,
        active_window_provider: Callable[[], dict[str, Any] | None] | None = None,
        ram_percent_provider: Callable[[], float | None] | None = None,
    ) -> None:
        self._data_dir = Path(data_dir) if data_dir is not None else None
        self._hub_service = hub_service
        self._scheduler = scheduler
        self._event_bus = event_bus or get_event_bus()
        self._poll_interval_sec = max(1.0, float(poll_interval_sec))
        self._active_window_provider = active_window_provider
        self._ram_percent_provider = ram_percent_provider

        self._alerts: deque[dict[str, Any]] = deque(maxlen=100)
        self._running = False
        self._task: asyncio.Task[None] | None = None
        self._last_check_ts: float | None = None
        self._last_battery_alert_ts: float = 0.0
        self._last_ram_alert_ts: float = 0.0
        self._last_user_activity_ts: float | None = None
        self._last_checkin_ts: float = 0.0
        self._last_checkin_signature: str = ""
        self._reminders_triggered: int = 0
        self._battery_alerts_sent: int = 0
        self._ram_alerts_sent: int = 0
        self._checkins_sent: int = 0
        self._activity_handler_registered = False

        self._config: dict[str, Any] = _default_config()
        self._load_config()

    def _config_path(self) -> Path | None:
        if self._data_dir is None:
            return None
        return self._data_dir / "proactive_config.json"

    def _load_config(self) -> None:
        path = self._config_path()
        if path is None or not path.exists():
            return
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return
            self._apply_config_dict(raw)
        except Exception as exc:
            log.debug("Could not load proactive config: %s", exc)

    def _save_config(self) -> None:
        path = self._config_path()
        if path is None:
            return
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._config, indent=2), encoding="utf-8")
            tmp.replace(path)
        except Exception as exc:
            log.debug("Could not save proactive config: %s", exc)

    def _apply_config_dict(self, updates: dict[str, Any]) -> None:
        if "smart_checkins_enabled" in updates and updates["smart_checkins_enabled"] is not None:
            self._config["smart_checkins_enabled"] = bool(updates["smart_checkins_enabled"])
        if "silence_threshold_min" in updates and updates["silence_threshold_min"] is not None:
            self._config["silence_threshold_min"] = _clamp_int(
                updates["silence_threshold_min"], 5, 240, self._config["silence_threshold_min"]
            )
        if "cooldown_min" in updates and updates["cooldown_min"] is not None:
            self._config["cooldown_min"] = _clamp_int(
                updates["cooldown_min"], 10, 360, self._config["cooldown_min"]
            )
        if "quiet_hours_start" in updates and updates["quiet_hours_start"] is not None:
            self._config["quiet_hours_start"] = _clamp_int(
                updates["quiet_hours_start"], 0, 23, self._config["quiet_hours_start"]
            )
        if "quiet_hours_end" in updates and updates["quiet_hours_end"] is not None:
            self._config["quiet_hours_end"] = _clamp_int(
                updates["quiet_hours_end"], 0, 23, self._config["quiet_hours_end"]
            )
        if "snooze_until_ts" in updates:
            val = updates["snooze_until_ts"]
            self._config["snooze_until_ts"] = float(val) if val is not None else None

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

    async def _on_user_activity(self, event: Event) -> None:
        self.record_user_activity(source=event.name or "event")

    def record_user_activity(
        self,
        source: str = "interaction",
        now_ts: float | None = None,
    ) -> float:
        """Reset the silence clock whenever the user interacts with Seyal AI."""
        ts = float(now_ts if now_ts is not None else time.time())
        self._last_user_activity_ts = ts
        log.debug("User activity recorded (%s)", source)
        return ts

    async def start(self) -> None:
        """Start proactive polling loop, EventBus listeners, and AutomationScheduler."""
        if self._running:
            return
        self._running = True
        if not self._activity_handler_registered:
            self._event_bus.on("user.message", self._on_user_activity)
            self._event_bus.on("assistant.response", self._on_user_activity)
            self._activity_handler_registered = True
        try:
            await self._get_scheduler().start()
        except Exception as sched_err:
            log.debug("AutomationScheduler start notice: %s", sched_err)
        self._task = asyncio.create_task(self._loop())
        log.info("ProactiveWorkerDaemon started (poll=%.1fs)", self._poll_interval_sec)

    async def stop(self) -> None:
        """Stop proactive polling loop, unsubscribe listeners, and stop scheduler cleanly."""
        self._running = False
        if self._activity_handler_registered:
            with contextlib.suppress(ValueError):
                self._event_bus.off("user.message", self._on_user_activity)
            with contextlib.suppress(ValueError):
                self._event_bus.off("assistant.response", self._on_user_activity)
            self._activity_handler_registered = False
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

    def _is_quiet_hours(self, ts: float) -> bool:
        start = int(self._config["quiet_hours_start"])
        end = int(self._config["quiet_hours_end"])
        if start == end:
            return False
        hour = datetime.datetime.fromtimestamp(ts).hour
        if start > end:
            return hour >= start or hour < end
        return start <= hour < end

    def _get_active_window_title(self) -> str:
        try:
            if self._active_window_provider is not None:
                info = self._active_window_provider()
            else:
                from seyal_ai.services.awareness import get_awareness_service

                info = get_awareness_service().get_active_window()
            if isinstance(info, dict):
                return str(info.get("title") or "").strip()
        except Exception:
            pass
        return ""

    def _get_ram_percent(self) -> float | None:
        try:
            if self._ram_percent_provider is not None:
                val = self._ram_percent_provider()
                return float(val) if val is not None else None
            import psutil

            return float(psutil.virtual_memory().percent)
        except Exception:
            return None

    def _classify_window(self, title: str) -> str:
        lower = (title or "").lower()
        if not lower:
            return "general"
        if any(kw in lower for kw in _SUPPRESS_WINDOW_KEYWORDS):
            return "suppress"
        if any(kw in lower for kw in _CODING_WINDOW_KEYWORDS):
            return "coding"
        if any(kw in lower for kw in _STUDY_WINDOW_KEYWORDS):
            return "study"
        if any(kw in lower for kw in _BROWSER_WINDOW_KEYWORDS):
            return "browser"
        return "general"

    def _time_bucket(self, ts: float) -> str:
        hour = datetime.datetime.fromtimestamp(ts).hour
        if 7 <= hour <= 11:
            return "morning"
        if 12 <= hour <= 16:
            return "afternoon"
        if 17 <= hour <= 20:
            return "evening"
        if 21 <= hour <= 22:
            return "late_evening"
        return "night"

    def _compose_smart_checkin(
        self,
        current_ts: float,
        silence_minutes: int,
        window_title: str,
        window_kind: str,
    ) -> tuple[str, str, dict[str, Any]]:
        user_name = "sago"
        project_hint = ""
        pending_count = 0
        try:
            hub = self._get_hub().get_full_hub()
            facts = hub.get("user_knowledge") or {}
            if isinstance(facts, dict):
                user_name = str(
                    facts.get("preferred_name") or facts.get("name") or "sago"
                ).strip() or "sago"
                project_hint = str(
                    facts.get("current_project") or facts.get("project") or facts.get("goal") or ""
                ).strip()
            pending_count = len(hub.get("one_time_reminders") or [])
        except Exception:
            pass

        bucket = self._time_bucket(current_ts)
        rem_clause = (
            f" {pending_count} pending reminder irukku."
            if pending_count == 1
            else f" {pending_count} pending reminders irukku."
            if pending_count > 1
            else ""
        )

        if window_kind == "coding":
            title = "Smart Check-in · Focus"
            focus_subject = project_hint if project_hint else "coding"
            variants = [
                f"Hey {user_name}, {silence_minutes} minutes ah {focus_subject}-la deep focus ah irukka. Oru quick break edukkalama, illa next step help pannava?{rem_clause}",
                f"{user_name}, romba nerama code panra! Water kudichittu oru 2 minute stretch pannu; edhaachum error debug pannanuma?{rem_clause}",
            ]
        elif window_kind == "study":
            title = "Smart Check-in · Study"
            variants = [
                f"Hey {user_name}, {silence_minutes} minutes ah study/docs-la irukka. Key summary venuma illa oru quick quiz podalama?{rem_clause}",
                f"{user_name}, nalla focus-oda padikkura. Doubt irundha kelu, illa short break eduthukko.{rem_clause}",
            ]
        elif bucket == "morning":
            title = "Smart Check-in · Morning"
            proj_line = f" {project_hint} la start pannalama?" if project_hint else " Innaikku top priority enna?"
            variants = [
                f"Good morning {user_name}!{proj_line}{rem_clause}",
                f"Morning {user_name}, ready ah irukken.{proj_line}{rem_clause}",
            ]
        elif bucket == "afternoon":
            title = "Smart Check-in · Afternoon"
            variants = [
                f"Hey {user_name}, afternoon check-in. Water/lunch aacha? Next task enna pannalam?{rem_clause}",
                f"{user_name}, konjam calm ah irukku — oru chinna reset eduthuttu continue pannalam.{rem_clause}",
            ]
        elif bucket == "evening":
            title = "Smart Check-in · Evening"
            variants = [
                f"Hey {user_name}, evening aagiduchu. Innaikku pending tasks wrap up panna help pannava?{rem_clause}",
                f"{user_name}, day epdi pochu? Next task or quick news update venuma?{rem_clause}",
            ]
        elif bucket == "late_evening":
            title = "Smart Check-in · Wind Down"
            variants = [
                f"Hey {user_name}, night aagudhu. Remaining work ah tomorrow reminder ah save pannattuma?{rem_clause}",
                f"{user_name}, konjam rest edukkura time aagudhu. Wrap up pannalama?{rem_clause}",
            ]
        else:
            title = "Smart Check-in"
            variants = [
                f"Hey {user_name}, {silence_minutes} minutes ah quiet ah irukku. Edhaachum help venuma?{rem_clause}",
                f"Naan inga ready ah irukken {user_name}. Next command sollunga.{rem_clause}",
            ]

        message = variants[0]
        if message == self._last_checkin_signature and len(variants) > 1:
            message = variants[1]
        self._last_checkin_signature = message

        metadata = {
            "time_bucket": bucket,
            "window_kind": window_kind,
            "active_window": window_title[:120],
            "silence_minutes": silence_minutes,
            "pending_reminders": pending_count,
            "project_hint": project_hint[:120],
        }
        return title, message, metadata

    async def check_now(
        self,
        now_ts: float | None = None,
        force_checkin: bool = False,
    ) -> dict[str, Any]:
        """Run a proactive check cycle for reminders, battery, RAM, and smart check-ins."""
        current_ts = float(now_ts if now_ts is not None else time.time())
        self._last_check_ts = current_ts
        if self._last_user_activity_ts is None:
            self._last_user_activity_ts = current_ts

        emitted: list[dict[str, Any]] = []

        # 1. Due one-time reminders -> always fire, even during quiet hours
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

        window_title = self._get_active_window_title()
        window_kind = self._classify_window(window_title)
        silence_sec = max(0.0, current_ts - self._last_user_activity_ts)
        silence_minutes = int(silence_sec // 60)

        # 3. High RAM guard (>= 90%, cooldown 30 min, skipped on tiny ticks & games/movies)
        try:
            if (
                self._config["smart_checkins_enabled"]
                and silence_sec >= 60.0
                and window_kind != "suppress"
                and (
                    self._last_ram_alert_ts == 0.0
                    or (current_ts - self._last_ram_alert_ts) >= HIGH_RAM_COOLDOWN_SEC
                )
            ):
                ram_pct = self._get_ram_percent()
                if ram_pct is not None and ram_pct >= HIGH_RAM_THRESHOLD:
                    self._last_ram_alert_ts = current_ts
                    self._ram_alerts_sent += 1
                    ram_alert = self.push_alert(
                        title="High Memory Usage",
                        message=f"RAM warning sago: memory usage {ram_pct:.0f}% reach aagiduchu. Heavy tabs close pannava?",
                        category="system",
                        priority="normal",
                        metadata={"ram_percent": round(ram_pct, 1)},
                    )
                    emitted.append(ram_alert)
                    await self._event_bus.emit(
                        "proactive.alert",
                        ram_alert,
                        source="proactive_daemon",
                    )
        except Exception as ram_err:
            log.debug("RAM guard check notice: %s", ram_err)

        # 4. Smart Unprompted Check-in (Proactive 2.0)
        try:
            snooze_until = self._config.get("snooze_until_ts")
            not_snoozed = snooze_until is None or current_ts >= float(snooze_until)
            silence_ok = silence_sec >= float(self._config["silence_threshold_min"]) * 60.0
            cooldown_ok = (
                self._last_checkin_ts == 0.0
                or (current_ts - self._last_checkin_ts) >= float(self._config["cooldown_min"]) * 60.0
            )
            eligible = force_checkin or (
                bool(self._config["smart_checkins_enabled"])
                and not_snoozed
                and not self._is_quiet_hours(current_ts)
                and silence_ok
                and cooldown_ok
                and window_kind != "suppress"
            )
            if eligible:
                c_title, c_message, c_meta = self._compose_smart_checkin(
                    current_ts=current_ts,
                    silence_minutes=silence_minutes,
                    window_title=window_title,
                    window_kind=window_kind,
                )
                checkin_alert = self.push_alert(
                    title=c_title,
                    message=c_message,
                    category="checkin",
                    priority="normal",
                    metadata=c_meta,
                )
                self._last_checkin_ts = current_ts
                self._checkins_sent += 1
                emitted.append(checkin_alert)
                await self._event_bus.emit(
                    "proactive.alert",
                    checkin_alert,
                    source="proactive_daemon",
                )
        except Exception as chk_err:
            log.debug("Smart check-in notice: %s", chk_err)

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

    def get_checkin_config(self, now_ts: float | None = None) -> dict[str, Any]:
        """Return persisted smart check-in settings and live snooze/quiet-hour flags."""
        ts = float(now_ts if now_ts is not None else time.time())
        snooze_until = self._config.get("snooze_until_ts")
        is_snoozed = snooze_until is not None and ts < float(snooze_until)
        return {
            **self._config,
            "is_snoozed": is_snoozed,
            "in_quiet_hours": self._is_quiet_hours(ts),
        }

    def update_checkin_config(self, **updates: Any) -> dict[str, Any]:
        """Update and persist smart check-in preferences."""
        self._apply_config_dict(updates)
        self._save_config()
        return self.get_checkin_config()

    def snooze_checkins(self, minutes: int = 60, now_ts: float | None = None) -> dict[str, Any]:
        """Temporarily pause smart unprompted check-ins for ``minutes`` minutes."""
        safe_minutes = _clamp_int(minutes, 1, 720, 60)
        base_ts = float(now_ts if now_ts is not None else time.time())
        self._config["snooze_until_ts"] = base_ts + safe_minutes * 60.0
        self._save_config()
        return self.get_checkin_config(now_ts=base_ts)

    async def trigger_smart_checkin_now(self, now_ts: float | None = None) -> dict[str, Any]:
        """Force-emit a context-aware smart check-in right away."""
        res = await self.check_now(now_ts=now_ts, force_checkin=True)
        checkin_alert = next(
            (a for a in res["new_alerts"] if a.get("category") == "checkin"),
            None,
        )
        return {
            "alert": checkin_alert,
            "checked_at": res["checked_at"],
            "status": self.get_status(now_ts=res["checked_at"]),
        }

    def get_status(self, now_ts: float | None = None) -> dict[str, Any]:
        ts = float(now_ts if now_ts is not None else time.time())
        hub_pending = 0
        try:
            hub_pending = len(self._get_hub().get_reminders())
        except Exception:
            pass
        silence_minutes = (
            int(max(0.0, ts - self._last_user_activity_ts) // 60)
            if self._last_user_activity_ts is not None
            else 0
        )
        cfg = self.get_checkin_config(now_ts=ts)
        return {
            "daemon_running": self._running,
            "poll_interval_sec": self._poll_interval_sec,
            "last_check_ts": self._last_check_ts,
            "unread_alerts_count": len(self.get_alerts(include_acked=False)),
            "total_alerts_cached": len(self._alerts),
            "pending_reminders_count": hub_pending,
            "reminders_triggered": self._reminders_triggered,
            "battery_alerts_sent": self._battery_alerts_sent,
            "ram_alerts_sent": self._ram_alerts_sent,
            "smart_checkins_enabled": bool(cfg["smart_checkins_enabled"]),
            "checkins_sent": self._checkins_sent,
            "last_checkin_ts": self._last_checkin_ts or None,
            "silence_minutes": silence_minutes,
            "snooze_until_ts": cfg["snooze_until_ts"],
            "in_quiet_hours": cfg["in_quiet_hours"],
            "config": cfg,
        }


_daemon: ProactiveWorkerDaemon | None = None


def get_proactive_daemon(data_dir: Path | None = None) -> ProactiveWorkerDaemon:
    """Return the process-wide ProactiveWorkerDaemon singleton."""
    global _daemon
    if _daemon is None:
        _daemon = ProactiveWorkerDaemon(data_dir=data_dir)
    return _daemon
