"""
Comprehensive test suite verifying Phase 3 - Phase A: Database Canonicalization.

Validates:
1. Canonical location (`seyal_ai.platform.database`) is fully functional.
2. Legacy location (`seyal_ai.database`) forwards 100% transparently.
3. Class identity: `User_legacy is User_canonical` (guarantees single ORM model).
4. Metadata identity: `Base_legacy.metadata is Base_canonical.metadata` (guarantees single metadata registry),
   with persistent `conversations`/`messages` tables intentionally removed.
5. Full CRUD workflow with SQLite across canonical and legacy imports.
"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from seyal_ai.database.engine import (
    close_engine as close_legacy,
)
from seyal_ai.database.engine import (
    get_session as get_session_legacy,
)
from seyal_ai.database.engine import (
    init_engine as init_legacy,
)
from seyal_ai.database.models import (
    AuditLog as AuditLogLegacy,
)
from seyal_ai.database.models import (
    Base as BaseLegacy,
)
from seyal_ai.database.models import (
    Device as DeviceLegacy,
)
from seyal_ai.database.models import (
    MemoryEntry as MemoryEntryLegacy,
)
from seyal_ai.database.models import (
    Session as SessionLegacy,
)
from seyal_ai.database.models import (
    SyncOutbox as SyncOutboxLegacy,
)
from seyal_ai.database.models import (
    User as UserLegacy,
)
from seyal_ai.database.repositories.audit import (
    AuditRepository as AuditRepoLegacy,
)
from seyal_ai.database.sync import (
    DatabaseSyncManager as SyncMgrLegacy,
)
from seyal_ai.database.sync import (
    sync_manager as sync_inst_legacy,
)
from seyal_ai.platform.database.engine import (
    close_engine as close_canonical,
)
from seyal_ai.platform.database.engine import (
    get_session as get_session_canonical,
)
from seyal_ai.platform.database.engine import (
    init_engine as init_canonical,
)
from seyal_ai.platform.database.models import (
    AuditLog as AuditLogCanonical,
)
from seyal_ai.platform.database.models import (
    Base as BaseCanonical,
)
from seyal_ai.platform.database.models import (
    Device as DeviceCanonical,
)
from seyal_ai.platform.database.models import (
    MemoryEntry as MemoryEntryCanonical,
)
from seyal_ai.platform.database.models import (
    Session as SessionCanonical,
)
from seyal_ai.platform.database.models import (
    SyncOutbox as SyncOutboxCanonical,
)
from seyal_ai.platform.database.models import (
    User as UserCanonical,
)
from seyal_ai.platform.database.repositories.audit import (
    AuditRepository as AuditRepoCanonical,
)
from seyal_ai.platform.database.sync import (
    DatabaseSyncManager as SyncMgrCanonical,
)
from seyal_ai.platform.database.sync import (
    sync_manager as sync_inst_canonical,
)


class TestDatabaseCanonicalization:
    """Rigorous tests ensuring zero duplicate models or metadata registries."""

    def test_model_class_identities(self):
        """Verify that every single model class is the exact same object in memory."""
        assert UserCanonical is UserLegacy
        assert BaseCanonical is BaseLegacy
        assert SessionCanonical is SessionLegacy
        assert MemoryEntryCanonical is MemoryEntryLegacy
        assert SyncOutboxCanonical is SyncOutboxLegacy
        assert AuditLogCanonical is AuditLogLegacy
        assert DeviceCanonical is DeviceLegacy

    def test_declarative_metadata_identity(self):
        """Verify metadata identity and that persistent chat tables are excluded."""
        assert BaseCanonical.metadata is BaseLegacy.metadata
        table_names = set(BaseCanonical.metadata.tables.keys())
        assert "users" in table_names
        assert "memory_entries" in table_names
        assert "sync_outbox" in table_names
        assert "conversations" not in table_names
        assert "messages" not in table_names

    def test_engine_and_session_identities(self):
        """Verify that engine initialization and session factories are shared."""
        assert init_canonical is init_legacy
        assert close_canonical is close_legacy
        assert get_session_canonical is get_session_legacy

    def test_repositories_and_sync_identities(self):
        """Verify that repositories and sync managers are shared."""
        assert AuditRepoCanonical is AuditRepoLegacy
        assert SyncMgrCanonical is SyncMgrLegacy
        assert sync_inst_canonical is sync_inst_legacy

    @pytest.mark.asyncio
    async def test_cross_path_crud_and_persistence(self, tmp_path):
        """Test write via Canonical path and read via Legacy path in an active SQLite database."""
        db_file = tmp_path / "canonical_verification.db"
        db_url = f"sqlite+aiosqlite:///{db_file}"

        try:
            await init_canonical(db_url=db_url)

            async with get_session_canonical() as session:
                user = UserCanonical(id="canonical-user-1", name="Sargunam", age=25)
                session.add(user)
                await session.commit()

            async with get_session_legacy() as session:
                result = await session.execute(
                    select(UserLegacy).where(UserLegacy.id == "canonical-user-1")
                )
                fetched_user = result.scalar_one_or_none()
                assert fetched_user is not None
                assert fetched_user.name == "Sargunam"
                assert fetched_user.age == 25

            async with get_session_legacy() as session:
                mem = MemoryEntryLegacy(
                    user_id="canonical-user-1",
                    memory_type="semantic",
                    content="Workspace is D:/seyal_ai",
                )
                session.add(mem)
                await session.flush()
                mem_id = mem.id

            async with get_session_canonical() as session:
                fetched_mem = await session.get(MemoryEntryCanonical, mem_id)
                assert fetched_mem is not None
                assert fetched_mem.content == "Workspace is D:/seyal_ai"

        finally:
            await close_canonical()
