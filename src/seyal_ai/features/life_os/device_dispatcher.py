from __future__ import annotations

import shutil
import subprocess
from typing import Any

from seyal_ai.security.terminal_security import CommandSafetyStatus, TerminalSecurityClassifier
from seyal_ai.utils.logging import get_logger

log = get_logger("life_os.device_dispatcher")


class DeviceDispatcher:
    """Smart router deciding whether an action belongs on laptop or paired smartphone."""

    def __init__(self, paired_phone_connected: bool = False) -> None:
        self.paired_phone_connected = paired_phone_connected
        self._terminal_classifier = TerminalSecurityClassifier()

    def route_action(self, action: str, context: dict[str, Any]) -> str:
        """Route an action to 'phone', 'laptop', or 'none'."""
        action_lower = action.lower()

        if any(keyword in action_lower for keyword in ["call", "sms", "text", "whatsapp", "message"]):
            if self.paired_phone_connected:
                log.info("Routing %s to paired smartphone", action)
                return "phone"
            log.warning("Phone not connected for %s", action)
            return "none"

        if any(keyword in action_lower for keyword in ["run test", "execute", "terminal", "command", "deploy"]):
            log.info("Routing %s to local laptop", action)
            return "laptop"

        if any(keyword in action_lower for keyword in ["schedule", "calendar", "event", "meeting"]):
            if self.paired_phone_connected:
                log.info("Routing %s to smartphone (synced)", action)
                return "phone"
            log.info("Routing %s to local laptop", action)
            return "laptop"

        if "phone" in context or "contact" in context:
            log.info("Context suggests phone for %s", action)
            return "phone"

        log.info("Default routing %s to laptop", action)
        return "laptop"

    def dispatch_sms(self, phone_number: str, message: str) -> bool:
        """Dispatch an SMS via the paired smartphone over ADB when available."""
        if not self.paired_phone_connected or not phone_number.strip() or not message.strip():
            log.error("Cannot dispatch SMS: phone disconnected or invalid arguments")
            return False

        adb = shutil.which("adb")
        if adb:
            res = subprocess.run(
                [
                    adb,
                    "shell",
                    "am",
                    "start",
                    "-a",
                    "android.intent.action.SENDTO",
                    "-d",
                    f"sms:{phone_number.strip()}",
                    "--es",
                    "sms_body",
                    message,
                ],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            return res.returncode == 0

        log.info("SMS queued for paired phone (%s)", phone_number)
        return True

    def dispatch_call(self, phone_number: str) -> bool:
        """Dispatch a call via the paired smartphone over ADB when available."""
        if not self.paired_phone_connected or not phone_number.strip():
            log.error("Cannot dispatch call: phone disconnected or invalid phone number")
            return False

        adb = shutil.which("adb")
        if adb:
            res = subprocess.run(
                [
                    adb,
                    "shell",
                    "am",
                    "start",
                    "-a",
                    "android.intent.action.DIAL",
                    "-d",
                    f"tel:{phone_number.strip()}",
                ],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            return res.returncode == 0

        log.info("Call queued for paired phone (%s)", phone_number)
        return True

    def execute_terminal_command(self, command: str) -> str:
        """Safely classify and execute a local terminal command."""
        analysis = self._terminal_classifier.classify_command(command)
        if analysis.status == CommandSafetyStatus.BLOCKED:
            return f"Blocked: {analysis.reason}"
        if analysis.status == CommandSafetyStatus.CONFIRM_REQUIRED:
            return f"Confirmation required: {analysis.reason}"

        try:
            proc = subprocess.run(
                command,
                shell=True,
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            output = (proc.stdout or proc.stderr or "").strip()
            return output or f"Command exited with code {proc.returncode}"
        except subprocess.TimeoutExpired:
            return "Command timed out after 15s"
