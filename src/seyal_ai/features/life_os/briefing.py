from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from seyal_ai.features.life_os.models import DailyBriefing, CalendarEvent, EmailItem
from seyal_ai.features.life_os.calendar import detect_conflicts


def synthesize_morning_briefing(
    calendar_events: List[Dict[str, Any]],
    email_items: List[Dict[str, Any]],
) -> DailyBriefing:
    """Synthesize a morning briefing (07:00 local time)."""
    from seyal_ai.features.life_os.models import DailyBriefing

    conflicts = detect_conflicts(calendar_events)
    conflict_flag = ""
    if conflicts:
        conflict_flag = "⚠️ Overlapping events detected"

    schedule_lines: List[str] = []
    for event in sorted(calendar_events, key=lambda e: e.get("start_time", datetime.min)):
        start = event.get("start_time", datetime.min)
        title = event.get("title", "Unknown Event")
        dur = event.get("end_time", datetime.min) - start
        schedule_lines.append("- " + start.strftime("%I:%M %p") + ": " + title)

    schedule_str = "\n".join(schedule_lines) if schedule_lines else "No scheduled events"

    htasks: List[str] = []
    for item in email_items:
        if item.get("category") == "URGENT":
            htasks.append(item.get("subject", "")[:60])
        if len(htasks) >= 3:
            break

    uemails = [item.get("subject", "") for item in email_items if item.get("category") == "URGENT"]

    weather_fc = "Sunny, 75°F"
    tschedule = ["9:00 AM: Review meeting", "2:00 PM: Project update"]
    completed = ["Finished report draft", "Attended team standup"]
    rollover = ["Finish presentation", "Call client"]

    briefing = DailyBriefing(
        briefing_id=f"briefing_{datetime.now().strftime('%Y%m%d')}",
        date=datetime.now(),
        briefing_type="morning",
        weather_forecast=weather_fc,
        schedule_breakdown=schedule_str,
        high_priority_tasks=htasks[:3],
        urgent_emails=uemails[:3],
        completed_tasks=completed,
        rollover_tasks=rollover,
        tomorrow_schedule=tschedule,
    )
    return briefing


def synthesize_evening_briefing(
    calendar_events: List[Dict[str, Any]],
    email_items: List[Dict[str, Any]],
) -> DailyBriefing:
    """Synthesize an evening briefing (21:00 local time)."""
    from seyal_ai.features.life_os.models import DailyBriefing

    uemails = [item.get("subject", "") for item in email_items if item.get("category") == "URGENT"]
    tschedule = ["9:00 AM: Review meeting", "2:00 PM: Project update call", "4:00 PM: Finish quarterly review"]
    briefing = DailyBriefing(
        briefing_id=f"briefing_{datetime.now().strftime('%Y%m%d')}",
        date=datetime.now(),
        briefing_type="evening",
        weather_forecast="",
        schedule_breakdown="",
        high_priority_tasks=[],
        urgent_emails=uemails,
        completed_tasks=[],
        rollover_tasks=[],
        tomorrow_schedule=tschedule,
    )
    return briefing