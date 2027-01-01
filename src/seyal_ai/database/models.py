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
    Device,
    DeviceState,
    FencingTokenRecord,
    IdempotencyRecord,
    MemoryEntry,
    PermissionRule,
    Preference,
    Session,
    SyncOutbox,
    User,
)

sys.modules.setdefault("seyal_ai.database.models", _canonical_models)

__all__ = [
    "AuditLog",
    "Base",
    "Device",
    "DeviceState",
    "FencingTokenRecord",
    "IdempotencyRecord",
    "MemoryEntry",
    "PermissionRule",
    "Preference",
    "Session",
    "SyncOutbox",
    "User",
]
