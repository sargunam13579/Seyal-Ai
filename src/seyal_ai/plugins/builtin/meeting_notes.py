"""
Seyal AI Built-In Plugin: Meeting Notes & Action-Item Transcriber.
"""

from __future__ import annotations

import datetime
import json
import uuid
from pathlib import Path
from typing import Any

PLUGIN_META = {
    "id": "meeting_notes",
    "name": "Meeting Notes",
    "description": "Record timestamped meeting transcripts, extract action items, and export Markdown summaries.",
    "version": "1.0.0",
    "category": "plugins",
    "keywords": ["meeting", "notes", "transcript", "action items"],
}

TOOL_SCHEMA = {
    "name": "manage_meeting_notes",
    "description": "Start, append, list, summarize, or export timestamped meeting notes and action items.",
    "parameters": {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["start", "append", "summarize", "list", "export"],
                "description": "Meeting notes operation.",
            },
            "title": {"type": "string", "description": "Meeting title (for start)."},
            "text": {"type": "string", "description": "Spoken note or transcript line (for append)."},
            "speaker": {"type": "string", "description": "Speaker name (default: Speaker)."},
            "meeting_id": {"type": "string", "description": "Meeting ID (defaults to latest meeting)."},
        },
        "required": ["action"],
    },
}

_ACTION_HINTS = ("todo", "action", "will ", "need to", "pannanum", "follow up", "deadline", "send ")


def _meetings_dir(override: str | None = None) -> Path:
    base = Path(override) if override else (Path.home() / ".seyal_ai" / "meetings")
    base.mkdir(parents=True, exist_ok=True)
    return base


def _load_meeting(mdir: Path, meeting_id: str | None) -> tuple[Path | None, dict[str, Any] | None]:
    if meeting_id:
        p = mdir / f"{meeting_id}.json"
        if p.exists():
            return p, json.loads(p.read_text(encoding="utf-8"))
        return None, None
    files = sorted(mdir.glob("*.json"), key=lambda f: f.stat().st_mtime, reverse=True)
    if not files:
        return None, None
    return files[0], json.loads(files[0].read_text(encoding="utf-8"))


def _extract_action_items(entries: list[dict[str, str]]) -> list[str]:
    items: list[str] = []
    for entry in entries:
        line = str(entry.get("text") or "").strip()
        if line and any(hint in line.lower() for hint in _ACTION_HINTS):
            items.append(f"- [{entry.get('speaker', 'Speaker')}] {line}")
    return items


def run(
    action: str = "list",
    title: str = "",
    text: str = "",
    speaker: str = "Speaker",
    meeting_id: str | None = None,
    storage_dir: str | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    act = (action or "list").strip().lower()
    mdir = _meetings_dir(storage_dir)

    if act == "start":
        mid = f"mtg_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:4]}"
        data = {
            "id": mid,
            "title": (title or "Untitled Meeting").strip(),
            "created_at": datetime.datetime.now().isoformat(timespec="seconds"),
            "entries": [],
        }
        (mdir / f"{mid}.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
        return {"success": True, "message": f"Started meeting '{data['title']}' ({mid}).", "meeting": data}

    if act == "list":
        meetings = []
        for f in sorted(mdir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:15]:
            raw = json.loads(f.read_text(encoding="utf-8"))
            meetings.append({
                "id": raw.get("id", f.stem),
                "title": raw.get("title", f.stem),
                "entries_count": len(raw.get("entries") or []),
                "created_at": raw.get("created_at", ""),
            })
        return {
            "success": True,
            "message": f"Found {len(meetings)} meeting note(s).",
            "meetings": meetings,
        }

    path, data = _load_meeting(mdir, meeting_id)
    if path is None or data is None:
        return {"success": False, "message": "No meeting found. Start one first."}

    if act == "append":
        if not text.strip():
            return {"success": False, "message": "Parameter 'text' is required for append."}
        entry = {
            "time": datetime.datetime.now().strftime("%H:%M:%S"),
            "speaker": (speaker or "Speaker").strip(),
            "text": text.strip(),
        }
        data.setdefault("entries", []).append(entry)
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        return {
            "success": True,
            "message": f"Added note to '{data['title']}'.",
            "entry": entry,
            "meeting_id": data["id"],
        }

    entries = data.get("entries") or []
    actions = _extract_action_items(entries)
    md_lines = [
        f"# {data.get('title', 'Meeting Notes')}",
        f"- **Meeting ID**: `{data.get('id')}`",
        f"- **Created**: {data.get('created_at', '')}",
        f"- **Entries**: {len(entries)}",
        "",
        "## Action Items",
        *(actions if actions else ["- No explicit action items detected."]),
        "",
        "## Transcript",
        *(f"- `{e.get('time', '')}` **{e.get('speaker', 'Speaker')}**: {e.get('text', '')}" for e in entries),
    ]
    markdown = "\n".join(md_lines)

    if act == "export":
        out_path = mdir / f"{data['id']}.md"
        out_path.write_text(markdown, encoding="utf-8")
        return {
            "success": True,
            "message": f"Exported meeting notes to '{out_path}'.",
            "export_path": str(out_path),
            "action_items": actions,
        }

    return {
        "success": True,
        "message": markdown,
        "meeting_id": data["id"],
        "action_items": actions,
        "entries_count": len(entries),
    }
