"""
Seyal AI System Maintenance & Storage Cleanup API.

Provides real endpoints for:
- Calculating live disk storage footprint across vision captures, databases, audio, and logs.
- Executing real storage cleanup (deleting temporary vision frames, audio recordings, log rotation).
- Physical SQLite database optimization via VACUUM.
- Granular data purges (conversation history, user knowledge vault).
- Complete Factory Nuclear Reset restoring initial runtime state.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import text

from seyal_ai.core.config import SeyalAiSettings, get_settings
from seyal_ai.database.engine import get_engine, get_session
from seyal_ai.services.user_knowledge_service import get_user_knowledge_service
from seyal_ai.utils.logging import get_logger

log = get_logger("api.system_maintenance")

router = APIRouter(prefix="/system", tags=["System Maintenance & Storage"])

_VALID_CLEAN_TARGETS = frozenset({"vision", "audio", "logs", "vacuum", "all"})


def _resolve_settings(request: Request | None) -> SeyalAiSettings:
    if request is not None:
        app_settings = getattr(request.app.state, "settings", None)
        if app_settings is not None:
            return app_settings
    return get_settings()


class CleanStorageRequest(BaseModel):
    type: str = "all"  # "vision" | "audio" | "logs" | "vacuum" | "all"


class FactoryResetRequest(BaseModel):
    confirm_nuclear: bool = False


def _get_dir_size_bytes(path: Path) -> int:
    """Calculate total size of file or directory recursively in bytes."""
    if not path.exists():
        return 0
    total_bytes = 0
    try:
        if path.is_file():
            total_bytes = path.stat().st_size
        else:
            for root, _, files in os.walk(path):
                for f in files:
                    fp = Path(root) / f
                    try:
                        total_bytes += fp.stat().st_size
                    except OSError:
                        pass
    except OSError:
        pass
    return total_bytes


def _bytes_to_mb(num_bytes: int) -> float:
    return round(num_bytes / (1024 * 1024), 2)


def _delete_files_in_dir(path: Path, patterns: list[str]) -> int:
    """Recursively delete files matching patterns and return bytes freed."""
    if not path.exists():
        return 0
    freed_bytes = 0
    seen: set[Path] = set()
    for pat in patterns:
        for fp in path.rglob(pat):
            if fp in seen:
                continue
            seen.add(fp)
            try:
                if fp.is_file():
                    size = fp.stat().st_size
                    fp.unlink(missing_ok=True)
                    freed_bytes += size
            except OSError:
                pass
    return freed_bytes


async def _run_sqlite_vacuum() -> bool:
    """Execute SQLite VACUUM outside an active transaction using AUTOCOMMIT."""
    try:
        engine = get_engine()
        if engine is None:
            return False
        async with engine.connect() as conn:
            autocommit_conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
            await autocommit_conn.execute(text("VACUUM"))
        log.info("Executed SQLite VACUUM successfully.")
        return True
    except Exception as e:
        log.warning("Notice during SQLite VACUUM: %s", e)
        return False


@router.get("/storage/stats")
async def get_storage_stats(request: Request) -> dict[str, Any]:
    """Calculate real live storage footprint across disk directories."""
    settings = _resolve_settings(request)
    data_dir = settings.resolved_data_dir

    vision_dir = data_dir / "captures"
    audio_dir = data_dir / "audio"
    logs_dir = data_dir / "logs"
    db_file = data_dir / "seyal_ai.db"
    mem_file = data_dir / "seyal_memory.json"

    vision_bytes = _get_dir_size_bytes(vision_dir)
    audio_bytes = _get_dir_size_bytes(audio_dir)
    logs_bytes = _get_dir_size_bytes(logs_dir)
    db_bytes = _get_dir_size_bytes(db_file) + _get_dir_size_bytes(mem_file)

    vision_size = _bytes_to_mb(vision_bytes)
    audio_size = _bytes_to_mb(audio_bytes)
    logs_size = _bytes_to_mb(logs_bytes)
    db_size = _bytes_to_mb(db_bytes)

    total_used = round(vision_size + audio_size + logs_size + db_size, 2)
    reclaimable = round(vision_size + audio_size + max(0.0, logs_size - 1.0), 2)

    return {
        "storagePath": str(data_dir),
        "visionSize": vision_size,
        "vectorSize": db_size,
        "audioSize": audio_size,
        "logsSize": logs_size,
        "visionBytes": vision_bytes,
        "vectorBytes": db_bytes,
        "audioBytes": audio_bytes,
        "logsBytes": logs_bytes,
        "totalUsedMb": total_used,
        "reclaimableMb": reclaimable,
    }


@router.post("/storage/clean")
async def clean_storage(req: CleanStorageRequest, request: Request) -> dict[str, Any]:
    """Execute real recursive file cleanup and optional SQLite VACUUM."""
    target = req.type.strip().lower()
    if target not in _VALID_CLEAN_TARGETS:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid clean target '{req.type}'. Must be one of {sorted(_VALID_CLEAN_TARGETS)}.",
        )

    settings = _resolve_settings(request)
    data_dir = settings.resolved_data_dir
    freed_bytes = 0
    vacuumed = False

    vision_dir = data_dir / "captures"
    audio_dir = data_dir / "audio"
    logs_dir = data_dir / "logs"

    if target in ("vision", "all"):
        freed_bytes += _delete_files_in_dir(vision_dir, ["*.png", "*.jpg", "*.jpeg", "*.webp", "*.bmp"])

    if target in ("audio", "all"):
        freed_bytes += _delete_files_in_dir(audio_dir, ["*.wav", "*.mp3", "*.ogg", "*.pcm", "*.flac"])

    if target in ("logs", "all") and logs_dir.exists():
        # Truncate logs larger than 50KB to preserve recent entries while reclaiming space
        for log_file in logs_dir.rglob("*.log"):
            try:
                if log_file.is_file():
                    before_size = log_file.stat().st_size
                    if before_size > 50 * 1024:
                        lines = log_file.read_text(encoding="utf-8", errors="ignore").splitlines()
                        truncated = "\n".join(lines[-200:])
                        new_content = f"[LOG ROTATED & TRUNCATED]\n{truncated}\n"
                        log_file.write_text(new_content, encoding="utf-8")
                        after_size = log_file.stat().st_size
                        freed_bytes += max(0, before_size - after_size)
            except OSError:
                pass

    if target in ("vacuum", "all"):
        vacuumed = await _run_sqlite_vacuum()

    return {
        "success": True,
        "freedBytes": freed_bytes,
        "freedMb": _bytes_to_mb(freed_bytes),
        "vacuumed": vacuumed,
        "target": target,
    }


@router.post("/data/purge-conversations")
async def purge_conversations(request: Request) -> dict[str, Any]:
    """Clear active temporary In-RAM conversation sessions."""
    try:
        brain = getattr(request.app.state, "brain", None)
        if brain is not None and hasattr(brain, "reset_conversation"):
            brain.reset_conversation()
        log.info("Cleared active in-RAM conversation sessions.")
        return {"success": True, "message": "Active in-RAM conversation sessions cleared."}
    except Exception as e:
        log.error("Failed to clear sessions: %s", e)
        raise HTTPException(status_code=500, detail=str(e)) from e


def _invalidate_agent_telemetry_cache(request: Request | None) -> None:
    if request is None:
        return
    brain = getattr(request.app.state, "brain", None)
    if brain is not None:
        cu_agent = getattr(brain, "_computer_use_agent", None)
        if cu_agent is not None:
            cu_agent._telemetry_cache = None


@router.post("/data/wipe-knowledge")
async def wipe_knowledge(request: Request) -> dict[str, Any]:
    """Wipe all user knowledge vault facts, reminders, and standing rules."""
    try:
        settings = _resolve_settings(request)
        hub_svc = get_user_knowledge_service(
            storage_path=settings.resolved_data_dir / "user_knowledge_hub.json"
        )
        hub_svc.wipe_all()
        _invalidate_agent_telemetry_cache(request)
        log.info("Wiped User Knowledge Vault & Rules.")
        return {"success": True, "message": "User Knowledge Vault wiped successfully."}
    except Exception as e:
        log.error("Failed to wipe knowledge vault: %s", e)
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.post("/data/factory-reset")
async def factory_reset(req: FactoryResetRequest, request: Request) -> dict[str, Any]:
    """Execute complete factory nuclear wipe, resetting database, memory, settings, tasks, and caches."""
    if not req.confirm_nuclear:
        raise HTTPException(status_code=400, detail="Factory reset requires confirm_nuclear=True")

    settings = _resolve_settings(request)
    data_dir = settings.resolved_data_dir

    try:
        # 1. Purge persistent tables in SQLite
        async with get_session() as session:
            for tbl in ("sessions", "audit_logs", "memory_entries", "preferences", "permission_rules"):
                try:
                    await session.execute(text(f"DELETE FROM {tbl}"))
                except Exception:
                    pass
            await session.commit()
        await _run_sqlite_vacuum()

        # 2. Reset Knowledge Hub
        hub_svc = get_user_knowledge_service(
            storage_path=data_dir / "user_knowledge_hub.json"
        )
        hub_svc.wipe_all()

        # 3. Reset Memory JSON
        mem_file = data_dir / "seyal_memory.json"
        if mem_file.exists():
            mem_file.write_text('{"version": "1.0", "total": 0, "records": []}', encoding="utf-8")

        # 4. Reset Automations JSON
        auto_file = data_dir / "automations.json"
        if auto_file.exists():
            auto_file.write_text('{"routines": []}', encoding="utf-8")

        # 5. Remove persisted settings overrides & runtime policy files
        for cfg_name in (
            "settings_overrides.json",
            "safety.json",
            "personalization.json",
            "voice_config.json",
            "permissions.json",
            "notifications_history.json",
        ):
            cfg_file = data_dir / cfg_name
            try:
                if cfg_file.exists():
                    cfg_file.unlink(missing_ok=True)
            except OSError:
                pass

        # 6. Clear active in-RAM sessions, TaskManager plans, TelemetryHub & prompt caches
        brain = getattr(request.app.state, "brain", None)
        if brain is not None:
            if hasattr(brain, "reset_conversation"):
                brain.reset_conversation()
            task_mgr = getattr(brain, "task_manager", None)
            if task_mgr is not None and hasattr(task_mgr, "_plans"):
                task_mgr._plans.clear()
                task_mgr._active_plan_id = None
        try:
            from seyal_ai.core.telemetry_hub import TelemetryHub

            hub = TelemetryHub.get_instance()
            hub._active_tasks.clear()
            hub._primary_task_id = None
        except Exception:
            pass
        _invalidate_agent_telemetry_cache(request)

        # 7. Clear media and caches
        _delete_files_in_dir(data_dir / "captures", ["*"])
        _delete_files_in_dir(data_dir / "audio", ["*"])

        log.warning("FACTORY NUCLEAR RESET EXECUTED: All runtime data restored to initial state.")
        return {"success": True, "message": "Factory reset executed successfully. System restored to clean state."}
    except Exception as e:
        log.error("Factory reset failed: %s", e)
        raise HTTPException(status_code=500, detail=str(e)) from e
