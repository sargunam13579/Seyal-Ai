"""Backward-compatibility forwarder for `seyal_ai.database.repositories.conversation`.

Canonical location: `seyal_ai.platform.database.repositories.conversation`.
"""

from __future__ import annotations

import sys

from seyal_ai.platform.database.repositories import conversation as _canonical_conv
from seyal_ai.platform.database.repositories.conversation import ConversationRepository

sys.modules.setdefault("seyal_ai.database.repositories.conversation", _canonical_conv)

__all__ = ["ConversationRepository"]
