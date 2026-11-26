"""Backward-compatibility forwarder for `seyal_ai.database.engine`.

Canonical location: `seyal_ai.platform.database.engine`.
All engine functions and connection factories are re-exported directly.
"""

from __future__ import annotations

import sys

from seyal_ai.platform.database import engine as _canonical_engine
from seyal_ai.platform.database.engine import (
    close_engine,
    get_cloud_engine,
    get_cloud_session,
    get_engine,
    get_session,
    init_engine,
    is_cloud_configured,
)

sys.modules.setdefault("seyal_ai.database.engine", _canonical_engine)

__all__ = [
    "close_engine",
    "get_cloud_engine",
    "get_cloud_session",
    "get_engine",
    "get_session",
    "init_engine",
    "is_cloud_configured",
]
