"""
Seyal AI Permission Engine & Permission Scope Subsystem.

Checks whether tool actions and hardware capabilities are allowed based on
risk level and user-configured permission scopes.
Enables users to view, grant, and revoke permissions at any time.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass, field
from enum import StrEnum
from pathlib import Path

from seyal_ai.core.config import SeyalAiSettings, get_settings
from seyal_ai.tools.base import RiskLevel
from seyal_ai.utils.logging import get_logger

log = get_logger("security.permissions")


class PermissionScope(StrEnum):
    """Explicit capability scopes that can be granted or revoked."""

    MICROPHONE = "microphone"
    CAMERA = "camera"
    SCREEN_CAPTURE = "screen_capture"
    FILE_ACCESS = "file_access"
    NOTIFICATIONS = "notifications"
    ACCESSIBILITY = "accessibility"
    DEVICE_CONTROL = "device_control"
    MOUSE_CONTROL = "mouse_control"
    KEYBOARD_CONTROL = "keyboard_control"
    CLIPBOARD_ACCESS = "clipboard_access"
    APP_CONTROL = "app_control"
    FILE_OPERATIONS = "file_operations"
    TERMINAL_EXECUTION = "terminal_execution"
    BROWSER_AUTOMATION = "browser_automation"
    BACKGROUND_TASKS = "background_tasks"
    LOCATION = "location"


class PermissionAction:
    """Possible permission actions."""

    AUTO = "auto"  # Execute without asking
    CONFIRM = "confirm"  # Ask user for confirmation
    DENY = "deny"  # Block the action


@dataclass
class ScopeStatus:
    """Status metadata for an individual permission scope."""

    scope: str
    granted: bool
    description: str
    mode: str = "allow"  # "allow" (Always Allow), "ask" (Ask Before Use), "block" (Blocked)
    granted_at: float | None = None
    updated_at: float = field(default_factory=time.time)
    last_accessed_at: float | None = None
    last_accessed_by: str | None = None
    metadata: dict[str, str] = field(default_factory=dict)


# Default descriptions for each capability scope
_DEFAULT_SCOPE_DESCRIPTIONS: dict[PermissionScope, str] = {
    PermissionScope.MICROPHONE: "Access microphone for voice recording and continuous speech recognition.",
    PermissionScope.CAMERA: "Access webcam and camera devices for visual processing and OCR.",
    PermissionScope.SCREEN_CAPTURE: "Capture desktop and application screen for multimodal vision analysis.",
    PermissionScope.FILE_ACCESS: "Read, write, convert, and manage local filesystem files and directories.",
    PermissionScope.NOTIFICATIONS: "Display system notifications and alert banners to the user.",
    PermissionScope.ACCESSIBILITY: "Automate keyboard/mouse inputs, inspect UI trees, and manage hands-free mode.",
    PermissionScope.DEVICE_CONTROL: "Control connected Android phones, launch applications, and send cross-device files.",
    PermissionScope.MOUSE_CONTROL: "Autonomous mouse control: Move cursor, click, double click, right click, and drag.",
    PermissionScope.KEYBOARD_CONTROL: "Autonomous keyboard control: Type text, execute key shortcuts, and paste clipboard.",
    PermissionScope.CLIPBOARD_ACCESS: "Read copied text and write/paste content using the system clipboard.",
    PermissionScope.APP_CONTROL: "Autonomous application control: Launch desktop programs, switch active windows, and close apps.",
    PermissionScope.FILE_OPERATIONS: "Autonomous file operations: Search directories, inspect folder contents, and manage files.",
    PermissionScope.TERMINAL_EXECUTION: "Execute PowerShell, Command Prompt, and shell commands directly on the host machine.",
    PermissionScope.BROWSER_AUTOMATION: "Launch browser instances, navigate websites, click/fill web forms, and read web pages.",
    PermissionScope.BACKGROUND_TASKS: "Execute scheduled workflows and multi-step autonomous background tasks.",
    PermissionScope.LOCATION: "Access device approximate location, timezone, and geolocation for regional context.",
}

# Tool to Scope mapping
_TOOL_SCOPE_MAP: dict[str, PermissionScope] = {
    "voice_record": PermissionScope.MICROPHONE,
    "speech_to_text": PermissionScope.MICROPHONE,
    "capture_camera": PermissionScope.CAMERA,
    "take_photo": PermissionScope.CAMERA,
    "screen_capture": PermissionScope.SCREEN_CAPTURE,
    "screen_ocr": PermissionScope.SCREEN_CAPTURE,
    "screenshot": PermissionScope.SCREEN_CAPTURE,
    "describe_screen": PermissionScope.SCREEN_CAPTURE,
    "read_screen_text": PermissionScope.SCREEN_CAPTURE,
    "locate_ui_element": PermissionScope.SCREEN_CAPTURE,
    "find_files": PermissionScope.FILE_ACCESS,
    "search_files": PermissionScope.FILE_ACCESS,
    "read_file": PermissionScope.FILE_ACCESS,
    "write_file": PermissionScope.FILE_ACCESS,
    "create_file": PermissionScope.FILE_ACCESS,
    "edit_file": PermissionScope.FILE_ACCESS,
    "copy_file": PermissionScope.FILE_ACCESS,
    "compress_files": PermissionScope.FILE_ACCESS,
    "extract_archive": PermissionScope.FILE_ACCESS,
    "convert_document": PermissionScope.FILE_ACCESS,
    "rename_file": PermissionScope.FILE_ACCESS,
    "move_file": PermissionScope.FILE_OPERATIONS,
    "create_folder": PermissionScope.FILE_OPERATIONS,
    "send_notification": PermissionScope.NOTIFICATIONS,
    "click_element": PermissionScope.ACCESSIBILITY,
    "click_ui_element": PermissionScope.ACCESSIBILITY,
    "type_text": PermissionScope.ACCESSIBILITY,
    "type_into_element": PermissionScope.ACCESSIBILITY,
    "press_hotkey": PermissionScope.ACCESSIBILITY,
    "interact_desktop_app": PermissionScope.ACCESSIBILITY,
    "scroll_desktop_app": PermissionScope.ACCESSIBILITY,
    "execute_command": PermissionScope.TERMINAL_EXECUTION,
    "terminal_execute": PermissionScope.TERMINAL_EXECUTION,
    "clipboard": PermissionScope.CLIPBOARD_ACCESS,
    "open_browser": PermissionScope.BROWSER_AUTOMATION,
    "navigate_web": PermissionScope.BROWSER_AUTOMATION,
    "web_search_browser": PermissionScope.BROWSER_AUTOMATION,
    "click_web_element": PermissionScope.BROWSER_AUTOMATION,
    "type_web_element": PermissionScope.BROWSER_AUTOMATION,
    "scroll_web": PermissionScope.BROWSER_AUTOMATION,
    "read_web_page": PermissionScope.BROWSER_AUTOMATION,
    "manage_web_tabs": PermissionScope.BROWSER_AUTOMATION,
    "download_web_file": PermissionScope.BROWSER_AUTOMATION,
    "fill_web_form": PermissionScope.BROWSER_AUTOMATION,
    "execute_multistep_task": PermissionScope.BACKGROUND_TASKS,
    "mouse_click": PermissionScope.MOUSE_CONTROL,
    "mouse_move": PermissionScope.MOUSE_CONTROL,
    "mouse_drag": PermissionScope.MOUSE_CONTROL,
    "mouse_scroll": PermissionScope.MOUSE_CONTROL,
    "key_press": PermissionScope.KEYBOARD_CONTROL,
    "hotkey": PermissionScope.KEYBOARD_CONTROL,
    "open_app": PermissionScope.APP_CONTROL,
    "open_application": PermissionScope.APP_CONTROL,
    "focus_window": PermissionScope.APP_CONTROL,
    "switch_application": PermissionScope.APP_CONTROL,
    "window_state": PermissionScope.APP_CONTROL,
    "close_app": PermissionScope.APP_CONTROL,
    "close_application": PermissionScope.APP_CONTROL,
    "close_window": PermissionScope.APP_CONTROL,
    "launch_app": PermissionScope.APP_CONTROL,
    "delete_file": PermissionScope.FILE_OPERATIONS,
    "delete_path": PermissionScope.FILE_OPERATIONS,
    "android_adb": PermissionScope.DEVICE_CONTROL,
    "transfer_file": PermissionScope.DEVICE_CONTROL,
    "transfer_file_cross_device": PermissionScope.DEVICE_CONTROL,
    "cross_device_command": PermissionScope.DEVICE_CONTROL,
    "handoff_task": PermissionScope.DEVICE_CONTROL,
    "manage_device_access": PermissionScope.DEVICE_CONTROL,
}


class PermissionScopeManager:
    """
    Manages and persists granular permission scopes for Seyal AI.
    Enables checking, granting, and revoking permissions dynamically.
    """

    def __init__(self, storage_path: str | Path | None = None) -> None:
        if storage_path is None:
            home = Path.home()
            self.storage_path = home / ".seyal_ai" / "permissions.json"
        else:
            self.storage_path = Path(storage_path)
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        self._scopes: dict[str, ScopeStatus] = {}
        self._last_file_mtime: float = 0.0
        self._initialize_scopes()
        self._load()

    def _initialize_scopes(self) -> None:
        """Initialize all default scopes with OFF (block) status by default before user explicitly allows."""
        for scope in PermissionScope:
            self._scopes[scope.value] = ScopeStatus(
                scope=scope.value,
                granted=False,  # Default to OFF until user explicitly allows
                mode="block",
                description=_DEFAULT_SCOPE_DESCRIPTIONS.get(scope, f"Capability scope: {scope.value}"),
                granted_at=None,
            )

    def _load(self) -> None:
        if not self.storage_path.exists():
            self._save()
            return
        try:
            raw = self.storage_path.read_text(encoding="utf-8")
            if not raw.strip():
                return
            data = json.loads(raw)
            for item in data.get("scopes", []):
                scope_name = item.get("scope")
                if not scope_name:
                    continue
                granted = item.get("granted", False)
                mode = item.get("mode", "allow" if granted else "block")
                s = ScopeStatus(
                    scope=scope_name,
                    granted=granted,
                    description=item.get("description", ""),
                    mode=mode,
                    granted_at=item.get("granted_at"),
                    updated_at=item.get("updated_at", time.time()),
                    last_accessed_at=item.get("last_accessed_at"),
                    last_accessed_by=item.get("last_accessed_by"),
                    metadata=item.get("metadata", {}),
                )
                self._scopes[s.scope] = s

            # Ensure all PermissionScope values (e.g. LOCATION) are present
            for scope in PermissionScope:
                if scope.value not in self._scopes:
                    desc = _DEFAULT_SCOPE_DESCRIPTIONS.get(scope, f"Capability scope: {scope.value}")
                    self._scopes[scope.value] = ScopeStatus(
                        scope=scope.value,
                        granted=False,
                        mode="block",
                        description=desc,
                        granted_at=None,
                    )
            try:
                self._last_file_mtime = self.storage_path.stat().st_mtime
            except OSError:
                pass
        except Exception as e:
            log.warning("Could not load permissions from disk: %s", e)

    def _sync_if_modified_on_disk(self) -> None:
        """Reload permissions from disk if another manager updated the file."""
        try:
            if self.storage_path.exists():
                mtime = self.storage_path.stat().st_mtime
                if mtime != self._last_file_mtime:
                    self._load()
        except OSError:
            pass

    def _save(self) -> None:
        try:
            payload = {
                "version": "1.0",
                "updated_at": time.time(),
                "scopes": [asdict(s) for s in self._scopes.values()],
            }
            self.storage_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            if os.name != "nt":
                os.chmod(self.storage_path, 0o600)
            try:
                self._last_file_mtime = self.storage_path.stat().st_mtime
            except OSError:
                pass
        except Exception as e:
            log.error("Failed to save permissions: %s", e)

    def is_scope_granted(self, scope: PermissionScope | str) -> bool:
        """Check if a capability scope is currently granted."""
        self._sync_if_modified_on_disk()
        scope_str = scope.value if isinstance(scope, PermissionScope) else scope
        status = self._scopes.get(scope_str)
        if status is None:
            return False
        return status.granted

    def get_scope_status(self, scope: PermissionScope | str) -> ScopeStatus | None:
        """Get the ScopeStatus object for a capability scope."""
        self._sync_if_modified_on_disk()
        scope_str = scope.value if isinstance(scope, PermissionScope) else scope
        return self._scopes.get(scope_str)

    def _resolve_tool_scope(self, tool_name: str) -> PermissionScope | None:
        """Resolve the capability scope governing *tool_name*, if any."""
        scope = _TOOL_SCOPE_MAP.get(tool_name)
        if scope is not None:
            return scope

        t_lower = tool_name.lower()
        if any(v in t_lower for v in ("cmd", "exec", "terminal", "shell", "powershell", "bash")):
            return PermissionScope.TERMINAL_EXECUTION
        if any(v in t_lower for v in ("browser", "web_form", "web_element", "web_page", "web_tabs")):
            return PermissionScope.BROWSER_AUTOMATION
        if "clipboard" in t_lower:
            return PermissionScope.CLIPBOARD_ACCESS
        if any(v in t_lower for v in ("write", "delete", "remove", "drop", "overwrite", "modify", "rm")):
            return PermissionScope.FILE_OPERATIONS
        if any(v in t_lower for v in ("click", "type", "mouse", "keyboard", "hotkey", "press")):
            return PermissionScope.ACCESSIBILITY
        return None

    def is_tool_allowed(self, tool_name: str) -> bool:
        """Check if a tool's required capability scope is granted."""
        self._sync_if_modified_on_disk()
        scope = self._resolve_tool_scope(tool_name)
        if scope is not None:
            return self.is_scope_granted(scope)
        # Benign read-only or unprivileged queries are allowed
        return True

    def get_tool_mode(self, tool_name: str) -> str:
        """Return the effective permission mode ('allow', 'ask', or 'block') for *tool_name*."""
        self._sync_if_modified_on_disk()
        scope = self._resolve_tool_scope(tool_name)
        if scope is None:
            return "allow"
        status = self._scopes.get(scope.value)
        if status is None or not status.granted:
            return "block"
        return status.mode

    def _apply_mode_in_memory(self, scope_str: str, mode: str) -> None:
        if mode not in ("allow", "ask", "block"):
            raise ValueError(f"Invalid permission mode '{mode}'. Must be 'allow', 'ask', or 'block'.")
        is_granted = mode != "block"
        if scope_str in self._scopes:
            self._scopes[scope_str].mode = mode
            self._scopes[scope_str].granted = is_granted
            self._scopes[scope_str].updated_at = time.time()
            if is_granted and not self._scopes[scope_str].granted_at:
                self._scopes[scope_str].granted_at = time.time()
        else:
            try:
                scope_enum = PermissionScope(scope_str)
                desc = _DEFAULT_SCOPE_DESCRIPTIONS.get(scope_enum, f"Capability scope: {scope_str}")
            except (ValueError, KeyError):
                desc = f"Capability scope: {scope_str}"

            self._scopes[scope_str] = ScopeStatus(
                scope=scope_str,
                granted=is_granted,
                mode=mode,
                description=desc,
                granted_at=time.time() if is_granted else None,
            )

    def set_mode(self, scope: PermissionScope | str, mode: str) -> None:
        """Set 3-way mode for a scope: 'allow', 'ask', 'block'."""
        scope_str = scope.value if isinstance(scope, PermissionScope) else scope
        normalized_mode = mode if mode in ("allow", "ask", "block") else "allow"
        self._apply_mode_in_memory(scope_str, normalized_mode)
        self._save()
        log.info("Set permission scope '%s' mode to '%s'", scope_str, normalized_mode)

    def set_modes_batch(self, modes: dict[str, str]) -> dict[str, ScopeStatus]:
        """Atomically update multiple permission scopes in a single disk write."""
        for scope_str, mode in modes.items():
            self._apply_mode_in_memory(scope_str, mode)
        self._save()
        log.info("Batch updated %d permission scopes", len(modes))
        return self.list_scopes()

    def record_access(self, scope: PermissionScope | str, accessor: str = "System Action") -> None:
        """Record when a scope capability was accessed by a tool or component."""
        scope_str = scope.value if isinstance(scope, PermissionScope) else scope
        if scope_str in self._scopes:
            self._scopes[scope_str].last_accessed_at = time.time()
            self._scopes[scope_str].last_accessed_by = accessor
            self._save()

    def grant_scope(self, scope: PermissionScope | str) -> None:
        """Grant a capability scope."""
        self.set_mode(scope, "allow")
        log.info("Granted permission scope: %s", scope)

    def revoke_scope(self, scope: PermissionScope | str) -> None:
        """Revoke a capability scope."""
        self.set_mode(scope, "block")
        log.warning("Revoked permission scope: %s", scope)

    def list_scopes(self) -> dict[str, ScopeStatus]:
        """List all permission scopes and their current status."""
        self._sync_if_modified_on_disk()
        return dict(self._scopes)

    def reset_defaults(self) -> None:
        """Reset all capability scopes to default blocked state (fail-closed)."""
        self._initialize_scopes()
        self._save()

    def apply_profile_defaults(self, profile: str) -> dict[str, str]:
        """Apply preset scope modes for 'zero_trust', 'paranoid', 'balanced', 'developer', or 'autonomous'."""
        normalized = profile.lower().strip()
        presets: dict[str, dict[PermissionScope, str]] = {
            "zero_trust": dict.fromkeys(PermissionScope, "block"),
            "paranoid": dict.fromkeys(PermissionScope, "ask"),
            "balanced": {
                **dict.fromkeys(PermissionScope, "block"),
                PermissionScope.FILE_ACCESS: "ask",
                PermissionScope.NOTIFICATIONS: "allow",
                PermissionScope.APP_CONTROL: "ask",
            },
            "developer": {
                **dict.fromkeys(PermissionScope, "ask"),
                PermissionScope.FILE_ACCESS: "allow",
                PermissionScope.FILE_OPERATIONS: "allow",
                PermissionScope.APP_CONTROL: "allow",
                PermissionScope.NOTIFICATIONS: "allow",
                PermissionScope.DEVICE_CONTROL: "allow",
                PermissionScope.TERMINAL_EXECUTION: "ask",
                PermissionScope.CAMERA: "block",
            },
            "autonomous": dict.fromkeys(PermissionScope, "allow"),
        }
        chosen = presets.get(normalized, presets["balanced"])
        self.set_modes_batch({scope.value: mode for scope, mode in chosen.items()})
        return {scope.value: mode for scope, mode in chosen.items()}


