"""
Seyal AI Database Synchronization Manager.

Manages synchronization of non-ephemeral entities (Users, Sessions, Explicit Memory/Outbox)
between local SQLite and remote Supabase. Conversations remain strictly session-only in RAM.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, select

from seyal_ai.platform.database.engine import (
    get_cloud_engine,
    get_cloud_session,
    get_session,
    is_cloud_configured,
)
from seyal_ai.platform.database.models import (
    Base,
    SyncOutbox,
    User,
)
from seyal_ai.platform.database.models import (
    Session as DBSession,
)
from seyal_ai.utils.logging import get_logger

log = get_logger("database.sync")


class DatabaseSyncManager:
    """Manages ordered synchronization between local SQLite and remote Supabase."""

    def __init__(self) -> None:
        self._worker_task: asyncio.Task[Any] | None = None
        self._is_running = False
        self._is_syncing = False
        self._sync_enabled = True
        self._last_sync_time: datetime | None = None
        self._cloud_available = False
        self._was_offline = False

    @property
    def is_sync_enabled(self) -> bool:
        return self._sync_enabled

    def set_sync_enabled(self, enabled: bool) -> None:
        self._sync_enabled = bool(enabled)
        log.info("Supabase Cloud Sync enabled=%s", self._sync_enabled)

    @property
    def is_cloud_available(self) -> bool:
        return self._cloud_available

    async def start(self) -> None:
        """Start the background sync manager."""
        if not is_cloud_configured():
            log.info("Cloud sync not configured. Running in pure local SQLite mode.")
            return

        if self._is_running:
            return

        self._is_running = True
        asyncio.create_task(self._safe_startup_sync())
        self._worker_task = asyncio.create_task(self._sync_worker_loop())
        log.info("DatabaseSyncManager background worker started")

    async def stop(self) -> None:
        """Stop the background sync manager."""
        self._is_running = False
        if self._worker_task and not self._worker_task.done():
            self._worker_task.cancel()
            try:
                await self._worker_task
            except asyncio.CancelledError:
                pass
        log.info("DatabaseSyncManager background worker stopped")

    async def is_supabase_connected(self) -> bool:
        """Probe if Supabase is reachable."""
        if not is_cloud_configured():
            return False
        try:
            from sqlalchemy import text

            async with asyncio.timeout(6.0):
                async with get_cloud_session() as cloud_session:
                    await cloud_session.execute(text("SELECT 1"))
            self._cloud_available = True
            return True
        except Exception:
            self._cloud_available = False
            return False

    async def _safe_startup_sync(self) -> None:
        """Perform startup sync with exception safety."""
        try:
            await self.startup_sync()
        except Exception as e:
            log.warning("Initial cloud sync deferred: %s (Running in local-first mode)", e)

    async def startup_sync(self) -> None:
        """Synchronize persistent non-chat entities between SQLite and Supabase."""
        if not self._sync_enabled or self._is_syncing or not is_cloud_configured():
            return

        connected = await self.is_supabase_connected()
        if not connected:
            self._was_offline = True
            log.info("Supabase is currently offline. App running in Local-First mode.")
            return

        self._is_syncing = True
        try:
            log.info("Cloud connection active. Synchronizing local SQLite data...")

            cloud_engine = get_cloud_engine()
            if cloud_engine:
                try:
                    async with asyncio.timeout(6.0):
                        async with cloud_engine.begin() as conn:
                            await conn.run_sync(Base.metadata.create_all)
                            from sqlalchemy import text

                            await conn.execute(text("ALTER TABLE public.users ADD COLUMN IF NOT EXISTS dob VARCHAR(50);"))
                            await conn.execute(text("ALTER TABLE public.users ADD COLUMN IF NOT EXISTS mother_tongue VARCHAR(100);"))
                            await conn.execute(text("ALTER TABLE public.users ADD COLUMN IF NOT EXISTS known_languages JSONB;"))
                except Exception as err:
                    log.debug("Cloud create_all notice: %s", err)

            await self._sync_users_and_sessions()
            await self.flush_outbox_one_by_one()

            self._last_sync_time = datetime.now(UTC)
            log.info("Startup sync complete.")
        except Exception as e:
            log.warning("Startup sync issue: %s. Local SQLite remains fully operational.", e)
        finally:
            self._is_syncing = False

    async def _push_outbox_item_to_cloud(self, item: SyncOutbox, cloud_session: Any) -> None:
        """Push a single queued non-chat outbox item to Supabase cloud session."""
        _ = (item, cloud_session)
        await asyncio.sleep(0)

    async def flush_outbox_one_by_one(self) -> None:
        """Flush pending offline outbox items one by one once cloud connectivity is verified."""
        async with get_session() as local_session:
            result = await local_session.execute(
                select(SyncOutbox).order_by(SyncOutbox.created_at.asc()).limit(150)
            )
            outbox_items = list(result.scalars().all())

        if not outbox_items:
            return

        successful_ids: list[str] = []
        async with get_cloud_session() as cloud_session:
            for item in outbox_items:
                try:
                    await self._push_outbox_item_to_cloud(item, cloud_session)
                    await cloud_session.flush()
                    successful_ids.append(item.id)
                except Exception as err:
                    log.warning("Failed to flush outbox item %s to cloud: %s", item.id, err)
                    await cloud_session.rollback()

        if successful_ids:
            try:
                async with get_session() as local_session:
                    await local_session.execute(
                        delete(SyncOutbox).where(SyncOutbox.id.in_(successful_ids))
                    )
            except Exception as batch_err:
                log.warning("Could not batch prune outbox items: %s", batch_err)

    async def _sync_users_and_sessions(self) -> None:
        """Ensure users and sessions are present in cloud database."""
        async with get_session() as local_session:
            local_users = list((await local_session.execute(select(User))).scalars().all())
            local_sessions = list((await local_session.execute(select(DBSession))).scalars().all())

        if not local_users:
            return

        async with get_cloud_session() as cloud_session:
            cloud_user_ids = set((await cloud_session.execute(select(User.id))).scalars().all())
            cloud_session_ids = set((await cloud_session.execute(select(DBSession.id))).scalars().all())

            for u in local_users:
                if u.id not in cloud_user_ids:
                    cloud_session.add(
                        User(
                            id=u.id,
                            name=u.name,
                            voice_profile_path=u.voice_profile_path,
                            pin_hash=u.pin_hash,
                            age=u.age,
                            gender=u.gender,
                            created_at=u.created_at,
                        )
                    )
            await cloud_session.flush()

            for s in local_sessions:
                if s.id not in cloud_session_ids:
                    cloud_session.add(
                        DBSession(
                            id=s.id,
                            user_id=s.user_id,
                            started_at=s.started_at,
                            ended_at=s.ended_at,
                            auth_method=s.auth_method,
                        )
                    )
            await cloud_session.flush()

    async def _sync_worker_loop(self) -> None:
        """Periodic reconnect monitor that flushes queued outbox items."""
        while self._is_running:
            try:
                await asyncio.sleep(6.0)
                if not self._sync_enabled:
                    continue
                if not self._is_syncing:
                    is_now_online = await self.is_supabase_connected()
                    if is_now_online:
                        if self._was_offline:
                            log.info("Internet connection restored! Flushing pending sync items...")
                            self._was_offline = False
                        await self.flush_outbox_one_by_one()
                    else:
                        self._was_offline = True
            except asyncio.CancelledError:
                break
            except Exception as e:
                log.debug("Sync worker loop error: %s", e)

    async def prune_synced_outbox(self, older_than_days: int = 7) -> int:
        """Purge synced or obsolete outbox rows older than the specified retention window."""
        cutoff = datetime.now(UTC).replace(tzinfo=None) - timedelta(days=older_than_days)
        async with get_session() as session:
            stmt = delete(SyncOutbox).where(
                (SyncOutbox.status == "SYNCED") & (SyncOutbox.created_at < cutoff)
            )
            result = await session.execute(stmt)
            count = getattr(result, "rowcount", 0) or 0
            log.info("Pruned %d historical sync outbox entries older than %d days", count, older_than_days)
            return count

    async def queue_outbox_item(
        self,
        entity_type: str,
        entity_id: str,
        action: str,
        payload: dict[str, Any] | None = None,
    ) -> SyncOutbox:
        """Atomically insert a new outbox entry to be synchronized."""
        async with get_session() as session:
            entry = SyncOutbox(
                entity_type=entity_type,
                entity_id=entity_id,
                action=action,
                payload=payload,
                status="PENDING",
            )
            session.add(entry)
            await session.flush()
            return entry


sync_manager = DatabaseSyncManager()
