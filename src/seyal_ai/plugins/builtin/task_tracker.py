"""
Seyal AI Built-In Plugin: Local Kanban Task Board Tracker.
"""

from __future__ import annotations

import datetime
import json
import uuid
from pathlib import Path
from typing import Any

PLUGIN_META = {
    "id": "task_tracker",
    "name": "Task Board",
    "description": "Manage a local Kanban/todo board (todo, doing, done) persisted as JSON.",
    "version": "1.0.0",
    "category": "plugins",
    "keywords": ["task board", "kanban", "todo", "add task"],
}

TOOL_SCHEMA = {
    "name": "manage_task_board",
    "description": "Add, list, move (todo/doing/done), or delete tasks on the local Kanban board.",
    "parameters": {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["add", "list", "move", "delete"]},
            "title": {"type": "string", "description": "Task title (for add)."},
            "task_id": {"type": "string", "description": "Task ID (for move/delete)."},
            "status": {"type": "string", "enum": ["todo", "doing", "done"]},
            "priority": {"type": "string", "enum": ["low", "medium", "high"]},
        },
        "required": ["action"],
    },
}

_VALID_STATUSES = ("todo", "doing", "done")


def _board_path(override: str | None = None) -> Path:
    p = Path(override) if override else (Path.home() / ".seyal_ai" / "tasks_board.json")
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _load(p: Path) -> list[dict[str, Any]]:
    if not p.exists():
        return []
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        return raw if isinstance(raw, list) else []
    except Exception:
        return []


def _save(p: Path, tasks: list[dict[str, Any]]) -> None:
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(tasks, indent=2), encoding="utf-8")
    tmp.replace(p)


def run(
    action: str = "list",
    title: str = "",
    task_id: str = "",
    status: str = "todo",
    priority: str = "medium",
    board_path: str | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    act = (action or "list").strip().lower()
    bp = _board_path(board_path)
    tasks = _load(bp)

    if act == "add":
        if not title.strip():
            return {"success": False, "message": "Parameter 'title' is required."}
        st = status if status in _VALID_STATUSES else "todo"
        item = {
            "id": f"task_{uuid.uuid4().hex[:6]}",
            "title": title.strip(),
            "status": st,
            "priority": priority if priority in ("low", "medium", "high") else "medium",
            "created_at": datetime.datetime.now().isoformat(timespec="seconds"),
        }
        tasks.append(item)
        _save(bp, tasks)
        return {"success": True, "message": f"Added task '{item['title']}' ({item['id']}) to {st}.", "task": item}

    if act == "move":
        target_st = status if status in _VALID_STATUSES else "done"
        for t in tasks:
            if t.get("id") == task_id:
                t["status"] = target_st
                _save(bp, tasks)
                return {"success": True, "message": f"Moved '{t['title']}' to {target_st}.", "task": t}
        return {"success": False, "message": f"Task '{task_id}' not found."}

    if act == "delete":
        remaining = [t for t in tasks if t.get("id") != task_id]
        if len(remaining) == len(tasks):
            return {"success": False, "message": f"Task '{task_id}' not found."}
        _save(bp, remaining)
        return {"success": True, "message": f"Deleted task '{task_id}'."}

    grouped = {st: [t for t in tasks if t.get("status") == st] for st in _VALID_STATUSES}
    return {
        "success": True,
        "message": f"Board has {len(tasks)} task(s) (todo={len(grouped['todo'])}, doing={len(grouped['doing'])}, done={len(grouped['done'])}).",
        "total": len(tasks),
        "board": grouped,
    }
