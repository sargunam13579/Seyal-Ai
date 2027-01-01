"""
Seyal AI Built-In Plugin: Personal Knowledge Notes Vault (Markdown).
"""

from __future__ import annotations

import datetime
import re
from pathlib import Path
from typing import Any

PLUGIN_META = {
    "id": "knowledge_notes",
    "name": "Knowledge Vault",
    "description": "Save, read, search, and list tagged Markdown notes in a local second-brain vault.",
    "version": "1.0.0",
    "category": "plugins",
    "keywords": ["knowledge note", "vault note", "second brain", "markdown note"],
}

TOOL_SCHEMA = {
    "name": "manage_knowledge_vault",
    "description": "Write, read, search, or list local Markdown notes in Seyal AI's knowledge vault.",
    "parameters": {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["write", "read", "search", "list"]},
            "title": {"type": "string", "description": "Note title."},
            "content": {"type": "string", "description": "Markdown content (for write)."},
            "tags": {"type": "string", "description": "Comma-separated tags (optional)."},
            "query": {"type": "string", "description": "Search keyword (for search)."},
        },
        "required": ["action"],
    },
}


def _vault_dir(override: str | None = None) -> Path:
    base = Path(override) if override else (Path.home() / ".seyal_ai" / "vault")
    base.mkdir(parents=True, exist_ok=True)
    return base


def _slug(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_") or "note"


def run(
    action: str = "list",
    title: str = "",
    content: str = "",
    tags: str = "",
    query: str = "",
    vault_dir: str | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    act = (action or "list").strip().lower()
    vdir = _vault_dir(vault_dir)

    if act == "write":
        if not title.strip() or not content.strip():
            return {"success": False, "message": "Both 'title' and 'content' are required."}
        note_path = vdir / f"{_slug(title)}.md"
        tag_list = [t.strip() for t in (tags or "").split(",") if t.strip()]
        front = [
            "---",
            f"title: {title.strip()}",
            f"updated: {datetime.datetime.now().isoformat(timespec='seconds')}",
            f"tags: [{', '.join(tag_list)}]",
            "---",
            "",
        ]
        note_path.write_text("\n".join(front) + content.strip() + "\n", encoding="utf-8")
        return {"success": True, "message": f"Saved note '{title.strip()}' to vault.", "path": str(note_path)}

    if act == "read":
        if not title.strip():
            return {"success": False, "message": "Parameter 'title' is required."}
        note_path = vdir / f"{_slug(title)}.md"
        if not note_path.exists():
            return {"success": False, "message": f"Note '{title}' not found in vault."}
        text = note_path.read_text(encoding="utf-8")
        return {"success": True, "message": text, "path": str(note_path)}

    if act == "search":
        q = (query or title or "").strip().lower()
        if not q:
            return {"success": False, "message": "Parameter 'query' is required."}
        hits = []
        for f in sorted(vdir.glob("*.md")):
            txt = f.read_text(encoding="utf-8")
            if q in f.stem.lower() or q in txt.lower():
                hits.append({"note": f.stem, "path": str(f), "preview": txt[:140].replace("\n", " ")})
        return {"success": True, "message": f"Found {len(hits)} matching note(s).", "results": hits}

    notes = [{"note": f.stem, "path": str(f)} for f in sorted(vdir.glob("*.md"))]
    return {"success": True, "message": f"Vault contains {len(notes)} note(s).", "notes": notes}
