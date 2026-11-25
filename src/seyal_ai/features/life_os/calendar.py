from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional
from uuid import uuid4

from seyal_ai.features.life_os.models import CalendarEvent
from seyal_ai.utils.logging import get_logger

log = get_logger("life_os.calendar")


class CalendarProvider:
    """Abstract base class for calendar providers."""
    
    def get_events(self, start: datetime, end: datetime) -> List[Dict[str, Any]]:
        raise NotImplementedError("Subclasses must implement get_events")
    
    def add_event(self, event: Dict[str, Any]) -> str:
        raise NotImplementedError("Subclasses must implement add_event")
    
    def update_event(self, event_id: str, updates: Dict[str, Any]) -> None:
        raise NotImplementedError("Subclasses must implement update_event")
    
    def delete_event(self, event_id: str) -> None:
        raise NotImplementedError("Subclasses must implement delete_event")


class LocalCalendar(CalendarProvider):
    """Local calendar with zero internet dependency using in-memory storage."""
    
    def __init__(self):
        self._events: List[Dict[str, Any]] = []
        self._initialized = False
    
    def initialize(self) -> None:
        """Initialize the calendar."""
        self._initialized = True
        log.info("Local calendar initialized")
    
    def get_events(self, start: datetime, end: datetime) -> List[Dict[str, Any]]:
        if not self._initialized:
            self.initialize()
        result: List[Dict[str, Any]] = []
        for event in self._events:
            event_start = event.get("start_time", datetime.min)
            event_end = event.get("end_time", datetime.min)
            if event_start <= end and event_end >= start:
                result.append(event)
        return result
    
    def add_event(self, event: Dict[str, Any]) -> str:
        if not self._initialized:
            self.initialize()
        self._events.append(event)
        event_id = event.get("event_id")
        if not event_id:
            event_id = f"ev_{len(self._events)}"
            event["event_id"] = event_id
        return event_id
    
    def update_event(self, event_id: str, updates: Dict[str, Any]) -> None:
        if not self._initialized:
            return
        for event in self._events:
            if event.get("event_id") == event_id:
                event.update(updates)
                break
    
    def delete_event(self, event_id: str) -> None:
        if not self._initialized:
            return
        self._events = [e for e in self._events if e.get("event_id") != event_id]

    def create_event(self, title: str, start: datetime, end: datetime, **details: Any) -> CalendarEvent:
        """Create and store a local calendar event."""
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
        self, title: str, start: datetime, recurrence: str = "weekly", count: int = 1,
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
        first = None
        for occurrence in range(count):
            event_start = start + interval * occurrence
            event = self.create_event(
                title, event_start, event_start + duration,
                recurrence_rule=f"FREQ={normalized.upper()};COUNT={count}", **details,
            )
            if first is None:
                first = event
        return first

    def get_event(self, event_id: str) -> Optional[CalendarEvent]:
        if not self._initialized:
            return None
        for event in self._events:
            if event.get("event_id") == event_id:
                return CalendarEvent.model_validate(event)
        return None


def detect_conflicts(events: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Detect overlapping events in a list.
    
    Args:
        events: List of events with start_time and end_time fields
        
    Returns:
        List of conflict dicts with event_ids and severity
    """
    conflicts: List[Dict[str, Any]] = []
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
                conflicts.append({
                    "event_id_i": ev_i.get("event_id", "unknown"),
                    "event_id_j": ev_j.get("event_id", "unknown"),
                    "severity": "high" if end_i - start_i > timedelta(hours=2) else "medium"
                })
    
    return conflicts
