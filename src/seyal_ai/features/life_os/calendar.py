from __future__ import annotations

import json
import secrets
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

from seyal_ai.features.life_os.models import CalendarEvent
from seyal_ai.utils.logging import get_logger

log = get_logger("life_os.calendar")


def _serialize_event(event: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in event.items():
        if isinstance(v, datetime):
            out[k] = v.isoformat()
        else:
            out[k] = v
    return out


def _deserialize_event(event: dict[str, Any]) -> dict[str, Any]:
    out = dict(event)
    for dt_key in ("start_time", "end_time"):
        val = out.get(dt_key)
        if isinstance(val, str):
            try:
                out[dt_key] = datetime.fromisoformat(val)
            except ValueError:
                pass
    return out


class CalendarProvider:
    """Abstract base class for calendar providers."""

    def get_events(self, start: datetime, end: datetime) -> list[dict[str, Any]]:
        raise NotImplementedError("Subclasses must implement get_events")

    def add_event(self, event: dict[str, Any]) -> str:
        raise NotImplementedError("Subclasses must implement add_event")

    def update_event(self, event_id: str, updates: dict[str, Any]) -> None:
        raise NotImplementedError("Subclasses must implement update_event")

    def delete_event(self, event_id: str) -> None:
        raise NotImplementedError("Subclasses must implement delete_event")


class LocalCalendar(CalendarProvider):
    """Local-first calendar with optional atomic JSON persistence across restarts."""

    def __init__(self, storage_path: str | Path | None = None) -> None:
        self._storage_path = Path(storage_path).expanduser().resolve() if storage_path else None
        self._events: list[dict[str, Any]] = []
        self._initialized = False

    @classmethod
    def open_default(cls) -> LocalCalendar:
        """Open the default persistent Life OS calendar under the Seyal AI data directory."""
        from seyal_ai.core.config import get_settings

        cal = cls(storage_path=get_settings().resolved_data_dir / "life_os_calendar.json")
        cal.initialize()
        return cal

    def initialize(self) -> None:
        """Initialize the calendar and load persisted events if a storage path is configured."""
        if self._initialized:
            return
        if self._storage_path and self._storage_path.exists():
            try:
                raw = json.loads(self._storage_path.read_text(encoding="utf-8"))
                items = raw.get("events", []) if isinstance(raw, dict) else []
                self._events = [_deserialize_event(ev) for ev in items if isinstance(ev, dict)]
            except Exception as err:
                log.warning("Could not load persisted calendar '%s': %s", self._storage_path, err)
                self._events = []
        self._initialized = True
        log.info("Local calendar initialized (%d events)", len(self._events))

    def _save(self) -> None:
        if not self._storage_path:
            return
        try:
            self._storage_path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "version": "1.0",
                "events": [_serialize_event(ev) for ev in self._events],
            }
            tmp = self._storage_path.with_suffix(f".tmp.{secrets.token_hex(4)}")
            tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            tmp.replace(self._storage_path)
        except Exception as err:
            log.warning("Failed to persist calendar to '%s': %s", self._storage_path, err)

    def list_all_events(self) -> list[dict[str, Any]]:
        if not self._initialized:
            self.initialize()
        return list(self._events)

    def get_events(self, start: datetime, end: datetime) -> list[dict[str, Any]]:
        if not self._initialized:
            self.initialize()
        result: list[dict[str, Any]] = []
        for event in self._events:
            event_start = event.get("start_time", datetime.min)
            event_end = event.get("end_time", datetime.min)
            if event_start <= end and event_end >= start:
                result.append(event)
        return result

    def add_event(self, event: dict[str, Any]) -> str:
        if not self._initialized:
            self.initialize()
        normalized = _deserialize_event(event)
        event_id = normalized.get("event_id")
        if not event_id:
            event_id = f"ev_{uuid4().hex[:12]}"
            normalized["event_id"] = event_id
        self._events.append(normalized)
        self._save()
        return str(event_id)

    def update_event(self, event_id: str, updates: dict[str, Any]) -> None:
        if not self._initialized:
            self.initialize()
        for event in self._events:
            if event.get("event_id") == event_id:
                event.update(_deserialize_event(updates))
                self._save()
                break

    def delete_event(self, event_id: str) -> None:
        if not self._initialized:
            self.initialize()
        before = len(self._events)
        self._events = [e for e in self._events if e.get("event_id") != event_id]
        if len(self._events) != before:
            self._save()

    def create_event(
        self, title: str, start: datetime, end: datetime, **details: Any
    ) -> CalendarEvent:
        """Create and persist a local calendar event."""
        event = CalendarEvent(
            event_id=str(details.pop("event_id", f"ev_{uuid4().hex}")),
            title=title,
            start_time=start,
            end_time=end,
            **details,
        )
        self.add_event(event.model_dump())
        return event

    def create_recurring_event(
        self,
        title: str,
        start: datetime,
        recurrence: str = "weekly",
        count: int = 1,
        **details: Any,
    ) -> CalendarEvent:
        """Create recurring events and return the first occurrence."""
        if count < 1:
            raise ValueError("count must be at least one")
        normalized = recurrence.lower()
        if normalized not in {"daily", "weekly"}:
            raise ValueError("recurrence must be 'daily' or 'weekly'")
        interval = timedelta(days=1 if normalized == "daily" else 7)
        duration = details.pop("duration", timedelta(hours=1))
        first: CalendarEvent | None = None
        for occurrence in range(count):
            event_start = start + interval * occurrence
            event = self.create_event(
                title,
                event_start,
                event_start + duration,
                recurrence_rule=f"FREQ={normalized.upper()};COUNT={count}",
                **details,
            )
            if first is None:
                first = event
        assert first is not None
        return first

    def get_event(self, event_id: str) -> CalendarEvent | None:
        if not self._initialized:
            self.initialize()
        for event in self._events:
            if event.get("event_id") == event_id:
                return CalendarEvent.model_validate(event)
        return None


def detect_conflicts(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Detect overlapping events in a list."""
    conflicts: list[dict[str, Any]] = []
    sorted_events = sorted(events, key=lambda e: e.get("start_time", datetime.min))

    for i in range(len(sorted_events)):
        for j in range(i + 1, len(sorted_events)):
            ev_i = sorted_events[i]
            ev_j = sorted_events[j]
            start_i = ev_i.get("start_time", datetime.min)
            end_i = ev_i.get("end_time", datetime.min)
            start_j = ev_j.get("start_time", datetime.min)
            end_j = ev_j.get("end_time", datetime.min)

            if end_i > start_j and start_i < end_j:
                conflicts.append(
                    {
                        "event_id_i": ev_i.get("event_id", "unknown"),
                        "event_id_j": ev_j.get("event_id", "unknown"),
                        "severity": "high" if end_i - start_i > timedelta(hours=2) else "medium",
                    }
                )

    return conflicts
