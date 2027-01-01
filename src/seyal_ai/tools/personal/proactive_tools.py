"""
Seyal AI Smart Proactive Check-ins Control Tool.

Allows voice and agent commands to inspect, enable, disable, snooze,
configure quiet hours/silence thresholds, or trigger a smart check-in immediately.
"""

from __future__ import annotations

from typing import Any

from seyal_ai.services.proactive_daemon import ProactiveWorkerDaemon, get_proactive_daemon
from seyal_ai.tools.base import BaseTool, RiskLevel, TargetDevice, ToolResult


class ConfigureProactiveCheckinsTool(BaseTool):
    """Manage Seyal AI's Smart Unprompted Check-ins (Proactive 2.0)."""

    def __init__(self, daemon: ProactiveWorkerDaemon | None = None) -> None:
        self._daemon = daemon

    def _resolve_daemon(self) -> ProactiveWorkerDaemon:
        return self._daemon if self._daemon is not None else get_proactive_daemon()

    @property
    def name(self) -> str:
        return "configure_proactive_checkins"

    @property
    def description(self) -> str:
        return (
            "View, enable, disable, snooze, configure, or trigger Seyal AI's smart "
            "unprompted proactive check-ins (silence threshold, cooldown, quiet hours)."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["status", "enable", "disable", "snooze", "checkin_now", "configure"],
                    "description": "Action to perform on smart proactive check-ins.",
                },
                "silence_minutes": {
                    "type": "integer",
                    "minimum": 5,
                    "maximum": 240,
                    "description": "Minutes of silence before a smart check-in triggers.",
                },
                "cooldown_minutes": {
                    "type": "integer",
                    "minimum": 10,
                    "maximum": 360,
                    "description": "Minimum gap in minutes between smart check-ins.",
                },
                "snooze_minutes": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 720,
                    "description": "How many minutes to snooze check-ins (for action='snooze').",
                },
                "quiet_hours_start": {
                    "type": "integer",
                    "minimum": 0,
                    "maximum": 23,
                    "description": "Start hour (0-23) when smart check-ins stay silent.",
                },
                "quiet_hours_end": {
                    "type": "integer",
                    "minimum": 0,
                    "maximum": 23,
                    "description": "End hour (0-23) when quiet hours end.",
                },
            },
            "required": [],
        }

    @property
    def category(self) -> str:
        return "personal"

    @property
    def risk_level(self) -> RiskLevel:
        return RiskLevel.LOW

    @property
    def target_device(self) -> TargetDevice:
        return TargetDevice.LAPTOP

    async def execute(
        self,
        action: str = "status",
        silence_minutes: int | None = None,
        cooldown_minutes: int | None = None,
        snooze_minutes: int | None = None,
        quiet_hours_start: int | None = None,
        quiet_hours_end: int | None = None,
        **kwargs: Any,
    ) -> ToolResult:
        daemon = self._resolve_daemon()
        act = (action or "status").strip().lower()

        if act == "enable":
            cfg = daemon.update_checkin_config(smart_checkins_enabled=True, snooze_until_ts=None)
            return ToolResult.ok(
                f"Smart check-ins enabled (after {cfg['silence_threshold_min']} min silence, quiet {cfg['quiet_hours_start']}:00-{cfg['quiet_hours_end']}:00).",
                config=cfg,
            )

        if act == "disable":
            cfg = daemon.update_checkin_config(smart_checkins_enabled=False)
            return ToolResult.ok("Smart check-ins disabled. Explicit reminders will still fire.", config=cfg)

        if act == "snooze":
            mins = int(snooze_minutes or 60)
            cfg = daemon.snooze_checkins(minutes=mins)
            return ToolResult.ok(f"Smart check-ins snoozed for {mins} minutes.", config=cfg)

        if act == "checkin_now":
            res = await daemon.trigger_smart_checkin_now()
            alert = res.get("alert")
            msg = str(alert.get("message") if alert else "Check-in queued.")
            return ToolResult.ok(msg, alert=alert)

        if act == "configure":
            updates: dict[str, Any] = {}
            if silence_minutes is not None:
                updates["silence_threshold_min"] = silence_minutes
            if cooldown_minutes is not None:
                updates["cooldown_min"] = cooldown_minutes
            if quiet_hours_start is not None:
                updates["quiet_hours_start"] = quiet_hours_start
            if quiet_hours_end is not None:
                updates["quiet_hours_end"] = quiet_hours_end
            cfg = daemon.update_checkin_config(**updates)
            return ToolResult.ok(
                f"Smart check-ins updated: silence {cfg['silence_threshold_min']}m, cooldown {cfg['cooldown_min']}m, quiet {cfg['quiet_hours_start']}:00-{cfg['quiet_hours_end']}:00.",
                config=cfg,
            )

        st = daemon.get_status()
        cfg = st["config"]
        state_word = "enabled" if cfg["smart_checkins_enabled"] else "disabled"
        snooze_note = " (currently snoozed)" if cfg["is_snoozed"] else ""
        return ToolResult.ok(
            f"Smart check-ins are {state_word}{snooze_note}. Silence threshold: {cfg['silence_threshold_min']}m, "
            f"cooldown: {cfg['cooldown_min']}m, quiet hours: {cfg['quiet_hours_start']}:00-{cfg['quiet_hours_end']}:00. "
            f"Check-ins sent this session: {st['checkins_sent']}.",
            status=st,
        )
