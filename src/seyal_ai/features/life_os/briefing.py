from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from seyal_ai.features.life_os.calendar import detect_conflicts
from seyal_ai.features.life_os.models import DailyBriefing


def _parse_event_dt(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            return None
    return None


def _format_event_line(event: dict[str, Any]) -> str:
    start = _parse_event_dt(event.get("start_time"))
    end = _parse_event_dt(event.get("end_time"))
    title = str(event.get("title", "Untitled Event"))
    if start is None:
        return f"- {title}"
    if end is not None and end > start:
        mins = int((end - start).total_seconds() // 60)
        return f"- {start.strftime('%I:%M %p')}: {title} ({mins}m)"
    return f"- {start.strftime('%I:%M %p')}: {title}"


def synthesize_morning_briefing(
    calendar_events: list[dict[str, Any]],
    email_items: list[dict[str, Any]],
    *,
    location: str = "",
    weather_forecast: str | None = None,
    completed_tasks: list[str] | None = None,
    rollover_tasks: list[str] | None = None,
    reference_now: datetime | None = None,
) -> DailyBriefing:
    """Synthesize a morning briefing from real calendar and email inputs."""
    now = reference_now or datetime.now()
    today = now.date()
    tomorrow = today + timedelta(days=1)

    conflicts = detect_conflicts(calendar_events)

    today_events: list[tuple[datetime, dict[str, Any]]] = []
    tomorrow_events: list[tuple[datetime, dict[str, Any]]] = []
    for event in calendar_events:
        start = _parse_event_dt(event.get("start_time"))
        if start is None:
            today_events.append((datetime.min, event))
        elif start.date() == tomorrow:
            tomorrow_events.append((start, event))
        else:
            today_events.append((start, event))

    today_events.sort(key=lambda pair: pair[0])
    tomorrow_events.sort(key=lambda pair: pair[0])

    schedule_lines = [_format_event_line(ev) for _, ev in today_events]
    if conflicts:
        schedule_lines.insert(0, f"Warning: {len(conflicts)} overlapping schedule conflict(s) detected")

    schedule_str = "\n".join(schedule_lines) if schedule_lines else "No scheduled events"

    urgent_emails = [
        str(item.get("subject", ""))
        for item in email_items
        if item.get("category") == "URGENT" and item.get("subject")
    ]
    action_emails = [
        str(item.get("subject", ""))
        for item in email_items
        if item.get("category") == "ACTION_REQUIRED" and item.get("subject")
    ]

    high_priority_tasks: list[str] = [subj[:80] for subj in urgent_emails[:3]]
    if len(high_priority_tasks) < 3:
        for subj in action_emails:
            if subj[:80] not in high_priority_tasks:
                high_priority_tasks.append(subj[:80])
            if len(high_priority_tasks) >= 3:
                break
    if not high_priority_tasks and today_events:
        high_priority_tasks = [str(ev.get("title", "Scheduled Event"))[:80] for _, ev in today_events[:3]]

    resolved_weather = (weather_forecast or "").strip()
    if not resolved_weather:
        resolved_weather = f"Unavailable offline ({location})" if location else "Unavailable (offline mode)"

    tomorrow_schedule = [_format_event_line(ev).lstrip("- ") for _, ev in tomorrow_events]

    return DailyBriefing(
        briefing_id=f"briefing_{now.strftime('%Y%m%d')}",
        date=now,
        briefing_type="morning",
        weather_forecast=resolved_weather,
        schedule_breakdown=schedule_str,
        high_priority_tasks=high_priority_tasks[:3],
        urgent_emails=urgent_emails[:5],
        completed_tasks=list(completed_tasks or []),
        rollover_tasks=list(rollover_tasks or []),
        tomorrow_schedule=tomorrow_schedule,
    )


def synthesize_evening_briefing(
    calendar_events: list[dict[str, Any]],
    email_items: list[dict[str, Any]],
    *,
    completed_tasks: list[str] | None = None,
    rollover_tasks: list[str] | None = None,
    reference_now: datetime | None = None,
) -> DailyBriefing:
    """Synthesize an evening reflection briefing from real calendar and email inputs."""
    now = reference_now or datetime.now()
    tomorrow = now.date() + timedelta(days=1)

    tomorrow_events: list[tuple[datetime, dict[str, Any]]] = []
    for event in calendar_events:
        start = _parse_event_dt(event.get("start_time"))
        if start is not None and start.date() == tomorrow:
            tomorrow_events.append((start, event))
    tomorrow_events.sort(key=lambda pair: pair[0])

    urgent_emails = [
        str(item.get("subject", ""))
        for item in email_items
        if item.get("category") == "URGENT" and item.get("subject")
    ]
    tomorrow_schedule = [_format_event_line(ev).lstrip("- ") for _, ev in tomorrow_events]

    return DailyBriefing(
        briefing_id=f"briefing_evening_{now.strftime('%Y%m%d')}",
        date=now,
        briefing_type="evening",
        weather_forecast="",
        schedule_breakdown="",
        high_priority_tasks=[subj[:80] for subj in urgent_emails[:3]],
        urgent_emails=urgent_emails,
        completed_tasks=list(completed_tasks or []),
        rollover_tasks=list(rollover_tasks or []),
        tomorrow_schedule=tomorrow_schedule,
    )
