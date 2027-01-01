"""
Seyal AI — Universal Undo Stack Service.

Provides a thread-safe, bounded (max 50) LIFO stack of reversible actions
performed by Seyal AI tools (file create/edit/rename/move/copy/folder/delete,
volume changes, and screen brightness changes), with safe local backups under
``~/.seyal_ai/undo_backups/``.
"""

from __future__ import annotations

import contextlib
import shutil
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import uuid4

from seyal_ai.utils.logging import get_logger

log = get_logger("services.undo_stack")

DEFAULT_BACKUP_DIR = Path.home() / ".seyal_ai" / "undo_backups"
DEFAULT_MAX_ENTRIES = 50
DEFAULT_MAX_BACKUP_BYTES = 10 * 1024 * 1024  # 10 MB


def _safe_unlink(path_str: str | None) -> None:
    """Remove a backup file quietly if it exists."""
    if not path_str:
        return
    with contextlib.suppress(OSError):
        Path(path_str).unlink(missing_ok=True)


@dataclass
class UndoEntry:
    """Represents a single reversible action in the undo stack."""

    id: str
    action_type: str
    label: str
    timestamp: float
    payload: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize entry metadata for API and tool responses."""
        data: dict[str, Any] = {
            "id": self.id,
            "action_type": self.action_type,
            "label": self.label,
            "timestamp": self.timestamp,
        }
        summary_path = (
            self.payload.get("path")
            or self.payload.get("destination_path")
            or self.payload.get("source_path")
        )
        if summary_path:
            data["summary_path"] = str(summary_path)
        return data


class UndoStackService:
    """Thread-safe bounded undo stack with local file backup management."""

    def __init__(
        self,
        backup_dir: Path | None = None,
        max_entries: int = DEFAULT_MAX_ENTRIES,
    ) -> None:
        self._backup_dir = Path(backup_dir) if backup_dir is not None else DEFAULT_BACKUP_DIR
        self._max_entries = max(1, int(max_entries))
        self._stack: deque[UndoEntry] = deque(maxlen=self._max_entries)
        self._lock = threading.Lock()
        self._last_known_volume: int | None = None

    @property
    def backup_dir(self) -> Path:
        return self._backup_dir

    def backup_file(
        self,
        path: Path,
        max_bytes: int = DEFAULT_MAX_BACKUP_BYTES,
    ) -> str | None:
        """Snapshot a regular file up to ``max_bytes`` into the undo backup directory."""
        try:
            target = Path(path)
            if not target.is_file():
                return None
            if target.stat().st_size > max_bytes:
                log.debug("Skipping undo backup for large file: %s", target)
                return None
            self._backup_dir.mkdir(parents=True, exist_ok=True)
            backup_path = self._backup_dir / f"{uuid4().hex}_{target.name}.bak"
            shutil.copy2(target, backup_path)
            return str(backup_path)
        except Exception as exc:
            log.debug("Could not create undo backup for '%s': %s", path, exc)
            return None

    def update_last_known_volume(self, new_level: int) -> int | None:
        """Store the new volume level and return the previously tracked level (if any)."""
        clamped = max(0, min(100, int(new_level)))
        with self._lock:
            prev = self._last_known_volume
            self._last_known_volume = clamped
            return prev

    def record(
        self,
        action_type: str,
        label: str,
        payload: dict[str, Any],
    ) -> UndoEntry:
        """Push a reversible action onto the stack, evicting the oldest if full."""
        entry = UndoEntry(
            id=uuid4().hex[:12],
            action_type=action_type,
            label=label,
            timestamp=time.time(),
            payload=dict(payload),
        )
        evicted_backup: str | None = None
        with self._lock:
            if self._stack.maxlen is not None and len(self._stack) >= self._stack.maxlen:
                evicted = self._stack.popleft()
                evicted_backup = evicted.payload.get("backup_path")
            self._stack.append(entry)
        if evicted_backup:
            _safe_unlink(evicted_backup)
        return entry

    def list_actions(self, limit: int = 10) -> list[dict[str, Any]]:
        """Return recent reversible actions ordered newest-first."""
        safe_limit = max(1, int(limit))
        with self._lock:
            items = list(reversed(self._stack))[:safe_limit]
        return [entry.to_dict() for entry in items]

    def clear(self) -> int:
        """Remove all queued undo entries and delete their backup files."""
        backups: list[str] = []
        with self._lock:
            count = len(self._stack)
            for entry in self._stack:
                bp = entry.payload.get("backup_path")
                if bp:
                    backups.append(str(bp))
            self._stack.clear()
        for bp in backups:
            _safe_unlink(bp)
        return count

    async def undo_last(self) -> dict[str, Any]:
        """Pop and revert the most recent reversible action."""
        with self._lock:
            if not self._stack:
                return {
                    "success": False,
                    "message": "Nothing to undo right now.",
                    "undone": None,
                    "remaining": 0,
                }
            entry = self._stack.pop()
            remaining = len(self._stack)

        ok, msg = await self._revert_entry(entry)
        return {
            "success": ok,
            "message": msg,
            "undone": entry.to_dict() if ok else None,
            "remaining": remaining,
        }

    async def _revert_entry(self, entry: UndoEntry) -> tuple[bool, str]:
        p = entry.payload
        atype = entry.action_type

        try:
            if atype == "create_file":
                target = Path(str(p.get("path", "")))
                existed_before = bool(p.get("existed_before", False))
                backup_path = p.get("backup_path")
                if existed_before and backup_path:
                    bp = Path(str(backup_path))
                    if not bp.exists():
                        return False, f"Backup for '{target.name}' is missing; cannot restore."
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(bp, target)
                    _safe_unlink(str(bp))
                    return True, f"Undid overwrite of '{target.name}' and restored previous content."
                if target.exists() and target.is_file():
                    target.unlink()
                    return True, f"Undid file creation: removed '{target.name}'."
                return False, f"File '{target.name}' no longer exists."

            if atype == "edit_file":
                target = Path(str(p.get("path", "")))
                backup_path = p.get("backup_path")
                if not backup_path:
                    return False, f"No backup available to undo edit on '{target.name}'."
                bp = Path(str(backup_path))
                if not bp.exists():
                    return False, f"Backup for '{target.name}' is missing; cannot restore."
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(bp, target)
                _safe_unlink(str(bp))
                return True, f"Undid edit on '{target.name}' and restored previous content."

            if atype in ("rename_file", "move_file"):
                src = Path(str(p.get("source_path", "")))
                dst = Path(str(p.get("destination_path", "")))
                if not dst.exists():
                    return False, f"Cannot undo {atype}: '{dst}' no longer exists."
                if src.exists():
                    return (
                        False,
                        f"Cannot undo {atype}: original path '{src}' already exists.",
                    )
                src.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(dst), str(src))
                verb = "rename" if atype == "rename_file" else "move"
                return True, f"Undid {verb}: restored '{src.name}' to '{src}'."

            if atype == "copy_file":
                dst = Path(str(p.get("destination_path", "")))
                is_dir = bool(p.get("is_dir", False))
                if not dst.exists():
                    return False, f"Copied item '{dst}' no longer exists."
                if is_dir or dst.is_dir():
                    shutil.rmtree(dst)
                else:
                    dst.unlink()
                return True, f"Undid copy: removed '{dst.name}'."

            if atype == "create_folder":
                raw_dirs = p.get("created_dirs") or [p.get("path", "")]
                dirs = [Path(str(d)) for d in raw_dirs if d]
                if not dirs:
                    return False, "No folder path recorded to undo."
                removed: list[str] = []
                for folder in dirs:
                    if not folder.exists():
                        continue
                    if not folder.is_dir():
                        return False, f"Cannot undo folder creation: '{folder}' is not a directory."
                    try:
                        folder.rmdir()
                        removed.append(folder.name)
                    except OSError:
                        return (
                            False,
                            f"Cannot remove folder '{folder.name}' because it is not empty (files exist inside).",
                        )
                if not removed:
                    return False, f"Folder '{dirs[0].name}' no longer exists."
                return True, f"Undid folder creation: removed '{', '.join(removed)}'."

            if atype == "delete_path":
                target = Path(str(p.get("path", "")))
                backup_path = p.get("backup_path")
                if not backup_path:
                    return False, f"No backup available to restore '{target.name}'."
                bp = Path(str(backup_path))
                if not bp.exists():
                    return False, f"Backup for '{target.name}' is missing; cannot restore."
                if target.exists():
                    return False, f"Cannot restore '{target.name}': path already exists."
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(bp, target)
                _safe_unlink(str(bp))
                return True, f"Undid deletion: restored '{target.name}'."

            if atype == "volume_change":
                from seyal_ai.tools.system.os_control.audio_power import VolumeControlTool

                vol_action = str(p.get("action", ""))
                tool = VolumeControlTool()
                if vol_action in ("mute", "unmute"):
                    revert_action = "unmute" if vol_action == "mute" else "mute"
                    res = await tool.execute(action=revert_action, _record_undo=False)
                    return res.success, f"Undid volume {vol_action} ({revert_action})." if res.success else res.output
                if vol_action == "step_up":
                    step = int(p.get("step", 5))
                    res = await tool.execute(action="step_down", step=step, _record_undo=False)
                    return res.success, f"Undid volume step up (~{step}%)." if res.success else res.output
                if vol_action == "step_down":
                    step = int(p.get("step", 5))
                    res = await tool.execute(action="step_up", step=step, _record_undo=False)
                    return res.success, f"Undid volume step down (~{step}%)." if res.success else res.output
                if vol_action == "set":
                    prev_level = p.get("previous_level")
                    if prev_level is None:
                        return (
                            False,
                            "Previous volume level was not tracked before this change, so it cannot be restored automatically.",
                        )
                    prev_int = int(prev_level)
                    res = await tool.execute(action="set", level=prev_int, _record_undo=False)
                    if res.success:
                        with self._lock:
                            self._last_known_volume = prev_int
                        return True, f"Undid volume change: restored to {prev_int}%."
                    return False, res.output
                return False, f"Unsupported volume undo action: '{vol_action}'."

            if atype == "brightness_change":
                from seyal_ai.services.telemetry.hardware import HardwareTelemetryMixin

                prev_level = p.get("previous_level")
                if prev_level is None:
                    return False, "Previous brightness level was not recorded."
                prev_int = int(prev_level)
                ok, msg = HardwareTelemetryMixin().set_screen_brightness(
                    prev_int, record_undo=False
                )
                if ok:
                    return True, f"Undid brightness change: restored to {prev_int}%."
                return False, msg

            return False, f"Unsupported undo action type: '{atype}'."
        except Exception as exc:
            log.warning("Undo failed for %s (%s): %s", entry.id, atype, exc)
            return False, f"Failed to undo '{entry.label}': {exc}"


_singleton_lock = threading.Lock()
_undo_stack_instance: UndoStackService | None = None


def get_undo_stack(backup_dir: Path | None = None) -> UndoStackService:
    """Return the global UndoStackService singleton."""
    global _undo_stack_instance
    with _singleton_lock:
        if _undo_stack_instance is None or (
            backup_dir is not None and _undo_stack_instance.backup_dir != Path(backup_dir)
        ):
            _undo_stack_instance = UndoStackService(backup_dir=backup_dir)
        return _undo_stack_instance


def reset_undo_stack(backup_dir: Path | None = None) -> UndoStackService:
    """Replace and return a fresh UndoStackService singleton (useful for tests)."""
    global _undo_stack_instance
    with _singleton_lock:
        _undo_stack_instance = UndoStackService(backup_dir=backup_dir)
        return _undo_stack_instance
