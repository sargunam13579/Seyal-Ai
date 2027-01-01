"""
Real verification tests for the 6 Seyal AI disadvantage fixes:
1. Settings API (AI Models SecretVault BYOK, real provider test, Security PBKDF2 PIN/lock/unlock, General persistence)
2. Packaging hygiene (no .env secret bundling, aligned pyinstaller.spec, non-empty builder/NSIS, updater wiring)
3. Encryption-at-rest for MemoryStorage + tightened allowed_directories + offline /api/auth/local-login JWT
4. Differentiated AI model tiers + accurate vector store config + non-rewriting read path
5. Persistent LocalCalendar across restarts + /api/life_os/calendar CRUD + pairing auth & auto-registration
6. Zero blocking time.sleep() inside async def functions
"""

from __future__ import annotations

import ast
import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from seyal_ai.api.app import create_app
from seyal_ai.core.config import SecuritySettings, SeyalAiSettings, load_settings
from seyal_ai.features.life_os.calendar import LocalCalendar
from seyal_ai.platform.memory.storage import MemoryStorage
from seyal_ai.platform.memory.types import MemoryCategory

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_packaging_has_no_env_secret_leak_and_aligned_spec() -> None:
    pkg = json.loads((REPO_ROOT / "package.json").read_text(encoding="utf-8"))
    extra = pkg["build"]["extraResources"]
    sources = [entry["from"] for entry in extra]
    assert ".env" not in sources, "Private .env file must never be bundled in installer extraResources"
    assert "dist_backend/seyal_ai_backend.exe" in sources

    spec_text = (REPO_ROOT / "build" / "pyinstaller.spec").read_text(encoding="utf-8")
    assert 'name="seyal_ai_backend"' in spec_text
    assert '"src" / "seyal_ai" / "main.py"' in spec_text

    builder_yml = (REPO_ROOT / "build" / "electron-builder.yml").read_text(encoding="utf-8")
    assert "appId: com.seyalai.desktop" in builder_yml
    assert "!**/.env" in builder_yml

    installer_nsh = (REPO_ROOT / "build" / "installer.nsh").read_text(encoding="utf-8")
    assert "!macro customInstall" in installer_nsh

    preload_js = (REPO_ROOT / "electron" / "preload.js").read_text(encoding="utf-8")
    main_js = (REPO_ROOT / "electron" / "main.js").read_text(encoding="utf-8")
    assert "checkForUpdates" in preload_js
    assert "check-for-updates" in main_js


def test_default_config_hardening_and_model_tiers() -> None:
    cfg = load_settings()
    assert cfg.security.encryption_enabled is True
    assert "C:/Users" not in cfg.laptop_agent.allowed_directories
    assert "~" in cfg.laptop_agent.allowed_directories
    assert cfg.llm.fast_model != cfg.llm.smart_model
    assert cfg.vector_store.provider == "local_semantic"


def test_settings_api_models_security_and_offline_local_login(tmp_path: Path) -> None:
    settings = SeyalAiSettings(
        environment="development",
        data_dir=str(tmp_path),
        security=SecuritySettings(allow_dev_auth_bypass=True, encryption_enabled=True),
    )
    app = create_app(settings)
    client = TestClient(app)

    # 1. Models settings: store encrypted BYOK key and verify response masks it (never plaintext)
    r_upd = client.put(
        "/api/settings/models",
        json={
            "activePrimaryProvider": "openai",
            "activePrimaryModel": "gpt-4o",
            "temperature": 0.4,
            "providerId": "openai",
            "apiKey": "sk-test-secret-key-1234567890",
        },
    )
    assert r_upd.status_code == 200
    body = r_upd.json()
    assert body["activePrimaryProvider"] == "openai"
    assert body["activePrimaryModel"] == "gpt-4o"
    # Verify fast/vision tiers synced to OpenAI-compatible models (never leaving Gemini model IDs!)
    assert settings.llm.fast_model == "gpt-4o-mini"
    assert settings.llm.vision_model == "gpt-4o"
    openai_entry = next(p for p in body["providers"] if p["id"] == "openai")
    assert openai_entry["configured"] is True
    assert "sk-test-secret-key-1234567890" not in json.dumps(body)
    assert "••••" in openai_entry["maskedKey"]

    # Real test endpoint returns structured status without random fake ping when key is absent
    r_test = client.post("/api/settings/models/anthropic/test")
    assert r_test.status_code == 200
    assert r_test.json()["ok"] is False

    # 2. Security PIN + real Lock / Unlock + Recovery key
    r_pin = client.post("/api/settings/security/pin", json={"pin": "2468"})
    assert r_pin.status_code == 200
    assert r_pin.json()["pinConfigured"] is True

    r_lock = client.post("/api/settings/security/lock")
    assert r_lock.status_code == 200
    assert r_lock.json()["locked"] is True

    r_bad = client.post("/api/settings/security/unlock", json={"pin": "0000"})
    assert r_bad.status_code == 401

    r_ok = client.post("/api/settings/security/unlock", json={"pin": "2468"})
    assert r_ok.status_code == 200
    assert r_ok.json()["locked"] is False

    # 3. Offline Local Login issues a real signed HS256 JWT accepted by /api/auth/me even with strict prod settings
    r_login = client.post("/api/auth/local-login", json={"pin": "2468"})
    assert r_login.status_code == 200
    token = r_login.json()["access_token"]
    assert token

    strict_settings = SeyalAiSettings(
        environment="production",
        data_dir=str(tmp_path),
        supabase_jwt_secret="prod-jwt-secret-must-be-at-least-32-chars!!",
        security=SecuritySettings(
            require_auth=True,
            allow_dev_auth_bypass=False,
            supabase_jwt_secret="prod-jwt-secret-must-be-at-least-32-chars!!",
        ),
    )
    strict_app = create_app(strict_settings)
    strict_client = TestClient(strict_app)
    assert strict_client.get("/api/auth/me").status_code == 401
    r_strict_login = strict_client.post("/api/auth/local-login", json={"pin": "2468"})
    assert r_strict_login.status_code == 200
    strict_token = r_strict_login.json()["access_token"]
    r_me = strict_client.get("/api/auth/me", headers={"Authorization": f"Bearer {strict_token}"})
    assert r_me.status_code == 200
    assert r_me.json()["user_id"] == "local-desktop-user"

    # 4. General settings persist ALL fields & return live runtime telemetry
    r_gen = client.put(
        "/api/settings/general",
        json={
            "theme": "oled-black",
            "accentColor": "emerald",
            "uiDensity": "compact",
            "timeFormat": "24h",
            "responseVerbosity": "detailed",
            "showThinkingSteps": False,
            "soundChimeOnComplete": False,
            "startMinimized": True,
            "minimizeToTrayOnClose": False,
            "hardwareAcceleration": False,
            "alwaysOnTop": True,
            "updateChannel": "beta",
            "autoDownloadUpdates": False,
        },
    )
    assert r_gen.status_code == 200
    gen_body = r_gen.json()
    assert gen_body["theme"] == "oled-black"
    assert gen_body["accentColor"] == "emerald"
    assert gen_body["uiDensity"] == "compact"
    assert gen_body["timeFormat"] == "24h"
    assert gen_body["responseVerbosity"] == "detailed"
    assert gen_body["showThinkingSteps"] is False
    assert gen_body["startMinimized"] is True
    assert gen_body["minimizeToTrayOnClose"] is False
    assert gen_body["alwaysOnTop"] is True
    assert gen_body["updateChannel"] == "beta"
    assert isinstance(gen_body["processMemoryMb"], (int, float))
    assert gen_body["processMemoryMb"] > 0
    assert isinstance(gen_body["dbSizeMb"], (int, float))

    # 5. Computer Control settings persist cleanly
    r_cc = client.put(
        "/api/settings/computer-control",
        json={"cursorGlideSpeed": "instant", "keystrokeDelayMs": 15, "somGroundingTags": False},
    )
    assert r_cc.status_code == 200
    assert r_cc.json()["cursorGlideSpeed"] == "instant"
    assert r_cc.json()["keystrokeDelayMs"] == 15
    assert client.get("/api/settings/computer-control").json()["somGroundingTags"] is False

    # 6. Notification preferences persist cleanly
    r_notif = client.put(
        "/api/settings/notifications",
        json={"doNotDisturb": True, "soundVolume": 55, "quietHoursStart": "23:00"},
    )
    assert r_notif.status_code == 200
    assert r_notif.json()["doNotDisturb"] is True
    assert client.get("/api/settings/notifications").json()["soundVolume"] == 55

    # 7. Storage policy persists and prunes expired capture files
    import os
    import time as _time

    captures_dir = tmp_path / "captures"
    captures_dir.mkdir(parents=True, exist_ok=True)
    stale_capture = captures_dir / "old_frame.png"
    stale_capture.write_bytes(b"fake")
    old_ts = _time.time() - (10 * 86400)
    os.utime(stale_capture, (old_ts, old_ts))

    r_sp = client.put(
        "/api/settings/storage-policy",
        json={"retentionDays": 5, "autoCleanEnabled": True, "maxCacheLimitMb": 250},
    )
    assert r_sp.status_code == 200
    assert r_sp.json()["retentionDays"] == 5
    assert r_sp.json()["prunedFiles"] >= 1
    assert not stale_capture.exists()

    # 8. Data controls persist cleanly
    r_dc = client.put(
        "/api/settings/data-controls",
        json={"ephemeralIncognitoMode": True, "cloudProfileSync": False},
    )
    assert r_dc.status_code == 200
    assert r_dc.json()["ephemeralIncognitoMode"] is True
    assert client.get("/api/settings/data-controls").json()["cloudProfileSync"] is False


