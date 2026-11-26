"""Seyal AI — Universal Personal AI Agent: Device Dispatcher.

Smart router that decides whether a user request belongs on the laptop or
paired smartphone. Recognizes telephonic/WhatsApp tasks for the smartphone
and local code execution tasks for the laptop.
"""

from __future__ import annotations

import time
from typing import Any

from seyal_ai.agents.personal.models import DeviceRequest
from seyal_ai.utils.logging import get_logger

log = get_logger("personal.device_dispatcher")


class DeviceDispatcher:
    """Smart router for cross-device action dispatch."""

    # Keywords/patterns that indicate a smartphone task
    SMARTPHONE_PATTERNS = [
        "whatsapp",
        "send.*message",
        "call",
        "phone",
        "sms",
        "contact",
        "text",
    ]

    # Keywords/patterns that indicate a laptop task
    LAPTOP_PATTERNS = [
        "run.*test",
        "execute.*code",
        "terminal",
        "cmd",
        "terminal.*agent",
        "codebase",
        "debug",
    ]

    def __init__(self, phone_connected: bool = True) -> None:
        self.phone_connected = phone_connected

    def dispatch(self, user_input: str) -> DeviceRequest | None:
        """Determine the target device and action for a user request.

        Returns a DeviceRequest if the request can be dispatched, or None
        if the device is unavailable or the request is ambiguous.
        """
        input_lower = user_input.lower()

        # Check if this is a smartphone task
        is_smartphone = any(pattern in input_lower for pattern in self.SMARTPHONE_PATTERNS)
        is_laptop = any(pattern in input_lower for pattern in self.LAPTOP_PATTERNS)

        # Determine target device
        if is_smartphone and self.phone_connected:
            target_device = "phone"
        elif is_laptop:
            target_device = "laptop"
        elif not self.phone_connected:
            # Phone not connected, try laptop for everything
            target_device = "laptop"
        else:
            # Ambiguous - return None
            return None

        # Determine action type based on content
        action_type = self._classify_action(user_input)

        # Build the DeviceRequest
        request_id = f"dispatch_{int(time.time())}"
        action_payload = self._extract_payload(user_input, action_type)

        return DeviceRequest(
            request_id=request_id,
            target_device=target_device,
            action_type=action_type,
            action_payload=action_payload,
            authorization_verified=self._check_authorization(user_input),
            dispatched_at=None,
            completed=False,
        )

    def _classify_action(self, user_input: str) -> str:
        """Classify the type of action requested."""
        input_lower = user_input.lower()

        if any(k in input_lower for k in ["call", "phone", "contact"]):
            return "call"
        if any(k in input_lower for k in ["sms", "text", "message", "whatsapp"]):
            return "sms"
        if any(k in input_lower for k in ["run", "execute", "terminal", "debug"]):
            return "execute_task"
        if any(k in input_lower for k in ["open", "launch", "app"]):
            return "open_app"
        if any(k in input_lower for k in ["send", "file"]):
            return "send_file"

        return "unknown"

    def _extract_payload(self, user_input: str, action_type: str) -> dict[str, Any]:
        """Extract the action payload based on the action type."""
        payload: dict[str, Any] = {}

        if action_type == "call":
            # Extract phone number from input
            import re
            match = re.search(r"(\d{3}[\s-]?\d{3}[\s-]?\d{4})", user_input)
            if match:
                payload["phone_number"] = match.group(1)
            payload["action"] = "initiate_call"

        elif action_type == "sms":
            import re
            match = re.search(r"(\d{3}[\s-]?\d{3}[\s-]?\d{4})", user_input)
            if match:
                payload["phone_number"] = match.group(1)
            payload["action"] = "send_message"
            # The message content would be extracted separately
            payload["message"] = user_input

        elif action_type == "execute_task":
            payload["task_description"] = user_input
            payload["location"] = "laptop"

        elif action_type == "open_app":
            payload["app_name"] = user_input
            payload["location"] = "phone"

        elif action_type == "send_file":
            payload["file_path"] = user_input
            payload["destination"] = "phone"

        return payload

    def _check_authorization(self, user_input: str) -> bool:
        """Check if user authorization is implied in the input."""
        # In a full implementation, this would check for explicit confirmation
        # For now, return True for simple requests
        return True
