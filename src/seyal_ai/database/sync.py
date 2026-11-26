"""Backward-compatibility forwarder for `seyal_ai.database.sync`.

Canonical location: `seyal_ai.platform.database.sync`.
All sync managers and functions are re-exported directly from the canonical location.
"""

from __future__ import annotations

import sys

from seyal_ai.platform.database import sync as _canonical_sync
from seyal_ai.platform.database.sync import DatabaseSyncManager, sync_manager

sys.modules.setdefault("seyal_ai.database.sync", _canonical_sync)

__all__ = ["DatabaseSyncManager", "sync_manager"]