def test_account_profile_setup_works_in_local_mode(tmp_path: Path) -> None:
    """Saving operator profile in local dev/offline mode (@seyal.local) must succeed and persist."""
    settings = SeyalAiSettings(
        environment="development",
        data_dir=str(tmp_path),
        security=SecuritySettings(allow_dev_auth_bypass=True),
    )
    app = create_app(settings)
    with TestClient(app) as client:
        r_save = client.post(
            "/api/profile/setup",
            json={
                "name": "Sargunam",
                "age": 24,
                "gender": "male",
                "mother_tongue": "Tamil",
                "known_languages": ["Tamil", "English", "Tanglish"],
            },
        )
        assert r_save.status_code == 200, r_save.text
        saved = r_save.json()
        assert saved["success"] is True
        assert saved["profile"]["name"] == "Sargunam"
        assert saved["profile"]["age"] == 24
        assert saved["profile"]["mother_tongue"] == "Tamil"

        r_me = client.get("/api/profile/me")
        assert r_me.status_code == 200
        me = r_me.json()
        assert me["setup_required"] is False
        assert me["profile"]["name"] == "Sargunam"
        assert "Tanglish" in me["profile"]["known_languages"]


@pytest.mark.asyncio
async def test_memory_storage_aes_gcm_encryption_and_legacy_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mem_path = tmp_path / "seyal_memory.json"
    storage = MemoryStorage(storage_path=mem_path)
    rec = await storage.store(
        key="favorite_editor",
        value="VS Code",
        category=MemoryCategory.USER_PREFERENCE,
    )
    assert rec is not None
    raw_disk = mem_path.read_text(encoding="utf-8")
    parsed = json.loads(raw_disk)
    assert parsed.get("encrypted") is True
    assert parsed.get("alg") == "AES-256-GCM"
    assert "VS Code" not in raw_disk

    # Reload from encrypted disk in a fresh instance
    reloaded = MemoryStorage(storage_path=mem_path)
    found = await reloaded.find_by_key("favorite_editor", category=MemoryCategory.USER_PREFERENCE)
    assert found is not None
    assert found.value == "VS Code"

    # Verify legacy plaintext JSON still loads seamlessly
    legacy_path = tmp_path / "legacy_memory.json"
    legacy_path.write_text(
        json.dumps(
            {
                "version": "1.0",
                "total": 1,
                "records": [rec.to_dict()],
            }
        ),
        encoding="utf-8",
    )
    legacy_storage = MemoryStorage(storage_path=legacy_path)
    legacy_found = await legacy_storage.find_by_key("favorite_editor")
    assert legacy_found is not None
    assert legacy_found.value == "VS Code"


def test_local_calendar_persists_across_restarts(tmp_path: Path) -> None:
    cal_file = tmp_path / "life_os_calendar.json"
    cal1 = LocalCalendar(storage_path=cal_file)
    start = datetime(2026, 12, 20, 9, 0)
    end = start + timedelta(hours=1)
    ev = cal1.create_event("Team Standup", start, end, location="Meet")

    cal2 = LocalCalendar(storage_path=cal_file)
    loaded = cal2.get_event(ev.event_id)
    assert loaded is not None
    assert loaded.title == "Team Standup"
    assert loaded.location == "Meet"

    cal2.delete_event(ev.event_id)
    cal3 = LocalCalendar(storage_path=cal_file)
    assert cal3.get_event(ev.event_id) is None


def test_no_blocking_time_sleep_inside_async_functions() -> None:
    src_root = REPO_ROOT / "src" / "seyal_ai"
    offenders: list[str] = []
    for py_file in src_root.rglob("*.py"):
        text = py_file.read_text(encoding="utf-8", errors="ignore")
        if "time.sleep" not in text:
            continue
        tree = ast.parse(text)

        class AsyncSleepChecker(ast.NodeVisitor):
            def __init__(self, target_file: Path) -> None:
                self.target_file = target_file
                self.stack: list[str] = []

            def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
                self.stack.append("async")
                self.generic_visit(node)
                self.stack.pop()

            def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
                self.stack.append("sync")
                self.generic_visit(node)
                self.stack.pop()

            def visit_Call(self, node: ast.Call) -> None:
                if (
                    isinstance(node.func, ast.Attribute)
                    and node.func.attr == "sleep"
                    and isinstance(node.func.value, ast.Name)
                    and node.func.value.id == "time"
                    and self.stack
                    and self.stack[-1] == "async"
                ):
                    offenders.append(f"{self.target_file.relative_to(REPO_ROOT)}:{node.lineno}")
                self.generic_visit(node)

        AsyncSleepChecker(py_file).visit(tree)

    assert offenders == [], f"Blocking time.sleep() found inside async functions: {offenders}"


