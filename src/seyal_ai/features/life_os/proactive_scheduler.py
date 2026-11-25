from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from seyal_ai.features.life_os.models import DailyBriefing, VaultRecord
from seyal_ai.features.life_os.calendar import detect_conflicts
from seyal_ai.utils.logging import get_logger

log = get_logger("life_os.proactive_scheduler")


class ProactiveScheduler:
    """Background event monitor triggering proactive reminders and notifications."""
    
    def __init__(
        self,
        dnd_window_start: int = 22,  # 10 PM
        dnd_window_end: int = 7,  # 7 AM
        max_notifications_per_30min: int = 1,
    ):
        self.dnd_window_start = dnd_window_start
        self.dnd_window_end = dnd_window_end
        self.max_notifications_per_30min = max_notifications_per_30min
        self.last_notification_time: Optional[datetime] = None
        self.notification_count_30min: int = 0
    
    def is_dnd_active(self, current_time: Optional[datetime] = None) -> bool:
        """Check if Do Not Disturb mode is active."""
        if current_time is None:
            current_time = datetime.now()
        hour = current_time.hour
        # Handle overnight DND window (e.g., 22:00 to 07:00)
        if self.dnd_window_start > self.dnd_window_end:
            is_dnd = hour >= self.dnd_window_start or hour < self.dnd_window_end
        else:
            is_dnd = self.dnd_window_start <= hour < self.dnd_window_end
        log.debug("DND check at %d:00 -> %s", hour, "active" if is_dnd else "inactive")
        return is_dnd
    
    def should_notify(self, urgent: bool = False) -> bool:
        """Determine if a notification should be sent."""
        if urgent:
            return True
        if self.is_dnd_active():
            log.debug("DND active, suppressing non-urgent notification")
            return False
        if self.last_notification_time:
            elapsed = datetime.now() - self.last_notification_time
            if elapsed < timedelta(minutes=30):
                if self.notification_count_30min >= self.max_notifications_per_30min:
                    log.debug("Rate limit: %d notifications in 30min", self.notification_count_30min)
                    return False
        self.last_notification_time = datetime.now()
        self.notification_count_30min += 1
        if self.notification_count_30min > self.max_notifications_per_30min:
            self.notification_count_30min = 0
        log.debug("Notification allowed (urgent=%s)", urgent)
        return True
    
    def trigger_morning_briefing(self, manager: Any) -> Optional[DailyBriefing]:
        """Trigger the morning briefing if outside DND window."""
        if not self.is_dnd_active():
            log.info("Triggering morning briefing outside DND window")
            # In a real implementation, this would call the manager
            return None
        log.debug("DND active, morning briefing deferred")
        return None
    
    def trigger_evening_reflection(self, manager: Any) -> Optional[DailyBriefing]:
        """Trigger the evening reflection if outside DND window."""
        if not self.is_dnd_active():
            log.info("Triggering evening reflection outside DND window")
            return None
        log.debug("DND active, evening reflection deferred")
        return None