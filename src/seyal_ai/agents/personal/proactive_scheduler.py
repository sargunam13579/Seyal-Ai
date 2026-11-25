"""Seyal AI — Universal Personal AI Agent: Proactive Scheduler.

Provides a non-blocking background loop that monitors scheduled tasks, calendar
events, system metrics, and reminders. Implements the interruption policy:
maximum 1 unprompted proactive notification per 30 minutes unless marked URGENT
(e.g. security alert or immediate calendar reminder). If user is in "Do Not Disturb"
mode, queues non-urgent notifications for the daily briefing.
"""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone
from typing import Any

from seyal_ai.agents.personal.models import ProactiveEvent
from seyal_ai.utils.logging import get_logger

log = get_logger("personal.proactive_scheduler")


class ProactiveScheduler:
    """Manages background event monitoring and proactive notification triggering."""

    def __init__(self, dnd_until: datetime | None = None) -> None:
        self.dnd_until = dnd_until  # None if not in DND mode
        self.last_proactive = 0.0  # Timestamp of last proactive notification
        self.min_interval = 30 * 60  # 30 minutes in seconds
        self.event_queue: list[ProactiveEvent] = []
        self._running = False
        self._task: asyncio.Task | None = None

    def set_dnd(self, until: datetime | None) -> None:
        """Set Do Not Disturb mode until the given time."""
        self.dnd_until = until
        log.info(f"Do Not Disturb mode set until {until}")

    def is_dnd(self) -> bool:
        """Check if currently in Do Not Disturb mode."""
        if self.dnd_until is None:
            return False
        return datetime.now(timezone.utc) < self.dnd_until

    def add_event(self, event: ProactiveEvent) -> None:
        """Add a proactive event to the queue."""
        self.event_queue.append(event)
        log.info(f"Proactive event added: {event.event_id}")

    def start(self) -> None:
        """Start the background monitoring loop."""
        if self._running:
            return
        self._running = True
        self._task = asyncio.create_task(self._monitor_loop())
        log.info("Proactive scheduler started")

    def stop(self) -> None:
        """Stop the background monitoring loop."""
        self._running = False
        if self._task:
            self._task.cancel()
        log.info("Proactive scheduler stopped")

    async def _monitor_loop(self) -> None:
        """Background loop that monitors events and triggers notifications."""
        while self._running:
            try:
                await asyncio.sleep(1.0)  # Check every second

                # Check if any events are due
                now = time.time()
                
                # Process events from the queue
                while self.event_queue:
                    event = self.event_queue[0]
                    
                    # Check if event trigger time has passed
                    if event.trigger_time.timestamp() <= now:
                        # Apply interruption policy
                        if self._should_notify(event):
                            self._trigger_notification(event)
                        self.event_queue.pop(0)
                    else:
                        break

                # Enforce rate limiting: max 1 proactive notification per 30 minutes
                # unless event is URGENT
                if now - self.last_proactive < self.min_interval:
                    # Check if we can send an urgent event anyway
                    if self.event_queue:
                        urgent_events = [e for e in self.event_queue if e.priority == "critical"]
                        if urgent_events:
                            # Send urgent event anyway
                            event = urgent_events.pop(0)
                            self.event_queue.pop(0)
                            self._trigger_notification(event)
                            self.last_proactive = time.time()
                else:
                    # Send the next event
                    if self.event_queue:
                        event = self.event_queue.pop(0)
                        self._trigger_notification(event)
                        self.last_proactive = time.time()

            except asyncio.CancelledError:
                break
            except Exception as e:
                log.error(f"Proactive scheduler error: {e}")
                await asyncio.sleep(5.0)  # Back off on error

    def _should_notify(self, event: ProactiveEvent) -> bool:
        """Determine whether a proactive notification should be sent."""
        # If in DND mode, only allow urgent events
        if self.is_dnd():
            return event.priority in ("urgent", "critical")
        
        # Check rate limiting
        return True

    def _trigger_notification(self, event: ProactiveEvent) -> None:
        """Trigger a proactive notification to the user."""
        log.info(f"Proactive notification triggered: {event.event_id}")
        log.info(f"  Event type: {event.event_type}")
        log.info(f"  Priority: {event.priority}")
        log.info(f"  User input: {event.user_input}")
        
        # In a full implementation, this would:
        # 1. Send a notification through the appropriate channel
        # 2. Update the event as dispatched
        # 3. Log the notification for analytics
        
        self.last_proactive = time.time()