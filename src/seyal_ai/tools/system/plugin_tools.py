"""
Seyal AI Hot-Drop Plugin Management Tool.
"""

from __future__ import annotations

from typing import Any

from seyal_ai.services.plugin_loader import HotDropPluginManager, get_plugin_manager
from seyal_ai.tools.base import BaseTool, RiskLevel, TargetDevice, ToolResult


class ManagePluginsTool(BaseTool):
    """List, hot-reload, enable, or disable Seyal AI single-file plugins."""

    def __init__(self, manager: HotDropPluginManager | None = None) -> None:
        self._manager = manager

    def _resolve_manager(self) -> HotDropPluginManager:
        return self._manager if self._manager is not None else get_plugin_manager()

    @property
    def name(self) -> str:
        return "manage_plugins"

    @property
    def description(self) -> str:
        return "List, reload, enable, or disable Seyal AI hot-drop single-file plugins."

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["list", "reload", "enable", "disable"],
                    "description": "Plugin management action.",
                },
                "plugin_id": {
                    "type": "string",
                    "description": "Plugin ID (required for enable/disable).",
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
        action: str = "list",
        plugin_id: str = "",
        **kwargs: Any,
    ) -> ToolResult:
        mgr = self._resolve_manager()
        act = (action or "list").strip().lower()

        if act == "reload":
            res = mgr.reload_plugins()
            return ToolResult.ok(
                f"Reloaded {res['loaded_plugins']}/{res['total_plugins']} plugin(s) ({len(res['registered_tools'])} tool(s) active).",
                **res,
            )

        if act in ("enable", "disable"):
            pid = (plugin_id or "").strip()
            if not pid:
                return ToolResult.fail(f"Parameter 'plugin_id' is required for '{act}'.")
            res = mgr.set_plugin_enabled(pid, enabled=(act == "enable"))
            state = "enabled" if act == "enable" else "disabled"
            return ToolResult.ok(f"Plugin '{pid}' {state} and reloaded.", **res)

        plugins = mgr.list_plugins()
        if not plugins:
            return ToolResult.ok("No plugins loaded.", plugins=[], count=0)
        lines = [
            f"- {p['id']} ({'ON' if p['loaded'] else 'OFF'}, {p['source']}): {', '.join(p['tools']) or 'no tools'}"
            for p in plugins
        ]
        return ToolResult.ok(
            f"{len(plugins)} plugin(s):\n" + "\n".join(lines),
            plugins=plugins,
            count=len(plugins),
        )
