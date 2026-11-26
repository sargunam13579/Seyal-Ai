"""Backward-compatibility forwarder for `seyal_ai.agents.laptop.agent`."""

from __future__ import annotations

import sys

from seyal_ai.agents.computer_use.laptop import agent as _target
from seyal_ai.agents.computer_use.laptop.agent import LaptopAgent, LaptopAgentClient

sys.modules.setdefault("seyal_ai.agents.laptop.agent", _target)

__all__ = ["LaptopAgent", "LaptopAgentClient"]
