"""Backward-compatibility forwarder for `seyal_ai.agents.laptop.protocol`."""

from __future__ import annotations

import sys

from seyal_ai.agents.computer_use.laptop import protocol as _target
from seyal_ai.agents.computer_use.laptop.protocol import (
    AgentHeartbeat,
    DeviceRegistration,
    DeviceStatus,
    ToolExecutionRequest,
    ToolExecutionResponse,
)

sys.modules.setdefault("seyal_ai.agents.laptop.protocol", _target)

__all__ = [
    "AgentHeartbeat",
    "DeviceRegistration",
    "DeviceStatus",
    "ToolExecutionRequest",
    "ToolExecutionResponse",
]
