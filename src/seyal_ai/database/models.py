"""Backward-compatibility forwarder for `seyal_ai.database.models`.

Canonical location: `seyal_ai.platform.database.models`.
All ORM models and DeclarativeBase metadata are re-exported directly
from the canonical location to guarantee 100% object and metadata identity.
"""

from __future__ import annotations

import sys

from seyal_ai.platform.database import models as _canonical_models
from seyal_ai.platform.database.models import (
    AuditLog,
    Base,
    Conversation,
    Device,
    DeviceState,
    FencingTokenRecord,
    IdempotencyRecord,
    MemoryEntry,
    Message,
    PermissionRule,
    Preference,
    Session,
    SyncOutbox,
    ToolCall,
    ToolResult,
    User,
)

sys.modules.setdefault("seyal_ai.database.models", _canonical_models)

__all__ = [
    "AuditLog",
    "Base",
    "Conversation",
    "Device",
    "DeviceState",
    "FencingTokenRecord",
    "IdempotencyRecord",
    "MemoryEntry",
    "Message",
    "PermissionRule",
    "Preference",
    "Session",
    "SyncOutbox",
    "ToolCall",
    "ToolResult",
    "User",
]
