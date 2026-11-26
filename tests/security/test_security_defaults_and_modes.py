"""Tests for fail-closed permission defaults, 3-way modes, and developer presets."""

from __future__ import annotations

from pathlib import Path

from seyal_ai.security.permissions import (
    PermissionAction,
    PermissionEngine,
    PermissionScope,
    PermissionScopeManager,
)
from seyal_ai.security.terminal_security import CommandSafetyStatus, TerminalSecurityClassifier
from seyal_ai.tools.base import RiskLevel


class TestPermissionDefaultsAndModes:
    """Verifies fail-closed defaults, 'ask' mode confirmation, and preset profiles."""

    def test_new_scope_manager_is_fail_closed(self, tmp_path: Path):
        mgr = PermissionScopeManager(storage_path=tmp_path / "perms.json")
        assert mgr.is_scope_granted(PermissionScope.CAMERA) is False
        assert mgr.is_scope_granted(PermissionScope.MICROPHONE) is False
        assert mgr.is_tool_allowed("capture_camera") is False

    def test_ask_mode_returns_confirm_for_low_risk_tool(self, tmp_path: Path):
        mgr = PermissionScopeManager(storage_path=tmp_path / "perms.json")
        mgr.set_mode(PermissionScope.FILE_ACCESS, "ask")
        engine = PermissionEngine(scope_manager=mgr)

        assert engine.check_permission("read_file", RiskLevel.LOW) == PermissionAction.CONFIRM

        mgr.set_mode(PermissionScope.FILE_ACCESS, "allow")
        assert engine.check_permission("read_file", RiskLevel.LOW) == PermissionAction.AUTO

        mgr.set_mode(PermissionScope.FILE_ACCESS, "block")
        assert engine.check_permission("read_file", RiskLevel.LOW) == PermissionAction.DENY

    def test_developer_profile_reduces_friction_while_protecting_camera(self, tmp_path: Path):
        mgr = PermissionScopeManager(storage_path=tmp_path / "perms.json")
        mgr.apply_profile_defaults("developer")

        assert mgr.get_scope_status(PermissionScope.FILE_ACCESS).mode == "allow"
        assert mgr.get_scope_status(PermissionScope.DEVICE_CONTROL).mode == "allow"
        assert mgr.get_scope_status(PermissionScope.CAMERA).mode == "block"
        assert mgr.get_scope_status(PermissionScope.MICROPHONE).mode == "ask"

    def test_process_scoped_execution_policy_not_blocked_as_system_change(self):
        classifier = TerminalSecurityClassifier()
        proc_cmd = classifier.classify_command("Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass")
        assert proc_cmd.status == CommandSafetyStatus.ALLOWED

        machine_cmd = classifier.classify_command("Set-ExecutionPolicy Unrestricted")
        assert machine_cmd.status == CommandSafetyStatus.CONFIRM_REQUIRED
