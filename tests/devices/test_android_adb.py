"""
End-to-end tests for Module 6 — Android ADB Phone Control.

Verifies:
- Real local adb.exe auto-discovery and version check
- Pure output parsers (devices -l & dumpsys battery)
- Security validation (rejects shell injection, bad serials, bad URL schemes, bad packages)
- Mocked subprocess flows for tap, swipe, input_text, press_key, launch_app alias,
  connect_wifi, and PNG->JPEG screen capture
- FastAPI /api/android/* routes + PermissionScope.DEVICE_CONTROL 403 enforcement
- Tool registration in get_laptop_tools()
"""

from __future__ import annotations

import base64
import io
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from seyal_ai.api.routes import android as android_routes
from seyal_ai.devices.android_adb import (
    AndroidADBController,
    _escape_android_input_text,
    _validate_host,
    _validate_package,
    _validate_serial,
    _validate_url,
    parse_adb_devices_output,
    parse_battery_output,
)
from seyal_ai.security.permissions import PermissionScope, get_permission_engine
from seyal_ai.tools.system import get_laptop_tools


@pytest.mark.asyncio
async def test_real_local_adb_detected(tmp_path: Path) -> None:
    ctrl = AndroidADBController(pull_dir=tmp_path)
    st = await ctrl.get_status()
    assert st["adb_installed"] is True
    assert "adb.exe" in (st["adb_path"] or "").lower()
    assert "android debug bridge" in (st["adb_version"] or "").lower()


def test_parsers_and_security_validation() -> None:
    raw_devices = (
        "List of devices attached\n"
        "RZ8T12345AB            device product:a52q model:SM_A525F device:a52q transport_id:1\n"
        "192.168.1.45:5555      offline product:pixel model:Pixel_8 device:shiba transport_id:2\n"
    )
    devs = parse_adb_devices_output(raw_devices)
    assert len(devs) == 2
    assert devs[0].serial == "RZ8T12345AB" and devs[0].model == "SM A525F" and not devs[0].is_wifi
    assert devs[1].serial == "192.168.1.45:5555" and devs[1].state == "offline" and devs[1].is_wifi

    bat = parse_battery_output("Current Battery Service state:\n  AC powered: true\n  level: 84\n  status: 2\n  temperature: 315\n")
    assert bat["level"] == 84
    assert bat["status"] == "charging"
    assert bat["is_charging"] is True
    assert bat["temperature_c"] == 31.5
    assert "AC" in bat["plugged"]

    with pytest.raises(ValueError):
        _validate_serial("bad;rm -rf /")
    with pytest.raises(ValueError):
        _validate_host("127.0.0.1 && evil")
    with pytest.raises(ValueError):
        _validate_package("com.bad;id")
    with pytest.raises(ValueError):
        _validate_url("file:///etc/passwd")
    assert _escape_android_input_text("hello world!") == r"hello%sworld\!"


@pytest.mark.asyncio
async def test_controller_actions_and_screencap(tmp_path: Path) -> None:
    ctrl = AndroidADBController(pull_dir=tmp_path)
    png_buf = io.BytesIO()
    Image.new("RGB", (1080, 2400), (10, 25, 45)).save(png_buf, format="PNG")
    png_bytes = png_buf.getvalue()

    async def fake_run(args, *, serial=None, timeout=12.0, binary=False):
        if args == ["devices", "-l"]:
            return 0, "List of devices attached\nTESTDEV device model:Pixel_8\n", ""
        if args[0] == "connect":
            return 0, f"connected to {args[1]}", ""
        if args == ["exec-out", "screencap", "-p"]:
            return 0, png_bytes, ""
        return 0, "Events injected: 1", ""

    with patch.object(ctrl, "_run_adb", side_effect=fake_run):
        assert (await ctrl.connect_wifi("192.168.1.45", 5555))["success"] is True
        assert (await ctrl.tap(500, 1200))["x"] == 500
        assert (await ctrl.swipe(100, 800, 100, 200))["success"] is True
        assert (await ctrl.press_key("home"))["key"] == "KEYCODE_HOME"
        assert (await ctrl.input_text("hi sago", press_enter=True))["length"] == 7
        assert (await ctrl.launch_app("youtube"))["package"] == "com.google.android.youtube"
        assert (await ctrl.open_url("https://seyal.ai"))["url"] == "https://seyal.ai"

        shot = await ctrl.capture_screen_base64(max_height=960)
        assert shot["original_width"] == 1080 and shot["original_height"] == 2400
        assert shot["height"] == 960
        raw_jpg = base64.b64decode(shot["image_base64"])
        assert raw_jpg.startswith(b"\xff\xd8")


def test_android_api_routes_and_permissions(tmp_path: Path) -> None:
    app = FastAPI()
    settings = MagicMock()
    settings.resolved_data_dir = tmp_path
    app.state.settings = settings
    app.include_router(android_routes.router, prefix="/api")

    perm_engine = get_permission_engine(storage_path=tmp_path / "permissions.json")
    perm_engine.set_mode(PermissionScope.DEVICE_CONTROL, "block")

    with TestClient(app) as client:
        st = client.get("/api/android/status")
        assert st.status_code == 200
        assert st.json()["adb_installed"] is True
        assert st.json()["device_permission"]["granted"] is False

        # Blocked permission -> 403
        blocked = client.post("/api/android/tap", json={"x": 10, "y": 20})
        assert blocked.status_code == 403

        # Allow -> executes cleanly
        perm_engine.set_mode(PermissionScope.DEVICE_CONTROL, "allow")
        fake_ctrl = MagicMock()
        fake_ctrl.tap = AsyncMock(return_value={"success": True, "serial": "TEST", "x": 10, "y": 20})
        with patch.object(android_routes, "get_android_adb_controller", return_value=fake_ctrl):
            ok_res = client.post("/api/android/tap", json={"x": 10, "y": 20})
            assert ok_res.status_code == 200
            assert ok_res.json()["success"] is True


def test_android_tools_registered_in_laptop_tools() -> None:
    names = {t.name for t in get_laptop_tools()}
    assert {
        "android_list_devices",
        "android_control_phone",
        "android_capture_phone_screen",
    }.issubset(names)
