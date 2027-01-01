"""
Seyal AI Security Guardrails & Safety Policy Enforcer.

Enforces system boundaries, protected application boundaries (e.g. Bitwarden, 1Password, Banking),
blacklisted directories (e.g. System32), and self-preservation policies.
Persists settings to disk (~/.seyal_ai/safety.json).
"""

from __future__ import annotations

import json
import os
import platform
import re
import secrets
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

if TYPE_CHECKING:
    from seyal_ai.agents.computer_use.protocol import ComputerAction

from seyal_ai.utils.logging import get_logger

log = get_logger("security.guardrails")

VALID_SAFETY_PROFILES = frozenset({"zero_trust", "balanced", "developer"})

_CREDENTIAL_VAULT_PATTERNS = (
    "bitwarden",
    "1password",
    "keepass",
    "lastpass",
    "dashlane",
    "enpass",
    "credential manager",
    "windows security",
    "keychain",
)

_PAYMENT_GATEWAY_PATTERNS = (
    re.compile(r"(?i)\b(?:razorpay|stripe|paypal|payu|cashfree|paytm\s+payment|phonepe|gpay|google\s+pay|upi\s+pay|netbanking|internet\s+banking)\b"),
    re.compile(r"(?i)\b(?:checkout|payment\s+gateway|billing\s+info|card\s+number|cvv|enter\s+otp|verify\s+otp|3d\s+secure|bank\s+login)\b"),
)

_API_KEY_PATTERNS = (
    re.compile(r"\b(?:sk|pk|rk)-(?:proj-|live-|test-)?[A-Za-z0-9_\-]{16,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_\-]{20,}\b"),
    re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bBearer\s+[A-Za-z0-9\-._~+/]+=*\b"),
    re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\b"),
)

_CREDIT_CARD_PATTERN = re.compile(r"\b(?:\d[ -]?){13,19}\b")
_PASSWORD_ASSIGN_PATTERN = re.compile(
    r"(?i)(\b(?:password|passwd|pwd|passphrase|secret_key|api_secret)\s*[:=]\s*)(['\"]?)([^\s'\",;}{]+)\2"
)

_DELETE_TOOL_HINTS = ("delete", "remove", "unlink", "rmdir", "erase", "wipe", "purge")
_TERMINAL_TOOL_HINTS = ("execute_command", "run_command", "shell", "terminal", "bash", "powershell", "cmd")
_BROWSER_TOOL_HINTS = ("navigate", "open_url", "browse", "goto", "fetch_url")
_PATH_PARAM_KEYS = (
    "path",
    "file_path",
    "filepath",
    "target_path",
    "source",
    "src",
    "destination",
    "dst",
    "dest",
    "directory",
    "dir",
    "folder",
    "cwd",
)


