"""
Seyal AI Android ADB Tools for Voice & Autonomous Agent Execution.
"""

from __future__ import annotations

from typing import Any

from seyal_ai.devices.android_adb import AndroidADBController, get_android_adb_controller
from seyal_ai.tools.base import BaseTool, RiskLevel, TargetDevice, ToolResult


def _check_device_permission(accessor: str) -> str | None:
    from seyal_ai.core.config import get_settings
    from seyal_ai.security.permissions import PermissionScope, get_permission_engine

    perm_storage = get_settings().resolved_data_dir / "permissions.json"
    perm_engine = get_permission_engine(storage_path=perm_storage)
    status = perm_engine.get_scope_status(PermissionScope.DEVICE_CONTROL)
    if status is not None and (status.mode == "block" or not status.granted):
        return "Device Control permission is blocked in Settings -> Permissions."
    perm_engine.record_access(PermissionScope.DEVICE_CONTROL, accessor=accessor)
    return None


class AndroidListDevicesTool(BaseTool):
    """List connected Android phones detected via USB or Wi-Fi ADB."""

    def __init__(self, ctrl: AndroidADBController | None = None) -> None:
        self._ctrl = ctrl

    def _get_ctrl(self) -> AndroidADBController:
        return self._ctrl or get_android_adb_controller()

    @property
    def name(self) -> str:
        return "android_list_devices"

    @property
    def description(self) -> str:
        return "List Android phones currently connected via USB or Wi-Fi ADB."

    @property
    def parameters(self) -> dict[str, Any]:
        return {"type": "object", "properties": {}, "required": []}

    @property
    def category(self) -> str:
        return "devices"

    @property
    def risk_level(self) -> RiskLevel:
        return RiskLevel.LOW

    @property
    def target_device(self) -> TargetDevice:
        return TargetDevice.ANDROID

    async def execute(self, **kwargs: Any) -> ToolResult:
        denied = _check_device_permission("AndroidListDevicesTool")
        if denied:
            return ToolResult.fail(denied)
        try:
            st = await self._get_ctrl().get_status()
        except Exception as exc:
            return ToolResult.fail(str(exc))

        if not st["adb_installed"]:
            return ToolResult.fail("ADB executable not found on this laptop.")
        devices = st["devices"]
        if not devices:
            return ToolResult.ok("No Android devices connected right now.", devices=[])
        summary = ", ".join(
            f"{d.get('model') or d['serial']} ({d['state']})" for d in devices
        )
        return ToolResult.ok(f"Connected Android devices: {summary}", devices=devices)


class AndroidControlTool(BaseTool):
    """Control a connected Android phone via ADB (tap, swipe, key, text, launch app, open URL, Wi-Fi)."""

    def __init__(self, ctrl: AndroidADBController | None = None) -> None:
        self._ctrl = ctrl

    def _get_ctrl(self) -> AndroidADBController:
        return self._ctrl or get_android_adb_controller()

    @property
    def name(self) -> str:
        return "android_control_phone"

    @property
    def description(self) -> str:
        return (
            "Control a connected Android phone via ADB: tap coordinates, swipe, press keys "
            "(home/back/volume_up/volume_down/power), type text, launch apps (youtube, whatsapp, "
            "chrome, etc.), open URLs, or connect over Wi-Fi ADB."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["tap", "swipe", "key", "text", "launch_app", "open_url", "connect_wifi"],
                },
                "value": {"type": "string", "description": "App name, URL, key name, text, or IP."},
                "x": {"type": "integer"},
                "y": {"type": "integer"},
                "x2": {"type": "integer"},
                "y2": {"type": "integer"},
                "port": {"type": "integer"},
                "press_enter": {"type": "boolean"},
                "serial": {"type": "string"},
            },
            "required": ["action"],
        }

    @property
    def category(self) -> str:
        return "devices"

    @property
    def risk_level(self) -> RiskLevel:
        return RiskLevel.MEDIUM

    @property
    def target_device(self) -> TargetDevice:
        return TargetDevice.ANDROID

    async def execute(
        self,
        action: str = "",
        value: str = "",
        x: int = 0,
        y: int = 0,
        x2: int = 0,
        y2: int = 0,
        port: int = 5555,
        press_enter: bool = False,
        serial: str | None = None,
        **kwargs: Any,
    ) -> ToolResult:
        denied = _check_device_permission("AndroidControlTool")
        if denied:
            return ToolResult.fail(denied)
        ctrl = self._get_ctrl()
        act = (action or "").strip().lower()
        try:
            if act == "tap":
                res = await ctrl.tap(x, y, serial=serial)
            elif act == "swipe":
                res = await ctrl.swipe(x, y, x2, y2, serial=serial)
            elif act == "key":
                res = await ctrl.press_key(value, serial=serial)
            elif act == "text":
                res = await ctrl.input_text(value, press_enter=press_enter, serial=serial)
            elif act == "launch_app":
                res = await ctrl.launch_app(value, serial=serial)
            elif act == "open_url":
                res = await ctrl.open_url(value, serial=serial)
            elif act == "connect_wifi":
                res = await ctrl.connect_wifi(value, port=port)
                if not res.get("success"):
                    return ToolResult.fail(res.get("message") or "Wi-Fi ADB connect failed.")
            else:
                return ToolResult.fail(f"Unsupported Android action '{action}'.")
            return ToolResult.ok(f"Android action '{act}' completed.", **res)
        except Exception as exc:
            return ToolResult.fail(str(exc))


class AndroidScreenTool(BaseTool):
    """Capture screen and telemetry from the connected Android phone."""

    def __init__(self, ctrl: AndroidADBController | None = None) -> None:
        self._ctrl = ctrl

    def _get_ctrl(self) -> AndroidADBController:
        return self._ctrl or get_android_adb_controller()

    @property
    def name(self) -> str:
        return "android_capture_phone_screen"

    @property
    def description(self) -> str:
        return "Capture current screenshot dimensions and device telemetry from a connected Android phone."

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {"serial": {"type": "string"}},
            "required": [],
        }

    @property
    def category(self) -> str:
        return "devices"

    @property
    def risk_level(self) -> RiskLevel:
        return RiskLevel.LOW

    @property
    def target_device(self) -> TargetDevice:
        return TargetDevice.ANDROID

    async def execute(self, serial: str | None = None, **kwargs: Any) -> ToolResult:
        denied = _check_device_permission("AndroidScreenTool")
        if denied:
            return ToolResult.fail(denied)
        try:
            ctrl = self._get_ctrl()
            tel = await ctrl.get_telemetry(serial=serial)
            shot = await ctrl.capture_screen_base64(serial=tel["serial"])
            bat_lvl = tel.get("battery", {}).get("level")
            return ToolResult.ok(
                f"Captured screen from {tel.get('model') or tel['serial']} "
                f"({shot['original_width']}x{shot['original_height']}, battery={bat_lvl}%).",
                telemetry=tel,
                width=shot["original_width"],
                height=shot["original_height"],
            )
        except Exception as exc:
            return ToolResult.fail(str(exc))


def get_android_tools() -> list[BaseTool]:
    return [
        AndroidListDevicesTool(),
        AndroidControlTool(),
        AndroidScreenTool(),
    ]
