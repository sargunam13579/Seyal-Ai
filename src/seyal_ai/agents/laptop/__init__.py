"""Backward-compatibility forwarder for `seyal_ai.agents.laptop`."""

from __future__ import annotations

import sys

from seyal_ai.agents.computer_use import laptop as _target
from seyal_ai.agents.computer_use.laptop import (
    AgentHeartbeat,
    DeviceRegistration,
    DeviceStatus,
    LaptopAgent,
    LaptopAgentClient,
    ToolExecutionRequest,
    ToolExecutionResponse,
)

sys.modules.setdefault("seyal_ai.agents.laptop", _target)

__all__ = [
    "AgentHeartbeat",
    "DeviceRegistration",
    "DeviceStatus",
    "LaptopAgent",
    "LaptopAgentClient",
    "ToolExecutionRequest",
    "ToolExecutionResponse",
]