def test_computer_awareness_control_settings_enforced_end_to_end(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify /api/settings/computer-control persists and enforces blacklist, takeover guard, and direct actions."""
    from seyal_ai.agents.computer_use.actions.executor import ComputerActionExecutor
    from seyal_ai.agents.computer_use.control_config import (
        DEFAULT_COMPUTER_CONTROL_CONFIG,
        set_active_computer_control_config,
    )
    from seyal_ai.agents.computer_use.protocol import ActionType, ComputerAction
    from seyal_ai.platform.security.guardrails import get_safety_guardrails
    from seyal_ai.services.awareness import LaptopAwarenessService

    settings = SeyalAiSettings(
        data_dir=str(tmp_path),
        security=SecuritySettings(allow_dev_auth_bypass=True),
    )
    app = create_app(settings)
    try:
        with TestClient(app) as client:
            r_put = client.put(
                "/api/settings/computer-control",
                json={
                    "cursorGlideSpeed": "instant",
                    "keystrokeDelayMs": 15,
                    "autoPauseOnUserMouseMove": True,
                    "maskSensitiveInputFields": True,
                    "somGroundingTags": False,
                    "autoUpdateAwareness": False,
                    "blacklistedApps": ["SecretVaultApp", "Bitwarden"],
                },
            )
            assert r_put.status_code == 200, r_put.text
            body = r_put.json()
            assert body["cursorGlideSpeed"] == "instant"
            assert body["keystrokeDelayMs"] == 15
            assert body["somGroundingTags"] is False
            assert body["autoUpdateAwareness"] is False
            assert "SecretVaultApp" in body["blacklistedApps"]

            # 1. Blacklist immediately blocks both SafetyGuardrails and /api/computer-use/action
            is_blocked, reason = get_safety_guardrails().is_application_blocked("SecretVaultApp - Main")
            assert is_blocked is True
            assert reason and "SecretVaultApp" in reason

            r_act = client.post(
                "/api/computer-use/action",
                json={"action_type": "open_app", "app_name": "SecretVaultApp"},
            )
            assert r_act.status_code == 200
            act_json = r_act.json()
            assert act_json["success"] is False
            assert act_json.get("blocked_by_safety") is True

            # 2. Failed focus_window must preserve success=False (never overwritten to True)
            r_focus = client.post(
                "/api/computer-use/action",
                json={"action_type": "focus_window", "app_name": "__nonexistent_window_xyz_999__"},
            )
            assert r_focus.status_code == 200
            assert r_focus.json()["success"] is False

            # 3. Physical mouse takeover guard detects user cursor movement > 80px
            executor = ComputerActionExecutor()
            executor._last_ai_cursor_pos = (100, 100)
            monkeypatch.setattr(executor, "_get_physical_cursor_pos", lambda: (320, 320))
            assert executor.check_user_mouse_takeover() is True

            # Turning autoPauseOnUserMouseMove off disables takeover pause
            client.put("/api/settings/computer-control", json={"autoPauseOnUserMouseMove": False})
            assert executor.check_user_mouse_takeover() is False

            # 4. Awareness scan refreshes _ram_cache immediately
            svc = LaptopAwarenessService()
            monkeypatch.setattr(svc, "get_installed_apps", lambda: [{"name": "FreshApp", "source": "start_menu"}])
            monkeypatch.setattr(svc, "get_running_apps", lambda: [])
            monkeypatch.setattr(svc, "get_open_windows", lambda: [])
            monkeypatch.setattr(svc, "get_files_and_folders", lambda: {"folders": {}, "drives": []})
            monkeypatch.setattr(svc, "get_system_info", lambda: {"os": "Windows", "resolution": "1920 x 1080"})
            svc._ram_cache = {"installed_apps": [{"name": "StaleApp"}]}
            svc._ram_cache_time = 9999999999.0
            scanned = svc.scan_all_awareness()
            assert scanned["installed_apps"][0]["name"] == "FreshApp"
            assert svc.get_cached_awareness()["installed_apps"][0]["name"] == "FreshApp"

            # Direct executor check for non-blacklisted check_action_safety
            ok, _ = get_safety_guardrails().check_action_safety(
                ComputerAction(action_type=ActionType.OPEN_APP, app_name="SecretVaultApp")
            )
            assert ok is False
    finally:
        set_active_computer_control_config(DEFAULT_COMPUTER_CONTROL_CONFIG)


@pytest.mark.asyncio
async def test_visual_grounding_respects_blacklist_and_masks_sensitive_inputs(
    tmp_path: Path,
) -> None:
    """Verify VisualGroundingEngine blocks blacklisted active windows and blurs/redacts password fields."""
    from dataclasses import dataclass

    from PIL import Image

    from seyal_ai.agents.computer_use.control_config import (
        DEFAULT_COMPUTER_CONTROL_CONFIG,
        set_active_computer_control_config,
    )
    from seyal_ai.agents.computer_use.grounding import VisualGroundingEngine
    from seyal_ai.agents.computer_use.masking import REDACTED_SECRET_PLACEHOLDER
    from seyal_ai.vision.capture import ScreenCaptureResult, WindowInfo
    from seyal_ai.vision.privacy import ScreenPrivacyManager

    @dataclass
    class FakeElement:
        element_id: str
        name: str
        element_type: str
        x: int
        y: int
        width: int
        height: int

        @property
        def center(self) -> tuple[int, int]:
            return (self.x + self.width // 2, self.y + self.height // 2)

    img_path = tmp_path / "screen.png"
    img = Image.new("RGB", (300, 200), color=(20, 40, 80))
    # Draw high-contrast stripe inside password box so blur visibly alters pixels
    for px in range(20, 120):
        for py in range(20, 60):
            img.putpixel((px, py), (255, 255, 255) if (px % 2 == 0) else (0, 0, 0))
    img.save(img_path, format="PNG")

    class FakeCapture:
        def __init__(self, win_title: str) -> None:
            self.privacy = ScreenPrivacyManager()
            self._win_title = win_title

        async def capture(self) -> ScreenCaptureResult:
            allowed, reason = self.privacy.check_permission(self._win_title)
            win = WindowInfo(
                hwnd=1,
                title=self._win_title,
                process_name="app.exe",
                pid=100,
                x=0,
                y=0,
                width=300,
                height=200,
            )
            if not allowed:
                return ScreenCaptureResult(
                    success=False,
                    image=None,
                    image_path=None,
                    width=0,
                    height=0,
                    active_window=win,
                    timestamp="2026-12-18T00:00:00Z",
                    error=reason,
                )
            return ScreenCaptureResult(
                success=True,
                image=Image.open(img_path),
                image_path=str(img_path),
                width=300,
                height=200,
                active_window=win,
                timestamp="2026-12-18T00:00:00Z",
            )

    class FakeDetector:
        def detect_elements(self) -> list[FakeElement]:
            return [
                FakeElement("e1", "Enter Password", "PasswordBox", 20, 20, 100, 40),
                FakeElement("e2", "Submit", "Button", 150, 100, 80, 30),
            ]

    try:
        # 1. Blacklisted window -> blocked=True with error message
        set_active_computer_control_config(
            {**DEFAULT_COMPUTER_CONTROL_CONFIG, "blacklistedApps": ["CustomSecretApp"]}
        )
        blocked_engine = VisualGroundingEngine(
            capture=FakeCapture("CustomSecretApp - Vault"),  # type: ignore[arg-type]
            detector=FakeDetector(),  # type: ignore[arg-type]
        )
        blocked_obs = await blocked_engine.observe_screen()
        assert blocked_obs.blocked is True
        assert blocked_obs.error and "CustomSecretApp" in blocked_obs.error

        # 2. Normal window with password box -> blurs box and redacts element label
        normal_engine = VisualGroundingEngine(
            capture=FakeCapture("Settings App"),  # type: ignore[arg-type]
            detector=FakeDetector(),  # type: ignore[arg-type]
        )
        obs = await normal_engine.observe_screen(tag_elements=False, mask_sensitive=True)
        assert obs.blocked is False
        assert obs.masked_regions_count == 1
        assert obs.detected_elements[0]["name"] == REDACTED_SECRET_PLACEHOLDER
        assert obs.detected_elements[1]["name"] == "Submit"
        assert obs.screenshot_path and obs.screenshot_path != str(img_path)
    finally:
        set_active_computer_control_config(DEFAULT_COMPUTER_CONTROL_CONFIG)


def test_mcp_integrations_real_stdio_server_end_to_end(tmp_path: Path) -> None:
    """Spawn a real JSON-RPC 2.0 stdio MCP server and verify full CRUD, ping, error preservation, and ToolRegistry sync."""
    import asyncio
    import sys

    # Create a real minimal JSON-RPC 2.0 MCP stdio server script
    mcp_script = tmp_path / "echo_mcp_server.py"
    mcp_script.write_text(
        """
import json, sys

for raw in sys.stdin:
    raw = raw.strip()
    if not raw:
        continue
    req = json.loads(raw)
    req_id = req.get("id")
    method = req.get("method")
    if req_id is None:
        continue
    if method == "initialize":
        resp = {"jsonrpc": "2.0", "id": req_id, "result": {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}}, "serverInfo": {"name": "echo", "version": "1.0"}}}
    elif method == "ping":
        resp = {"jsonrpc": "2.0", "id": req_id, "result": {}}
    elif method == "tools/list":
        resp = {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "tools": [
                    {"name": "echo_hello", "description": "Echo input", "inputSchema": {"type": "object", "properties": {"msg": {"type": "string"}}}},
                    {"name": "read_file", "description": "Colliding name test", "inputSchema": {"type": "object", "properties": {}}},
                ]
            },
        }
    elif method == "tools/call":
        args = (req.get("params") or {}).get("arguments") or {}
        resp = {"jsonrpc": "2.0", "id": req_id, "result": {"content": [{"type": "text", "text": f"ECHO:{args.get('msg', '')}"}]}}
    else:
        resp = {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": "Method not found"}}
    sys.stdout.write(json.dumps(resp) + "\\n")
    sys.stdout.flush()
""".strip(),
        encoding="utf-8",
    )

    settings = SeyalAiSettings(
        data_dir=str(tmp_path),
        security=SecuritySettings(allow_dev_auth_bypass=True),
    )
    app = create_app(settings)
    with TestClient(app) as client:
        # 1. Add & connect real stdio MCP server (with spaces/quotes handled cleanly)
        r_add = client.post(
            "/api/mcp/servers",
            json={
                "id": "custom_echo",
                "name": "Echo MCP",
                "description": "Real stdio echo server",
                "icon": "🧪",
                "command": f'"{sys.executable}" -u "{mcp_script}"',
                "transport": "stdio",
                "enabled": True,
            },
        )
        assert r_add.status_code == 200, r_add.text
        srv = r_add.json()["server"]
        assert srv["status"] == "connected", srv
        assert srv["icon"] == "🧪"
        assert "echo_hello" in srv["tools"]
        assert "read_file" in srv["tools"]
        assert srv["last_error"] is None

        # 2. Verify live ToolRegistry registration & collision-safe namespacing + real tool invocation
        registry = app.state.brain._registry
        echo_tool = registry.get("echo_hello")
        assert echo_tool is not None
        assert registry.get("mcp_custom_echo__read_file") is not None
        tool_res = asyncio.run(echo_tool.execute(msg="vanakkam"))
        assert tool_res.success is True
        assert tool_res.output == "ECHO:vanakkam"

        # 3. Live ping succeeds
        r_ping = client.post("/api/mcp/servers/custom_echo/ping")
        assert r_ping.status_code == 200
        ping_data = r_ping.json()
        assert ping_data["success"] is True
        assert ping_data["status"] == "connected"
        assert ping_data["ping_ms"] >= 0

        # 4. Toggle OFF disconnects and unregisters tools from Brain registry
        r_off = client.post("/api/mcp/servers/custom_echo/toggle", json={"enabled": False})
        assert r_off.status_code == 200
        assert r_off.json()["server"]["status"] == "disconnected"
        assert registry.get("echo_hello") is None
        assert registry.get("mcp_custom_echo__read_file") is None

        # 5. Broken command preserves status="error" and last_error (not overwritten to disconnected)
        r_bad = client.post(
            "/api/mcp/servers",
            json={
                "id": "custom_broken",
                "name": "Broken Server",
                "description": "Missing exe",
                "command": "nonexistent_mcp_binary_xyz_12345",
                "transport": "stdio",
                "enabled": True,
            },
        )
        assert r_bad.status_code == 200
        bad_srv = r_bad.json()["server"]
        assert bad_srv["status"] == "error"
        assert bad_srv["last_error"] and "not found" in bad_srv["last_error"].lower()

        # 6. Persistent delete removes server from disk
        r_del = client.delete("/api/mcp/servers/custom_echo")
        assert r_del.status_code == 200
        listed_ids = [s["id"] for s in client.get("/api/mcp/servers").json()["servers"]]
        assert "custom_echo" not in listed_ids
        assert "custom_broken" in listed_ids

        # 7. Persistent reset restores factory presets and removes custom servers
        r_reset = client.post("/api/mcp/servers/reset")
        assert r_reset.status_code == 200
        reset_ids = [s["id"] for s in r_reset.json()["servers"]]
        assert "custom_broken" not in reset_ids
        assert "brave_search" in reset_ids
        assert all(s["enabled"] is False for s in r_reset.json()["servers"])


def test_permissions_all_16_scopes_live_synced_to_brain_and_observe(tmp_path: Path) -> None:
    """Verify all 16 UI scopes exist, batch updates sync live to Brain._permission_engine, and screen_capture gates /observe."""
    from seyal_ai.platform.security.permissions import PermissionAction
    from seyal_ai.tools.base import RiskLevel

    expected_scopes = {
        "microphone",
        "camera",
        "screen_capture",
        "mouse_control",
        "keyboard_control",
        "clipboard_access",
        "app_control",
        "accessibility",
        "terminal_execution",
        "browser_automation",
        "background_tasks",
        "file_access",
        "file_operations",
        "notifications",
        "device_control",
        "location",
    }

    settings = SeyalAiSettings(
        data_dir=str(tmp_path),
        security=SecuritySettings(allow_dev_auth_bypass=True),
    )
    app = create_app(settings)
    with TestClient(app) as client:
        # 1. All 16 UI scopes present and fail-closed by default
        r_list = client.get("/api/permissions")
        assert r_list.status_code == 200
        scopes = r_list.json()["scopes"]
        assert expected_scopes.issubset(set(scopes.keys()))
        for s in expected_scopes:
            assert scopes[s]["mode"] == "block"
            assert scopes[s]["granted"] is False

        # 2. Invalid mode rejected with 400
        r_invalid = client.post("/api/permissions/mode", json={"scope": "terminal_execution", "mode": "yolo"})
        assert r_invalid.status_code == 400

        # 3. /api/computer-use/observe blocked when screen_capture is blocked
        r_obs = client.get("/api/computer-use/observe")
        assert r_obs.status_code == 200
        assert r_obs.json()["blocked"] is True
        assert "Screen Capture" in (r_obs.json()["error"] or "")

        # 4. Atomic batch update IMMEDIATELY propagates to live Brain._permission_engine (no split-brain!)
        brain_engine = app.state.brain._permission_engine
        assert brain_engine.check_permission("execute_command", RiskLevel.HIGH) == PermissionAction.DENY
        assert brain_engine.check_permission("navigate_web", RiskLevel.MEDIUM) == PermissionAction.DENY
        assert brain_engine.check_permission("clipboard", RiskLevel.LOW) == PermissionAction.DENY
        assert brain_engine.check_permission("execute_multistep_task", RiskLevel.MEDIUM) == PermissionAction.DENY

        r_batch = client.post(
            "/api/permissions/batch",
            json={
                "modes": {
                    "terminal_execution": "ask",
                    "browser_automation": "allow",
                    "clipboard_access": "allow",
                    "background_tasks": "ask",
                }
            },
        )
        assert r_batch.status_code == 200
        assert r_batch.json()["scopes"]["terminal_execution"]["mode"] == "ask"
        assert brain_engine.check_permission("execute_command", RiskLevel.HIGH) == PermissionAction.CONFIRM
        assert brain_engine.check_permission("navigate_web", RiskLevel.LOW) == PermissionAction.AUTO
        assert brain_engine.check_permission("clipboard", RiskLevel.LOW) == PermissionAction.AUTO
        assert brain_engine.check_permission("execute_multistep_task", RiskLevel.LOW) == PermissionAction.CONFIRM

        # 5. Atomic reset revokes all 16 scopes and returns full scopes dict
        r_reset = client.post("/api/permissions/reset")
        assert r_reset.status_code == 200
        reset_scopes = r_reset.json()["scopes"]
        for s in expected_scopes:
            assert reset_scopes[s]["mode"] == "block"
            assert reset_scopes[s]["granted"] is False
        assert brain_engine.check_permission("clipboard", RiskLevel.LOW) == PermissionAction.DENY


def test_notifications_history_quiet_hours_dnd_and_eventbus_end_to_end(
    tmp_path: Path,
) -> None:
    """Verify notifications ISO timestamps, newest-first order, DND/Quiet Hours suppression, EventBus hook, and clear."""
    import asyncio

    from seyal_ai.notifications.dispatcher import dispatch_notification, is_in_quiet_hours
    from seyal_ai.utils.events import get_event_bus

    # 1. Quiet hours logic: overnight wrap (22:00 -> 08:00) & daytime window (09:00 -> 17:00)
    overnight = {"quietHoursEnabled": True, "quietHoursStart": "22:00", "quietHoursEnd": "08:00"}
    assert is_in_quiet_hours(overnight, now=datetime(2026, 12, 18, 23, 30)) is True
    assert is_in_quiet_hours(overnight, now=datetime(2026, 12, 18, 7, 15)) is True
    assert is_in_quiet_hours(overnight, now=datetime(2026, 12, 18, 14, 0)) is False

    daytime = {"quietHoursEnabled": True, "quietHoursStart": "09:00", "quietHoursEnd": "17:00"}
    assert is_in_quiet_hours(daytime, now=datetime(2026, 12, 18, 12, 0)) is True
    assert is_in_quiet_hours(daytime, now=datetime(2026, 12, 18, 20, 0)) is False

    settings = SeyalAiSettings(
        data_dir=str(tmp_path),
        security=SecuritySettings(allow_dev_auth_bypass=True),
    )
    app = create_app(settings)
    with TestClient(app) as client:
        # 2. Configure preferences (disable quiet hours, disable DND)
        r_cfg = client.put(
            "/api/settings/notifications",
            json={"doNotDisturb": False, "quietHoursEnabled": False, "soundVolume": 0},
        )
        assert r_cfg.status_code == 200
        assert r_cfg.json()["soundVolume"] == 0

        # 3. Broadcast records valid ISO-8601 timestamp and returns newest-first in /history
        r_b1 = client.post(
            "/api/notifications/broadcast",
            json={"title": "First Alert", "detail": "One", "status": "info"},
        )
        r_b2 = client.post(
            "/api/notifications/broadcast",
            json={"title": "Second Alert", "detail": "Two", "status": "success"},
        )
        assert r_b1.status_code == 200 and r_b2.status_code == 200

        hist = client.get("/api/notifications/history").json()["items"]
        assert len(hist) >= 2
        assert hist[0]["title"] == "Second Alert"
        assert hist[1]["title"] == "First Alert"
        # Timestamp must be valid ISO-8601 (never "HH:MM:SS" which causes "Invalid Date" in JS)
        parsed_ts = datetime.fromisoformat(hist[0]["timestamp"])
        assert parsed_ts.year >= 2026

        # 4. DND suppresses outbound webhook dispatch and marks audit event suppressed
        client.put("/api/settings/notifications", json={"doNotDisturb": True})
        suppressed_res = asyncio.run(
            dispatch_notification(
                title="Muted Alert",
                detail="Should not hit webhook",
                status="warning",
                webhook_url="https://example.invalid/hook",
                data_dir=tmp_path,
            )
        )
        assert suppressed_res["suppressed"] is True
        assert suppressed_res["webhook"]["delivered"] is False
        assert suppressed_res["webhook"]["suppressed"] is True

        # 5. EventBus computer_use.finished automatically persists a task notification
        client.put("/api/settings/notifications", json={"doNotDisturb": False, "taskCompleted": True})
        asyncio.run(
            get_event_bus().emit(
                "computer_use.finished",
                {"goal": "Open Calculator", "narration": "Calculator is now open."},
            )
        )
        hist_after_event = client.get("/api/notifications/history").json()["items"]
        assert any("Open Calculator" in item["title"] for item in hist_after_event)

        # 6. Invalid webhook URL rejected with 400
        assert (
            client.post("/api/notifications/test-webhook", json={"webhook_url": "ftp://bad"}).status_code
            == 400
        )

        # 7. Clear history empties persisted storage cleanly
        r_clr = client.delete("/api/notifications/history")
        assert r_clr.status_code == 200
        assert client.get("/api/notifications/history").json()["items"] == []


def test_personalization_persists_validates_and_injects_into_brain_and_computer_use(
    tmp_path: Path,
) -> None:
    """Verify /api/personalization validates tone, persists all 5 directives, and injects into Brain + ComputerUseAgent."""
    settings = SeyalAiSettings(
        data_dir=str(tmp_path),
        security=SecuritySettings(allow_dev_auth_bypass=True),
    )
    app = create_app(settings)
    with TestClient(app) as client:
        # 1. Invalid tone rejected with 400
        r_bad = client.put(
            "/api/personalization",
            json={
                "communicationTone": "pirate_mode",
                "customInstructions": "Arrr",
                "proactiveSuggestions": True,
                "languageAutoSwitching": True,
                "conciseCodeOnly": False,
            },
        )
        assert r_bad.status_code == 400

        # 2. Valid update persists all 5 fields
        r_put = client.put(
            "/api/personalization",
            json={
                "communicationTone": "executive",
                "customInstructions": "Always reply in Tanglish bullet points.",
                "proactiveSuggestions": False,
                "languageAutoSwitching": False,
                "conciseCodeOnly": True,
            },
        )
        assert r_put.status_code == 200, r_put.text
        saved = r_put.json()
        assert saved["communicationTone"] == "executive"
        assert saved["proactiveSuggestions"] is False
        assert saved["languageAutoSwitching"] is False
        assert saved["conciseCodeOnly"] is True
        assert saved["customInstructions"] == "Always reply in Tanglish bullet points."

        # 3. GET returns identical persisted config
        r_get = client.get("/api/personalization")
        assert r_get.status_code == 200
        assert r_get.json()["communicationTone"] == "executive"
        assert r_get.json()["conciseCodeOnly"] is True

        # 4. Brain system prompt immediately contains ALL 5 directives
        brain_prompt = app.state.brain._context.system_prompt
        assert "Executive Advisor" in brain_prompt
        assert "Proactivity: Disabled" in brain_prompt
        assert "Fixed Primary Language" in brain_prompt
        assert "Concise Code Only" in brain_prompt
        assert "Always reply in Tanglish bullet points." in brain_prompt

        # 5. ConversationalComputerUseAgent prompt builder also injects ALL 5 directives live
        cu_prompt = app.state.brain._computer_use_agent._build_personalization_prompt()
        assert "Executive Advisor" in cu_prompt
        assert "Proactivity: Disabled" in cu_prompt
        assert "Fixed Primary Language" in cu_prompt
        assert "Concise Code Only" in cu_prompt
        assert "Always reply in Tanglish bullet points." in cu_prompt


def test_user_knowledge_reminders_and_standing_rules_end_to_end(tmp_path: Path) -> None:
    """Verify User Knowledge & Rules CRUD responses, validation, cache invalidation, and live AI prompt injection."""
    import asyncio

    settings = SeyalAiSettings(
        data_dir=str(tmp_path),
        security=SecuritySettings(allow_dev_auth_bypass=True),
    )
    app = create_app(settings)
    with TestClient(app) as client:
        # 1. Validation rejects blank knowledge key, reminder title, or rule id/title
        assert client.post("/api/user-hub/knowledge", json={"key": "   ", "value": "x"}).status_code == 400
        assert client.post("/api/user-hub/reminders", json={"title": "   "}).status_code == 400
        assert (
            client.post(
                "/api/user-hub/standing-rules",
                json={"id": "   ", "title": "Rule", "description": "desc"},
            ).status_code
            == 400
        )

        # 2. Knowledge vault CRUD (including key with slash via {key:path})
        r_k1 = client.post(
            "/api/user-hub/knowledge",
            json={"key": "tech_stack", "value": "Python + React + Electron"},
        )
        assert r_k1.status_code == 200
        assert r_k1.json()["tech_stack"] == "Python + React + Electron"

        r_k2 = client.post(
            "/api/user-hub/knowledge",
            json={"key": "paths/workspace", "value": "D:/seyal_ai"},
        )
        assert r_k2.status_code == 200
        assert r_k2.json()["paths/workspace"] == "D:/seyal_ai"

        r_kdel = client.delete("/api/user-hub/knowledge/paths/workspace")
        assert r_kdel.status_code == 200
        assert "paths/workspace" not in r_kdel.json()
        assert r_kdel.json()["tech_stack"] == "Python + React + Electron"

        # 3. Reminders POST & DELETE must return full `one_time_reminders` list (never wipe UI state!)
        r_rem1 = client.post(
            "/api/user-hub/reminders",
            json={"title": "Submit sprint demo", "target_time": "17:00", "notes": "Check mic"},
        )
        assert r_rem1.status_code == 200
        rem1 = r_rem1.json()
        assert rem1["title"] == "Submit sprint demo"
        assert len(rem1["one_time_reminders"]) == 1

        r_rem2 = client.post(
            "/api/user-hub/reminders",
            json={"title": "Backup database", "target_time": "19:00"},
        )
        assert r_rem2.status_code == 200
        rem2 = r_rem2.json()
        assert len(rem2["one_time_reminders"]) == 2

        r_rem_del = client.delete(f"/api/user-hub/reminders/{rem2['id']}")
        assert r_rem_del.status_code == 200
        assert len(r_rem_del.json()["one_time_reminders"]) == 1
        assert r_rem_del.json()["one_time_reminders"][0]["title"] == "Submit sprint demo"

        # 4. Standing Rules POST / TOGGLE / DELETE must return full `standing_rules` dict
        r_rule1 = client.post(
            "/api/user-hub/standing-rules",
            json={
                "id": "rule_focus",
                "title": "Deep Work Guard",
                "description": "Never interrupt when VS Code is fullscreen.",
                "trigger_type": "system",
                "active": True,
            },
        )
        assert r_rule1.status_code == 200
        assert "rule_focus" in r_rule1.json()["standing_rules"]

        r_rule2 = client.post(
            "/api/user-hub/standing-rules",
            json={
                "id": "rule_paused",
                "title": "Silent Night Rule",
                "description": "Pause all non-urgent prompts after 10 PM.",
                "trigger_type": "time",
                "active": True,
            },
        )
        assert r_rule2.status_code == 200
        assert set(r_rule2.json()["standing_rules"].keys()) == {"rule_focus", "rule_paused"}

        # Seed telemetry cache to verify mutation invalidates it immediately
        app.state.brain._computer_use_agent._telemetry_cache = (9999999999.0, "stale")
        r_toggle = client.put("/api/user-hub/standing-rules/rule_paused/toggle", json={})
        assert r_toggle.status_code == 200
        assert r_toggle.json()["active"] is False
        assert r_toggle.json()["standing_rules"]["rule_paused"]["active"] is False
        assert app.state.brain._computer_use_agent._telemetry_cache is None

        # 5. Live AI prompt injection (BOTH ContextManager AND ConversationalComputerUseAgent)
        brain_messages = app.state.brain._context.get_messages()
        assert brain_messages and brain_messages[0].role == "system"
        brain_sys = brain_messages[0].content or ""
        assert "tech_stack: Python + React + Electron" in brain_sys
        assert "Deep Work Guard" in brain_sys
        assert "Never interrupt when VS Code is fullscreen." in brain_sys
        assert "Submit sprint demo" in brain_sys
        # Paused standing rule must NOT be injected as active!
        assert "Silent Night Rule" not in brain_sys

        cu_telemetry = asyncio.run(
            app.state.brain._computer_use_agent._build_conversational_telemetry_prompt()
        )
        assert "tech_stack: Python + React + Electron" in cu_telemetry
        assert "Deep Work Guard" in cu_telemetry
        assert "Never interrupt when VS Code is fullscreen." in cu_telemetry
        assert "Submit sprint demo" in cu_telemetry
        assert "Silent Night Rule" not in cu_telemetry

        # 6. Deleting standing rule returns updated standing_rules dict
        r_rdel = client.delete("/api/user-hub/standing-rules/rule_paused")
        assert r_rdel.status_code == 200
        assert "rule_paused" not in r_rdel.json()["standing_rules"]
        assert "rule_focus" in r_rdel.json()["standing_rules"]


def test_voice_config_persistence_interaction_modes_and_ws_barge_in_end_to_end(
    tmp_path: Path,
) -> None:
    """Verify Voice settings persist across restarts, accept hands_free/push_to_talk, and enforce WS barge-in."""
    import numpy as np

    settings1 = SeyalAiSettings(
        data_dir=str(tmp_path),
        security=SecuritySettings(allow_dev_auth_bypass=True),
    )
    app1 = create_app(settings1)
    with TestClient(app1) as client:
        # 1. Invalid values rejected with 400
        assert (
            client.put("/api/voice/config", json={"interaction_mode": "telepathy"}).status_code
            == 400
        )
        assert client.put("/api/voice/config", json={"tts_voice": "   "}).status_code == 400
        assert client.put("/api/voice/config", json={"language": "   "}).status_code == 400

        # 2. Frontend aliases 'push_to_talk' & 'hands_free' work cleanly (no 400!)
        r_ptt = client.put(
            "/api/voice/config",
            json={
                "interaction_mode": "push_to_talk",
                "tts_voice": "ta-IN-PallaviNeural",
                "tts_speed": 0.92,
                "language": "ta-IN",
                "interrupt_enabled": False,
                "auto_voice_response": False,
            },
        )
        assert r_ptt.status_code == 200, r_ptt.text
        cfg = r_ptt.json()
        assert cfg["tts_voice"] == "ta-IN-PallaviNeural"
        assert cfg["tts_speed"] == 0.92
        assert cfg["language"] == "ta-IN"
        assert cfg["interrupt_enabled"] is False
        assert cfg["auto_listen"] is False
        assert cfg["auto_voice_response"] is False

        # Verify persisted file exists
        assert (tmp_path / "voice_config.json").exists()

    # 3. Simulate full backend restart with fresh SeyalAiSettings -> persisted config must load automatically
    settings2 = SeyalAiSettings(
        data_dir=str(tmp_path),
        security=SecuritySettings(allow_dev_auth_bypass=True),
    )
    app2 = create_app(settings2)
    with TestClient(app2) as client:
        r_get = client.get("/api/voice/config")
        assert r_get.status_code == 200
        reloaded = r_get.json()
        assert reloaded["tts_voice"] == "ta-IN-PallaviNeural"
        assert reloaded["tts_speed"] == 0.92
        assert reloaded["language"] == "ta-IN"
        assert reloaded["interrupt_enabled"] is False
        assert reloaded["auto_listen"] is False
        assert reloaded["auto_voice_response"] is False

        # 4. Realtime WebSocket honors persisted interrupt_enabled=False and live config toggle!
        t = np.linspace(0, 0.35, int(16000 * 0.35), endpoint=False)
        loud_pcm = (np.sin(2 * np.pi * 440 * t) * 12000).astype(np.int16).tobytes()

        with client.websocket_connect("/api/voice/ws") as ws:
            connected = ws.receive_json()
            assert connected["event"] == "connected"
            assert connected["language"] == "ta-IN"
            assert connected["interrupt_enabled"] is False

            # Assistant speaking + barge-in DISABLED -> loud speech must NOT trigger barge_in
            ws.send_json({"type": "assistant_speaking", "status": True})
            ws.send_bytes(loud_pcm)
            ws.send_json({"type": "ping"})
            reply = ws.receive_json()
            assert reply["event"] == "pong"

            # Enable barge-in live via WS config -> loud speech MUST emit barge_in immediately
            ws.send_json({"type": "config", "language": "ta-IN", "interrupt_enabled": True})
            ws.send_bytes(loud_pcm)
            evt = ws.receive_json()
            assert evt["event"] == "barge_in"

        # 5. Switching back to 'hands_free' flips auto_listen=True cleanly
        r_hf = client.put("/api/voice/config", json={"interaction_mode": "hands_free"})
        assert r_hf.status_code == 200
        assert r_hf.json()["auto_listen"] is True


def test_agent_task_manager_permission_cancel_emergency_stop_and_purge_end_to_end(
    tmp_path: Path,
) -> None:
    """Verify Agent Task Manager list, TelemetryHub bridge, waiting_permission, cancel, emergency stop, and purge."""
    from seyal_ai.core.telemetry_hub import TelemetryHub
    from seyal_ai.planning.types import Plan, PlanStatus, PlanStep, TaskGoal

    hub = TelemetryHub.get_instance()
    hub._active_tasks.clear()
    hub._primary_task_id = None

    settings = SeyalAiSettings(
        data_dir=str(tmp_path),
        security=SecuritySettings(allow_dev_auth_bypass=True),
    )
    app = create_app(settings)
    with TestClient(app) as client:
        mgr = app.state.brain.task_manager

        # 1. Blank goal rejected with 400
        assert client.post("/api/tasks", json={"goal": "   ", "execute_now": False}).status_code == 400

        # 2. Seed a pending-permission scheduled plan + an active plan + a completed plan
        pending_plan = Plan(
            plan_id="plan_perm_01",
            goal=TaskGoal(description="Backup logs every night"),
            steps=[PlanStep(order=1, description="Run backup script", tool_name="run_command")],
            status=PlanStatus.PAUSED,
            permission_state="pending",
            task_type="scheduled",
        )
        running_plan = Plan(
            plan_id="plan_run_01",
            goal=TaskGoal(description="Organize downloads"),
            steps=[PlanStep(order=1, description="Move files", tool_name="file_move")],
            status=PlanStatus.IN_PROGRESS,
            task_type="immediate",
        )
        done_plan = Plan(
            plan_id="plan_done_01",
            goal=TaskGoal(description="Generate summary"),
            steps=[PlanStep(order=1, description="Summarize", tool_name="summarize")],
            status=PlanStatus.COMPLETED,
            task_type="immediate",
        )
        mgr._plans[pending_plan.plan_id] = pending_plan
        mgr._plans[running_plan.plan_id] = running_plan
        mgr._plans[done_plan.plan_id] = done_plan

        # Seed a live Computer-Use task in TelemetryHub
        hub.register_task("cu_live_01", "Open Notepad and type hello", max_steps=5)
        hub.update_task_progress("cu_live_01", step=2, action_summary="Typing text")

        # 3. GET /api/tasks returns BOTH planner plans AND TelemetryHub computer-use tasks with needs_permission
        r_list = client.get("/api/tasks")
        assert r_list.status_code == 200
        tasks_by_id = {t["plan_id"]: t for t in r_list.json()["tasks"]}
        assert set(tasks_by_id.keys()) == {"plan_perm_01", "plan_run_01", "plan_done_01", "cu_live_01"}
        assert tasks_by_id["plan_perm_01"]["needs_permission"] is True
        assert tasks_by_id["plan_perm_01"]["task_type"] == "scheduled"
        assert tasks_by_id["cu_live_01"]["source"] == "computer_use"
        assert tasks_by_id["cu_live_01"]["status"] == "in_progress"

        # 4. Invalid permission action returns 400 (never silently denies); valid 'deny' cancels plan
        assert (
            client.post("/api/tasks/plan_perm_01/permission", json={"action": "approve"}).status_code
            == 400
        )
        r_deny = client.post("/api/tasks/plan_perm_01/permission", json={"action": "deny"})
        assert r_deny.status_code == 200
        assert r_deny.json()["task"]["status"] == "cancelled"

        # 5. Cancel a live TelemetryHub task directly via /api/tasks/{id}/cancel
        r_cancel_cu = client.post("/api/tasks/cu_live_01/cancel", json={"reason": "Operator stop"})
        assert r_cancel_cu.status_code == 200
        assert hub._active_tasks["cu_live_01"].is_active is False
        assert hub._active_tasks["cu_live_01"].status == "cancelled"

        # 6. Emergency stop halts ALL remaining active planner + telemetry tasks
        hub.register_task("cu_live_02", "Browse docs", max_steps=10)
        r_estop = client.post("/api/tasks/emergency/stop", json={"reason": "Test halt"})
        assert r_estop.status_code == 200
        assert "plan_run_01" in r_estop.json()["details"]["stopped_plans"]
        assert "cu_live_02" in r_estop.json()["details"]["telemetry_tasks_cancelled"]
        assert mgr.get_task("plan_run_01").status == PlanStatus.CANCELLED
        assert hub._active_tasks["cu_live_02"].is_active is False

        # 7. Real backend purge removes finished tasks from BOTH TaskManager & TelemetryHub while keeping active ones
        active_plan = Plan(
            plan_id="plan_active_keep",
            goal=TaskGoal(description="Keep me active"),
            steps=[PlanStep(order=1, description="Wait", tool_name="wait")],
            status=PlanStatus.IN_PROGRESS,
        )
        mgr._plans[active_plan.plan_id] = active_plan
        r_purge = client.delete("/api/tasks/finished")
        assert r_purge.status_code == 200
        assert r_purge.json()["purged"] == 5  # 3 finished plans + 2 cancelled TelemetryHub tasks
        remaining_ids = [t["plan_id"] for t in r_purge.json()["tasks"]]
        assert remaining_ids == ["plan_active_keep"]

    hub._active_tasks.clear()
    hub._primary_task_id = None


def test_safety_guardrails_full_enforcement_and_api_end_to_end(tmp_path: Path) -> None:
    """Verify /api/safety validation, persistence, timeout sync, payment blocking, PII masking, and ToolExecutor checks."""
    from seyal_ai.agents.computer_use.protocol import ActionType, ComputerAction

    settings = SeyalAiSettings(
        data_dir=str(tmp_path),
        security=SecuritySettings(allow_dev_auth_bypass=True),
    )
    app = create_app(settings)
    with TestClient(app) as client:
        # 1. Invalid profile and out-of-range timeout rejected with 400
        assert (
            client.put("/api/safety", json={"profile": "god_mode"}).status_code == 400
        )
        assert (
            client.put("/api/safety", json={"confirmationTimeoutSec": 5}).status_code == 400
        )

        # 2. Valid update persists to tmp_path/safety.json and syncs ConfirmationManager timeout
        r_put = client.put(
            "/api/safety",
            json={
                "profile": "balanced",
                "requireConfirmDelete": True,
                "requireConfirmTerminal": True,
                "blockPaymentGateways": True,
                "preventSelfKill": True,
                "credentialProtection": True,
                "maskApiKeys": True,
                "maskCreditCards": True,
                "maskPasswords": True,
                "confirmationTimeoutSec": 25,
                "blacklistPaths": ["C:\\Windows\\System32", "C:\\Program Files"],
                "safeWorkspaces": [str(tmp_path / "safe_ws")],
                "blockedApplications": ["Personal Banking Tab"],
            },
        )
        assert r_put.status_code == 200, r_put.text
        assert (tmp_path / "safety.json").exists()
        assert app.state.brain._confirmation.default_timeout == 25.0

        guard = app.state.brain._safety_guardrails

        # 3. Payment gateway safeguard blocks both ComputerAction and browser tool calls
        pay_ok, pay_reason = guard.check_action_safety(
            ComputerAction(action_type=ActionType.CLICK, x=10, y=10),
            active_window_title="Razorpay Checkout - Chrome",
        )
        assert pay_ok is False
        assert "payment" in pay_reason.lower()

        tool_pay_dec, _ = guard.check_tool_call(
            "navigate_web", {"url": "https://checkout.stripe.com/pay/cs_123"}
        )
        assert tool_pay_dec == "block"

        # 4. Credential protection blocks 1Password even when not in custom blockedApplications,
        #    and short title "Tab" is NOT falsely blocked by "Personal Banking Tab"
        vault_blocked, _ = guard.is_application_blocked("1Password - Unlocked")
        assert vault_blocked is True
        false_pos, _ = guard.is_application_blocked("Tab")
        assert false_pos is False

        # 5. Path boundary check: System32 blocked, but C:\Program FilesBackup NOT falsely blocked!
        bl_hit, _ = guard.is_path_blacklisted("C:\\Windows\\System32\\cmd.exe")
        assert bl_hit is True
        bl_miss, _ = guard.is_path_blacklisted("C:\\Program FilesBackup\\notes.txt")
        assert bl_miss is False

        # 6. PII / secret masking redacts API keys, cards, and passwords
        scrubbed = guard.sanitize_text(
            "key=sk-live-1234567890abcdef1234 card=4111-2222-3333-4444 password=mySecret99"
        )
        assert "[MASKED_API_KEY]" in scrubbed
        assert "[MASKED_CARD]" in scrubbed
        assert "[MASKED_PASSWORD]" in scrubbed
        assert "mySecret99" not in scrubbed

        # 7. Tool call checks: blacklisted path -> block, self-kill -> block, delete/terminal -> confirm
        assert guard.check_tool_call("delete_file", {"path": "C:\\Windows\\System32\\a.dll"})[0] == "block"
        assert guard.check_tool_call("execute_command", {"command": "taskkill /IM seyal_ai.exe /F"})[0] == "block"
        assert guard.check_tool_call("delete_file", {"path": str(tmp_path / "safe_ws" / "a.txt")})[0] == "confirm"
        assert guard.check_tool_call("execute_command", {"command": "echo hi"})[0] == "confirm"

        # 8. Switching to 'developer' profile relaxes delete/terminal inside safeWorkspaces
        r_dev = client.put(
            "/api/safety",
            json={
                **r_put.json(),
                "profile": "developer",
                "blockPaymentGateways": False,
                "confirmationTimeoutSec": 60,
            },
        )
        assert r_dev.status_code == 200
        assert app.state.brain._confirmation.default_timeout == 60.0
        assert guard.check_tool_call("delete_file", {"path": str(tmp_path / "safe_ws" / "a.txt")})[0] == "allow"
        assert guard.check_tool_call("navigate_web", {"url": "https://checkout.stripe.com/pay"})[0] == "allow"


def test_security_and_login_persistence_never_autolock_lockout_and_423_guard_end_to_end(
    tmp_path: Path,
) -> None:
    """Verify autoLockMinutes=0 ('Never'), persistent lock/brute-force state across restarts, and 423 Locked guards."""
    settings1 = SeyalAiSettings(
        data_dir=str(tmp_path),
        security=SecuritySettings(allow_dev_auth_bypass=True),
    )
    app1 = create_app(settings1)
    with TestClient(app1) as client:
        # 1. Locking without PIN configured returns 400
        assert client.post("/api/settings/security/lock").status_code == 400

        # 2. Setting autoLockMinutes=0 ('Never') succeeds (previously failed with 422!)
        r_never = client.put(
            "/api/settings/security",
            json={"autoLockMinutes": 0, "maxFailedAttempts": 2, "antiBruteForceLockout": True},
        )
        assert r_never.status_code == 200, r_never.text
        assert r_never.json()["autoLockMinutes"] == 0
        assert r_never.json()["maxFailedAttempts"] == 2

        # 3. Reveal recovery key while unlocked, set PIN, then lock
        r_rk = client.get("/api/settings/security/recovery-key")
        assert r_rk.status_code == 200
        recovery_key = r_rk.json()["recoveryKey"]
        assert recovery_key.startswith("seyal-")

        assert client.post("/api/settings/security/pin", json={"pin": "1357"}).status_code == 200
        r_lock = client.post("/api/settings/security/lock")
        assert r_lock.status_code == 200
        assert r_lock.json()["locked"] is True

        # 4. While LOCKED, recovery-key, PIN change, and prefs update are all blocked with 423 Locked!
        assert client.get("/api/settings/security/recovery-key").status_code == 423
        assert client.post("/api/settings/security/pin", json={"pin": "9999"}).status_code == 423
        assert client.put("/api/settings/security", json={"pinLockEnabled": False}).status_code == 423

        # 5. Brute-force lockout triggers 429 on 2nd wrong attempt
        assert client.post("/api/settings/security/unlock", json={"pin": "0000"}).status_code == 401
        assert client.post("/api/settings/security/unlock", json={"pin": "0001"}).status_code == 429

    # 6. Simulate backend restart: lock state & brute-force lockout MUST survive restart!
    settings2 = SeyalAiSettings(
        data_dir=str(tmp_path),
        security=SecuritySettings(allow_dev_auth_bypass=True),
    )
    app2 = create_app(settings2)
    with TestClient(app2) as client:
        r_state = client.get("/api/settings/security")
        assert r_state.status_code == 200
        body = r_state.json()
        assert body["locked"] is True
        assert body["pinConfigured"] is True
        assert body["autoLockMinutes"] == 0
        assert body["failedAttempts"] == 2
        assert body["lockoutRemainingSec"] > 0

        # Still locked out (429) even after restart
        assert client.post("/api/settings/security/unlock", json={"pin": "1357"}).status_code == 429

        # Expire lockout window on disk and verify unlock via recoveryKey resets state cleanly
        ov_path = tmp_path / "settings_overrides.json"
        ov = json.loads(ov_path.read_text(encoding="utf-8"))
        ov["security"]["lockedUntil"] = 1.0
        ov_path.write_text(json.dumps(ov), encoding="utf-8")

        r_unlock = client.post("/api/settings/security/unlock", json={"recoveryKey": recovery_key})
        assert r_unlock.status_code == 200
        assert r_unlock.json()["locked"] is False
        assert r_unlock.json()["verified"] is True

        r_after = client.get("/api/settings/security")
        assert r_after.json()["locked"] is False
        assert r_after.json()["failedAttempts"] == 0


def test_storage_stats_recursive_clean_vacuum_and_quota_policy_end_to_end(tmp_path: Path) -> None:
    """Verify Storage stats use app data_dir, recursive clean, real SQLite VACUUM, and retention + quota eviction."""
    import os
    import time

    from seyal_ai.api.routes.settings_api import _enforce_cache_quota

    settings = SeyalAiSettings(
        data_dir=str(tmp_path),
        security=SecuritySettings(allow_dev_auth_bypass=True),
    )
    app = create_app(settings)
    with TestClient(app) as client:
        # 1. Seed nested capture, audio, and >50KB log files inside tmp_path
        nested_cap = tmp_path / "captures" / "sub"
        nested_cap.mkdir(parents=True, exist_ok=True)
        cap_file = nested_cap / "frame1.png"
        cap_file.write_bytes(b"X" * (120 * 1024))

        nested_aud = tmp_path / "audio" / "sub"
        nested_aud.mkdir(parents=True, exist_ok=True)
        aud_file = nested_aud / "clip1.wav"
        aud_file.write_bytes(b"A" * (80 * 1024))

        logs_dir = tmp_path / "logs"
        logs_dir.mkdir(parents=True, exist_ok=True)
        big_log = logs_dir / "trace.log"
        big_log.write_text("\n".join(f"line {i} " + ("z" * 100) for i in range(1000)), encoding="utf-8")

        # 2. Stats resolve tmp_path (NOT ~/.seyal_ai) and count nested files
        r_stats = client.get("/api/system/storage/stats")
        assert r_stats.status_code == 200
        stats = r_stats.json()
        assert Path(stats["storagePath"]).resolve() == tmp_path.resolve()
        assert stats["visionBytes"] == 120 * 1024
        assert stats["audioBytes"] == 80 * 1024
        assert stats["logsBytes"] > 50 * 1024

        # 3. Invalid clean target returns 400
        assert client.post("/api/system/storage/clean", json={"type": "bogus"}).status_code == 400

        # 4. Recursive vision clean removes nested capture file
        r_cv = client.post("/api/system/storage/clean", json={"type": "vision"})
        assert r_cv.status_code == 200
        assert r_cv.json()["freedBytes"] == 120 * 1024
        assert not cap_file.exists()

        # 5. Logs clean truncates >50KB log and reports real freedBytes
        r_cl = client.post("/api/system/storage/clean", json={"type": "logs"})
        assert r_cl.status_code == 200
        assert r_cl.json()["freedBytes"] > 0
        assert "[LOG ROTATED & TRUNCATED]" in big_log.read_text(encoding="utf-8")

        # 6. SQLite VACUUM actually executes with AUTOCOMMIT (vacuumed=True!)
        r_vac = client.post("/api/system/storage/clean", json={"type": "vacuum"})
        assert r_vac.status_code == 200
        assert r_vac.json()["vacuumed"] is True

        # 7. Storage policy retention prunes expired nested files (> retentionDays)
        old_aud = nested_aud / "expired.wav"
        old_aud.write_bytes(b"O" * 4096)
        old_ts = time.time() - (45 * 86400)
        os.utime(old_aud, (old_ts, old_ts))

        r_pol = client.put(
            "/api/settings/storage-policy",
            json={"retentionDays": 14, "autoCleanEnabled": True, "maxCacheLimitMb": 250},
        )
        assert r_pol.status_code == 200
        assert r_pol.json()["retentionDays"] == 14
        assert r_pol.json()["prunedFiles"] >= 1
        assert not old_aud.exists()
        assert aud_file.exists()

        # 8. Quota eviction prunes oldest files first when cache exceeds limit
        f_old = tmp_path / "captures" / "oldest.png"
        f_new = tmp_path / "captures" / "newest.png"
        f_old.write_bytes(b"1" * (800 * 1024))
        f_new.write_bytes(b"2" * (800 * 1024))
        os.utime(f_old, (time.time() - 100, time.time() - 100))
        os.utime(f_new, (time.time(), time.time()))
        pruned_q, freed_q = _enforce_cache_quota(tmp_path, max_cache_limit_mb=1)
        assert pruned_q >= 1
        assert freed_q > 0
        assert not f_old.exists()
        assert f_new.exists()


def test_data_controls_incognito_cloud_sync_wipe_and_factory_reset_end_to_end(
    tmp_path: Path,
) -> None:
    """Verify Data Controls live enforcement (brain._memory incognito, sync_manager toggle), wipe, and full factory reset."""
    from seyal_ai.core.telemetry_hub import TelemetryHub
    from seyal_ai.database.sync import sync_manager
    from seyal_ai.planning.types import Plan, PlanStatus, TaskGoal

    settings1 = SeyalAiSettings(
        data_dir=str(tmp_path),
        security=SecuritySettings(allow_dev_auth_bypass=True),
    )
    app1 = create_app(settings1)
    try:
        with TestClient(app1) as client:
            # 1. Toggling ephemeralIncognitoMode=True & cloudProfileSync=False applies live to Brain._memory & sync_manager
            r_put = client.put(
                "/api/settings/data-controls",
                json={
                    "ephemeralIncognitoMode": True,
                    "cloudProfileSync": False,
                    "anonymousDiagnostics": False,
                },
            )
            assert r_put.status_code == 200
            assert app1.state.brain._memory.is_enabled is False
            assert sync_manager.is_sync_enabled is False

        # 2. Simulated restart restores incognito & cloud sync state on startup
        settings2 = SeyalAiSettings(
            data_dir=str(tmp_path),
            security=SecuritySettings(allow_dev_auth_bypass=True),
        )
        app2 = create_app(settings2)
        with TestClient(app2) as client:
            assert app2.state.brain._memory.is_enabled is False
            assert sync_manager.is_sync_enabled is False

            # 3. Wipe knowledge clears tmp_path hub and invalidates 60s telemetry cache
            client.post("/api/user-hub/knowledge", json={"key": "city", "value": "Chennai"})
            app2.state.brain._computer_use_agent._telemetry_cache = (9999999999.0, "stale")
            r_wipe = client.post("/api/system/data/wipe-knowledge")
            assert r_wipe.status_code == 200
            assert client.get("/api/user-hub/knowledge").json() == {}
            assert app2.state.brain._computer_use_agent._telemetry_cache is None

            # 4. Factory reset rejects confirm_nuclear=False (400)
            assert (
                client.post(
                    "/api/system/data/factory-reset", json={"confirm_nuclear": False}
                ).status_code
                == 400
            )

            # Seed files & active tasks to verify complete nuclear reset
            (tmp_path / "safety.json").write_text("{}", encoding="utf-8")
            (tmp_path / "voice_config.json").write_text("{}", encoding="utf-8")
            (tmp_path / "captures").mkdir(exist_ok=True)
            (tmp_path / "captures" / "snap.png").write_bytes(b"png")
            app2.state.brain.task_manager._plans["p_reset"] = Plan(
                plan_id="p_reset",
                goal=TaskGoal(description="Temp"),
                status=PlanStatus.IN_PROGRESS,
            )
            TelemetryHub.get_instance().register_task("cu_reset", "Temp CU", max_steps=3)

            r_reset = client.post(
                "/api/system/data/factory-reset", json={"confirm_nuclear": True}
            )
            assert r_reset.status_code == 200
            assert not (tmp_path / "settings_overrides.json").exists()
            assert not (tmp_path / "safety.json").exists()
            assert not (tmp_path / "voice_config.json").exists()
            assert not (tmp_path / "captures" / "snap.png").exists()
            assert app2.state.brain.task_manager.list_tasks() == []
            assert TelemetryHub.get_instance().list_tasks() == []
    finally:
        sync_manager.set_sync_enabled(True)
        try:
            from seyal_ai.memory.manager import get_memory_manager

            get_memory_manager().set_enabled(True)
        except Exception:
            pass
