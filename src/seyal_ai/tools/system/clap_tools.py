"""
Seyal AI Opt-In Clap-to-Launch Control Tool.

Strictly OFF by default; only runs when explicitly started by the user.
"""

from __future__ import annotations

from typing import Any

from seyal_ai.services.clap_daemon import ClapToLaunchDaemon, get_clap_daemon
from seyal_ai.tools.base import BaseTool, RiskLevel, TargetDevice, ToolResult


class ManageClapLaunchTool(BaseTool):
    """Control Seyal AI's opt-in Clap-to-Launch microphone listener."""

    def __init__(self, daemon: ClapToLaunchDaemon | None = None) -> None:
        self._daemon = daemon

    def _resolve_daemon(self) -> ClapToLaunchDaemon:
        return self._daemon if self._daemon is not None else get_clap_daemon()

    @property
    def name(self) -> str:
        return "manage_clap_launch"

    @property
    def description(self) -> str:
        return (
            "Inspect, start, stop, configure, or test Seyal AI's opt-in Clap-to-Launch listener "
            "(strictly OFF by default; never auto-starts on boot)."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["status", "start", "stop", "configure", "test"],
                    "description": "Action to perform on Clap-to-Launch.",
                },
                "sensitivity": {
                    "type": "string",
                    "enum": ["low", "medium", "high"],
                    "description": "Clap detection sensitivity preset.",
                },
                "required_claps": {
                    "type": "integer",
                    "minimum": 2,
                    "maximum": 3,
                    "description": "Number of consecutive claps required to wake Seyal AI (2 or 3).",
                },
            },
            "required": [],
        }

    @property
    def category(self) -> str:
        return "system"

    @property
    def risk_level(self) -> RiskLevel:
        return RiskLevel.LOW

    @property
    def target_device(self) -> TargetDevice:
        return TargetDevice.LAPTOP

    async def execute(
        self,
        action: str = "status",
        sensitivity: str | None = None,
        required_claps: int | None = None,
        **kwargs: Any,
    ) -> ToolResult:
        daemon = self._resolve_daemon()
        act = (action or "status").strip().lower()

        if act == "start":
            st = daemon.start()
            if st["running"]:
                return ToolResult.ok(
                    f"Clap-to-Launch started (sensitivity={st['sensitivity']}, claps={st['required_claps']}).",
                    status=st,
                )
            return ToolResult.fail(
                f"Could not start Clap-to-Launch: {st.get('last_error') or 'microphone unavailable'}",
                status=st,
            )

        if act == "stop":
            st = daemon.stop()
            return ToolResult.ok("Clap-to-Launch stopped and microphone released.", status=st)

        if act == "configure":
            st = daemon.update_config(sensitivity=sensitivity, required_claps=required_claps)
            return ToolResult.ok(
                f"Clap-to-Launch updated: sensitivity={st['sensitivity']}, required_claps={st['required_claps']}.",
                status=st,
            )

        if act == "test":
            res = daemon.simulate_trigger()
            return ToolResult.ok("Test clap wake alert fired.", **res)

        st = daemon.get_status()
        state = "running" if st["running"] else "stopped (OFF by default)"
        return ToolResult.ok(
            f"Clap-to-Launch is {state}. Sensitivity: {st['sensitivity']}, required claps: {st['required_claps']}, "
            f"triggers: {st['trigger_count']}.",
            status=st,
        )
