"""
Seyal AI Built-In Plugin: Google Workspace & ICS Calendar Hub.
"""

from __future__ import annotations

import datetime
import re
import uuid
import webbrowser
from pathlib import Path
from typing import Any

PLUGIN_META = {
    "id": "workspace_briefing",
    "name": "Google Workspace Hub",
    "description": "Quick-launch Google Docs/Sheets/Slides/Drive/Calendar and generate local .ics invites.",
    "version": "1.0.0",
    "category": "plugins",
    "keywords": ["google docs", "google sheets", "google slides", "drive", "calendar", "ics"],
}

TOOL_SCHEMA = {
    "name": "google_workspace_hub",
    "description": "Open Google Workspace apps or generate a standard RFC-5545 .ics calendar event file.",
    "parameters": {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": [
                    "open_doc",
                    "open_sheet",
                    "open_slide",
                    "open_drive",
                    "open_calendar",
                    "create_calendar_event",
                ],
            },
            "title": {"type": "string", "description": "Event title (for create_calendar_event)."},
            "start_iso": {"type": "string", "description": "Event start ISO timestamp (e.g. 2027-01-03T10:00:00)."},
            "duration_minutes": {"type": "integer", "description": "Event duration in minutes (default: 60)."},
            "notes": {"type": "string", "description": "Optional event description."},
            "open_browser": {"type": "boolean", "description": "Open URL in default browser."},
        },
        "required": ["action"],
    },
}

_SHORTCUT_URLS = {
    "open_doc": "https://docs.new",
    "open_sheet": "https://sheets.new",
    "open_slide": "https://slides.new",
    "open_drive": "https://drive.google.com/drive/my-drive",
    "open_calendar": "https://calendar.google.com/calendar/u/0/r",
}


def _ics_stamp(dt: datetime.datetime) -> str:
    return dt.strftime("%Y%m%dT%H%M%S")


def run(
    action: str = "open_doc",
    title: str = "",
    start_iso: str = "",
    duration_minutes: int = 60,
    notes: str = "",
    open_browser: bool = False,
    calendar_dir: str | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    act = (action or "open_doc").strip().lower()

    if act in _SHORTCUT_URLS:
        url = _SHORTCUT_URLS[act]
        opened = False
        if open_browser:
            try:
                opened = bool(webbrowser.open(url))
            except Exception:
                opened = False
        return {
            "success": True,
            "message": f"Google Workspace link ready: {url}",
            "url": url,
            "opened": opened,
        }

    if act == "create_calendar_event":
        ev_title = (title or "Seyal AI Event").strip()
        try:
            start_dt = (
                datetime.datetime.fromisoformat(start_iso.replace("Z", "+00:00"))
                if start_iso
                else datetime.datetime.now() + datetime.timedelta(hours=1)
            )
        except Exception:
            return {"success": False, "message": f"Invalid ISO timestamp: '{start_iso}'."}
        dur = max(5, int(duration_minutes or 60))
        end_dt = start_dt + datetime.timedelta(minutes=dur)
        uid = f"{uuid.uuid4().hex}@seyal.ai"
        ics = "\r\n".join([
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "PRODID:-//Seyal AI//Workspace Hub//EN",
            "BEGIN:VEVENT",
            f"UID:{uid}",
            f"DTSTAMP:{_ics_stamp(datetime.datetime.now())}",
            f"DTSTART:{_ics_stamp(start_dt)}",
            f"DTEND:{_ics_stamp(end_dt)}",
            f"SUMMARY:{ev_title}",
            f"DESCRIPTION:{(notes or '').replace(chr(10), ' ')}",
            "END:VEVENT",
            "END:VCALENDAR",
            "",
        ])
        out_dir = Path(calendar_dir) if calendar_dir else (Path.home() / ".seyal_ai" / "calendar")
        out_dir.mkdir(parents=True, exist_ok=True)
        slug = re.sub(r"[^a-z0-9]+", "_", ev_title.lower()).strip("_") or "event"
        out_path = out_dir / f"{slug}_{uid[:6]}.ics"
        out_path.write_text(ics, encoding="utf-8")
        return {
            "success": True,
            "message": f"Created calendar invite '{ev_title}' at '{out_path}'.",
            "ics_path": str(out_path),
            "title": ev_title,
        }

    return {"success": False, "message": f"Unknown Google Workspace action: '{act}'."}