class PermissionEngine:
    """
    Checks whether a tool action is allowed.

    Uses the risk-based permission model from the configuration, with
    optional per-tool overrides from the database, combined with scope validation.
    """

    def __init__(
        self,
        settings: SeyalAiSettings | None = None,
        scope_manager: PermissionScopeManager | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._scope_manager = scope_manager or PermissionScopeManager()

    @property
    def scope_manager(self) -> PermissionScopeManager:
        return self._scope_manager

    def check_permission(
        self,
        tool_name: str,
        risk_level: RiskLevel,
        custom_rules: dict[str, str] | None = None,
    ) -> str:
        """
        Check the permission for a tool action.
        """
        # 1. Check if the capability scope for this tool is blocked or requires prompt
        tool_mode = self._scope_manager.get_tool_mode(tool_name)
        if tool_mode == "block":
            log.warning("Tool %s blocked due to revoked capability scope", tool_name)
            return PermissionAction.DENY
        if tool_mode == "ask":
            log.info("Tool %s requires confirmation due to 'ask' capability scope mode", tool_name)
            return PermissionAction.CONFIRM

        # 2. Check custom rules first (per-tool overrides)
        if custom_rules and tool_name in custom_rules:
            action = custom_rules[tool_name]
            log.debug("Custom rule for %s: %s", tool_name, action)
            return action

        # 3. Fall back to risk-level-based defaults
        perm_cfg = self._settings.security.permissions
        risk_map = {
            RiskLevel.LOW: perm_cfg.low_risk,
            RiskLevel.MEDIUM: perm_cfg.medium_risk,
            RiskLevel.HIGH: perm_cfg.high_risk,
            RiskLevel.CRITICAL: perm_cfg.critical_risk,
        }

        action = risk_map.get(risk_level, PermissionAction.CONFIRM)
        log.debug(
            "Permission check: tool=%s, risk=%s → %s",
            tool_name,
            risk_level.value,
            action,
        )
        return action

    def is_allowed(self, tool_name: str, risk_level: RiskLevel) -> bool:
        """Quick check: is this tool auto-approved?"""
        return self.check_permission(tool_name, risk_level) != PermissionAction.DENY

    def requires_confirmation(self, tool_name: str, risk_level: RiskLevel) -> bool:
        """Check if this tool needs user confirmation."""
        return self.check_permission(tool_name, risk_level) == PermissionAction.CONFIRM

    def get_scope_status(self, scope: PermissionScope | str) -> ScopeStatus | None:
        return self._scope_manager.get_scope_status(scope)

    def is_scope_granted(self, scope: PermissionScope | str) -> bool:
        return self._scope_manager.is_scope_granted(scope)

    def set_mode(self, scope: PermissionScope | str, mode: str) -> None:
        self._scope_manager.set_mode(scope, mode)

    def grant_scope(self, scope: PermissionScope | str) -> None:
        self._scope_manager.grant_scope(scope)

    def revoke_scope(self, scope: PermissionScope | str) -> None:
        self._scope_manager.revoke_scope(scope)

    def record_access(self, scope: PermissionScope | str, accessor: str = "System Action") -> None:
        self._scope_manager.record_access(scope, accessor)

    def record_tool_access(self, tool_name: str, accessor: str | None = None) -> None:
        """Record access timestamp on the scope governing *tool_name*, if any."""
        scope = self._scope_manager._resolve_tool_scope(tool_name)
        if scope is not None:
            self._scope_manager.record_access(scope, accessor=accessor or tool_name)


_permission_engine_instance: PermissionEngine | None = None
_permission_engines_by_path: dict[Path, PermissionEngine] = {}


def get_permission_engine(storage_path: Path | str | None = None) -> PermissionEngine:
    """Get the singleton PermissionEngine instance for *storage_path* (or default ~/.seyal_ai/permissions.json)."""
    global _permission_engine_instance
    target_path = (
        Path(storage_path).resolve()
        if storage_path is not None
        else (Path.home() / ".seyal_ai" / "permissions.json").resolve()
    )
    engine = _permission_engines_by_path.get(target_path)
    if engine is None:
        engine = PermissionEngine(scope_manager=PermissionScopeManager(storage_path=target_path))
        _permission_engines_by_path[target_path] = engine
    if storage_path is None:
        _permission_engine_instance = engine
    return engine