class SafetySettings(BaseModel):
    """Configuration for system guardrails and sensitive boundaries."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    profile: str = Field(
        default="balanced",
        description="Active safety profile: 'zero_trust', 'balanced', 'developer'",
    )
    require_confirm_delete: bool = Field(
        default=True,
        description="Whether file or directory deletion requires confirmation.",
    )
    require_confirm_terminal: bool = Field(
        default=True,
        description="Whether running modifying terminal commands requires confirmation.",
    )
    block_payment_gateways: bool = Field(
        default=True,
        description="Whether payment portals and checkout windows are blocked.",
    )
    prevent_self_kill: bool = Field(
        default=True,
        description="Whether closing or killing Seyal AI processes is blocked.",
    )
    credential_protection: bool = Field(
        default=True,
        description="Whether password managers and credential vaults are blocked.",
    )
    mask_api_keys: bool = Field(
        default=True,
        description="Whether API keys are masked in logs and telemetry.",
    )
    mask_credit_cards: bool = Field(
        default=True,
        description="Whether credit card patterns are masked.",
    )
    mask_passwords: bool = Field(
        default=True,
        description="Whether password strings are masked.",
    )
    confirmation_timeout_sec: int = Field(
        default=30,
        description="Timeout for user confirmation prompts in seconds.",
    )
    blacklist_paths: list[str] = Field(
        default_factory=lambda: [
            "C:\\Windows\\System32",
            "C:\\Program Files",
            "C:\\Windows\\SysWOW64",
        ],
        description="Filesystem paths protected from modification or access.",
    )
    safe_workspaces: list[str] = Field(
        default_factory=lambda: [
            str(Path.home() / "Documents"),
            str(Path.home() / "Desktop"),
            str(Path.home() / "Downloads"),
        ],
        description="Designated unrestricted workspaces for project development.",
    )
    blocked_applications: list[str] = Field(
        default_factory=lambda: [
            "Bitwarden",
            "1Password",
            "KeePass",
            "Personal Banking Tab",
        ],
        description="Applications and window titles that autonomous agents cannot touch.",
    )


def _get_windows_foreground_window_title() -> str:
    """Retrieve the title of the current active foreground window on Windows."""
    if platform.system() != "Windows":
        return ""
    try:
        import ctypes

        hwnd = ctypes.windll.user32.GetForegroundWindow()
        if not hwnd:
            return ""
        length = ctypes.windll.user32.GetWindowTextLengthW(hwnd)
        if length > 0:
            buff = ctypes.create_unicode_buffer(length + 1)
            ctypes.windll.user32.GetWindowTextW(hwnd, buff, length + 1)
            return buff.value
    except Exception:
        pass
    return ""


class SafetyGuardrailsManager:
    """Enforces safety guardrails across autonomous computer use actions."""

    def __init__(self, storage_path: Path | str | None = None) -> None:
        if storage_path is not None:
            self._storage_path = Path(storage_path)
        else:
            self._storage_path = Path.home() / ".seyal_ai" / "safety.json"

        self._last_mtime: float = 0.0
        self._settings = self._load()

    def _sync_from_disk_if_changed(self) -> None:
        """Reload safety.json automatically if updated externally on disk."""
        try:
            if self._storage_path.exists():
                mtime = self._storage_path.stat().st_mtime
                if mtime > self._last_mtime:
                    data = json.loads(self._storage_path.read_text(encoding="utf-8"))
                    if isinstance(data, dict):
                        self._settings = SafetySettings(**data)
                        self._last_mtime = mtime
        except Exception:
            pass

    @property
    def settings(self) -> SafetySettings:
        self._sync_from_disk_if_changed()
        return self._settings

    def _load(self) -> SafetySettings:
        """Load safety settings from disk or return default settings."""
        if self._storage_path.exists():
            try:
                data = json.loads(self._storage_path.read_text(encoding="utf-8"))
                self._last_mtime = self._storage_path.stat().st_mtime
                return SafetySettings(**data)
            except Exception as err:
                log.warning("Could not read safety config from %s: %s", self._storage_path, err)

        cfg = SafetySettings()
        self._save(cfg)
        return cfg

    def _save(self, cfg: SafetySettings) -> None:
        """Atomically persist safety settings to disk."""
        try:
            self._storage_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._storage_path.with_suffix(f".tmp.{secrets.token_hex(4)}")
            tmp.write_text(
                json.dumps(cfg.model_dump(by_alias=True), indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            tmp.replace(self._storage_path)
            self._last_mtime = self._storage_path.stat().st_mtime
        except Exception as err:
            log.error("Failed to save safety settings to %s: %s", self._storage_path, err)

    def get_settings(self) -> SafetySettings:
        self._sync_from_disk_if_changed()
        return self._settings

    def update_settings(self, new_settings: SafetySettings | dict[str, Any]) -> SafetySettings:
        cfg = SafetySettings(**new_settings) if isinstance(new_settings, dict) else new_settings
        if cfg.profile not in VALID_SAFETY_PROFILES:
            raise ValueError(
                f"Invalid safety profile '{cfg.profile}'. Must be one of {sorted(VALID_SAFETY_PROFILES)}."
            )
        if not (10 <= cfg.confirmation_timeout_sec <= 120):
            raise ValueError("confirmationTimeoutSec must be between 10 and 120 seconds.")
        self._settings = cfg
        self._save(self._settings)
        log.info("Updated safety guardrails: profile=%s", self._settings.profile)
        return self._settings

    @staticmethod
    def _normalize_fs_path(raw: str) -> str:
        expanded = os.path.expanduser(os.path.expandvars(raw.strip()))
        return os.path.normcase(os.path.normpath(expanded))

    def is_application_blocked(self, target_name: str) -> tuple[bool, str | None]:
        """Check if an application name or window title matches blocked apps or credential vaults."""
        self._sync_from_disk_if_changed()
        if not target_name:
            return False, None

        lower_target = target_name.lower().strip()
        blocked_candidates: list[str] = list(self._settings.blocked_applications)
        if self._settings.credential_protection:
            blocked_candidates.extend(_CREDENTIAL_VAULT_PATTERNS)
        try:
            from seyal_ai.agents.computer_use.control_config import (
                get_active_computer_control_config,
            )

            ctrl_blacklist = get_active_computer_control_config().get("blacklistedApps", [])
            if isinstance(ctrl_blacklist, list):
                blocked_candidates.extend(str(item) for item in ctrl_blacklist if item)
        except Exception:
            pass

        for blocked in blocked_candidates:
            b_clean = blocked.lower().strip()
            if b_clean and b_clean in lower_target:
                return True, f"Application or window '{target_name}' matches protected boundary '{blocked}'"

        return False, None

    def is_payment_gateway(self, target_text: str) -> tuple[bool, str | None]:
        """Check if a window title, URL, or app target matches a payment/checkout portal."""
        self._sync_from_disk_if_changed()
        if not self._settings.block_payment_gateways or not target_text:
            return False, None
        clean = target_text.strip()
        for pat in _PAYMENT_GATEWAY_PATTERNS:
            m = pat.search(clean)
            if m:
                return True, f"Payment/checkout safeguard blocked interaction with '{m.group(0)}'"
        return False, None

    def is_path_blacklisted(self, path: str) -> tuple[bool, str | None]:
        """Check if a path falls inside protected system directories (with env var expansion & boundary check)."""
        self._sync_from_disk_if_changed()
        if not path or not path.strip():
            return False, None

        norm_path = self._normalize_fs_path(path)
        for bpath in self._settings.blacklist_paths:
            if not bpath or not bpath.strip():
                continue
            norm_bpath = self._normalize_fs_path(bpath)
            if norm_path == norm_bpath or norm_path.startswith(norm_bpath + os.sep):
                return True, f"Path '{path}' is inside blacklisted system directory '{bpath}'"

        return False, None

    def is_in_safe_workspace(self, path: str) -> bool:
        """Check if a path resides inside one of the user's designated safe workspaces."""
        self._sync_from_disk_if_changed()
        if not path or not path.strip():
            return False
        norm_path = self._normalize_fs_path(path)
        for ws in self._settings.safe_workspaces:
            if not ws or not ws.strip():
                continue
            norm_ws = self._normalize_fs_path(ws)
            if norm_path == norm_ws or norm_path.startswith(norm_ws + os.sep):
                return True
        return False

    def sanitize_text(self, text: str | None) -> str:
        """Redact API keys, credit card numbers, and passwords according to active masking toggles."""
        self._sync_from_disk_if_changed()
        if not text:
            return ""
        out = text
        if self._settings.mask_api_keys:
            for pat in _API_KEY_PATTERNS:
                out = pat.sub("[MASKED_API_KEY]", out)
        if self._settings.mask_credit_cards:
            out = _CREDIT_CARD_PATTERN.sub("[MASKED_CARD]", out)
        if self._settings.mask_passwords:
            out = _PASSWORD_ASSIGN_PATTERN.sub(r"\1\2[MASKED_PASSWORD]\2", out)
        return out

    def check_tool_call(
        self,
        tool_name: str,
        parameters: dict[str, Any] | None = None,
    ) -> tuple[str, str]:
        """Evaluate a tool invocation against SafetySettings.

        Returns:
            ('block' | 'confirm' | 'allow', reason)
        """
        self._sync_from_disk_if_changed()
        params = parameters or {}
        t_lower = tool_name.lower().strip()

        # 1. Check all path-like parameters against blacklisted zones
        extracted_paths: list[str] = []
        for k, v in params.items():
            if isinstance(v, str) and v.strip() and k.lower() in _PATH_PARAM_KEYS:
                extracted_paths.append(v.strip())
                is_bl, bl_reason = self.is_path_blacklisted(v)
                if is_bl:
                    return "block", f"Safety Guardrail: {bl_reason}."

        # 2. Check command strings for blacklisted paths or self-termination
        cmd_str = str(params.get("command") or params.get("cmd") or params.get("script") or "").strip()
        if cmd_str:
            cmd_lower = cmd_str.lower()
            for bpath in self._settings.blacklist_paths:
                if bpath and self._normalize_fs_path(bpath) in self._normalize_fs_path(cmd_str):
                    return (
                        "block",
                        f"Safety Guardrail: Command targeting blacklisted directory '{bpath}' is blocked.",
                    )
            if self._settings.prevent_self_kill and any(
                kill_kw in cmd_lower
                for kill_kw in ("taskkill", "stop-process", "kill ", "pkill", "killall")
            ) and any(self_kw in cmd_lower for self_kw in ("seyal", "seyal_ai", "antigravity")):
                return (
                    "block",
                    "Safety Guardrail: Terminating Seyal AI is blocked by self-preservation policy.",
                )

        # 3. Payment gateway check for browser/URL tools
        if any(h in t_lower for h in _BROWSER_TOOL_HINTS):
            url_val = str(params.get("url") or params.get("target") or params.get("query") or "")
            is_pay, pay_reason = self.is_payment_gateway(url_val)
            if is_pay:
                return "block", f"Safety Guardrail: {pay_reason}."

        # 4. Destructive delete confirmation (relaxed inside safeWorkspaces when developer profile is active)
        if any(h in t_lower for h in _DELETE_TOOL_HINTS):
            in_safe_ws = bool(extracted_paths) and all(
                self.is_in_safe_workspace(p) for p in extracted_paths
            )
            if self._settings.require_confirm_delete and not (
                self._settings.profile == "developer" and in_safe_ws
            ):
                return (
                    "confirm",
                    f"Safety Guardrail: File/directory deletion via '{tool_name}' requires operator confirmation.",
                )

        # 5. Terminal / shell command confirmation
        if any(h in t_lower for h in _TERMINAL_TOOL_HINTS):
            cwd_val = str(params.get("cwd") or params.get("working_dir") or "")
            in_safe_ws = bool(cwd_val) and self.is_in_safe_workspace(cwd_val)
            if self._settings.require_confirm_terminal and not (
                self._settings.profile == "developer" and in_safe_ws
            ):
                return (
                    "confirm",
                    f"Safety Guardrail: Terminal execution via '{tool_name}' requires operator confirmation.",
                )

        return "allow", "Allowed"

    def check_action_safety(
        self,
        action: ComputerAction,
        active_window_title: str | None = None,
    ) -> tuple[bool, str]:
        """
        Validate whether a ComputerAction is safe to execute.

        Returns:
            (is_safe, reason_or_status)
        """
        self._sync_from_disk_if_changed()
        from seyal_ai.agents.computer_use.protocol import ActionType

        act_type = getattr(action, "action_type", None)

        # 1. Target Application Launch Check (OPEN_APP)
        if act_type == ActionType.OPEN_APP:
            app_target = (action.app_name or action.text or "").strip()
            # Check blocked applications & credential vaults
            blocked, b_reason = self.is_application_blocked(app_target)
            if blocked:
                log.warning("Safety guardrail triggered: %s", b_reason)
                return False, f"Safety Guardrail: {b_reason}."

            # Check payment/checkout portals
            pay_blocked, pay_reason = self.is_payment_gateway(app_target)
            if pay_blocked:
                log.warning("Safety guardrail triggered: %s", pay_reason)
                return False, f"Safety Guardrail: {pay_reason}."

            # Check blacklisted paths
            path_blocked, p_reason = self.is_path_blacklisted(app_target)
            if path_blocked:
                log.warning("Safety guardrail triggered: %s", p_reason)
                return False, f"Safety Guardrail: {p_reason}."

        # 2. Self-Preservation / Anti-Kill Check (WINDOW_CLOSE)
        if act_type == ActionType.WINDOW_CLOSE and self._settings.prevent_self_kill:
            target_close = (action.app_name or action.text or "").lower()
            if any(k in target_close for k in ("seyal", "seyal_ai", "antigravity")):
                return False, "Safety Guardrail: Closing Seyal AI is blocked by self-preservation policy."

        # 3. Active Window Boundary Check for Interactive Input
        interactive_types = {
            ActionType.CLICK,
            ActionType.DOUBLE_CLICK,
            ActionType.RIGHT_CLICK,
            ActionType.MIDDLE_CLICK,
            ActionType.TYPE_TEXT,
            ActionType.CLIPBOARD_PASTE,
            ActionType.KEY_PRESS,
            ActionType.HOTKEY,
        }
        if act_type in interactive_types:
            win_title = active_window_title or _get_windows_foreground_window_title()
            if win_title:
                blocked, b_reason = self.is_application_blocked(win_title)
                if blocked:
                    log.warning("Safety guardrail triggered on active window: %s", b_reason)
                    return (
                        False,
                        f"Safety Guardrail: Active window '{win_title}' is protected. Action '{act_type}' blocked.",
                    )
                pay_blocked, pay_reason = self.is_payment_gateway(win_title)
                if pay_blocked:
                    log.warning("Payment safeguard triggered on active window: %s", pay_reason)
                    return (
                        False,
                        f"Safety Guardrail: Active window '{win_title}' is a protected payment/checkout page ({pay_reason}).",
                    )

        # 4. Destructive terminal deletion checks in typed commands
        if act_type in (ActionType.TYPE_TEXT, ActionType.CLIPBOARD_PASTE) and action.text:
            t = action.text.lower()
            if ("rmdir /s" in t or "del /f" in t or "rm -rf" in t) and any(
                self._normalize_fs_path(bp) in self._normalize_fs_path(action.text)
                for bp in self._settings.blacklist_paths
                if bp and bp.strip()
            ):
                return False, "Safety Guardrail: Destructive file command targeting blacklisted directory blocked."

        return True, "Allowed"


_singleton_guardrails: SafetyGuardrailsManager | None = None
_guardrails_by_path: dict[Path, SafetyGuardrailsManager] = {}

# Backward compatibility alias
SecurityGuardrails = SafetyGuardrailsManager


def get_safety_guardrails(storage_path: Path | str | None = None) -> SafetyGuardrailsManager:
    global _singleton_guardrails
    if storage_path is not None:
        resolved = Path(storage_path).resolve()
        if resolved not in _guardrails_by_path:
            _guardrails_by_path[resolved] = SafetyGuardrailsManager(storage_path=resolved)
        return _guardrails_by_path[resolved]
    if _singleton_guardrails is None:
        _singleton_guardrails = SafetyGuardrailsManager()
    return _singleton_guardrails

