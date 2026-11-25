from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from seyal_ai.features.life_os.models import DailyBriefing, CalendarEvent, EmailItem, VaultRecord
from seyal_ai.features.life_os.calendar import detect_conflicts
from seyal_ai.features.life_os.email_triage import triage_email
from seyal_ai.features.life_os.briefing import synthesize_morning_briefing, synthesize_evening_briefing
from seyal_ai.features.life_os.vault import decrypt_record
from seyal_ai.utils.logging import get_logger

log = get_logger("life_os.manager")


class LifeOSManager:
    """Orchestrates daily routines and briefings for the Personal Life OS."""
    
    def __init__(
        self,
        calendar_events: Optional[List[Dict[str, Any]]] = None,
        email_items: Optional[List[Dict[str, Any]]] = None,
        location: str = "",
        vault_pin: Optional[str] = None,
    ):
        self.calendar_events = calendar_events or []
        self.email_items = email_items or []
        self.location = location
        self.vault_pin = vault_pin
        self.conflicts = detect_conflicts(self.calendar_events)
    
    def generate_morning_briefing(self) -> DailyBriefing:
        """Generate the morning briefing at 07:00 local time."""
        log.info("Generating morning briefing")
        briefing = synthesize_morning_briefing(self.calendar_events, self.email_items)
        log.info("Morning briefing generated: %s", briefing.briefing_id)
        return briefing
    
    def generate_evening_briefing(self) -> DailyBriefing:
        """Generate the evening briefing at 21:00 local time."""
        log.info("Generating evening briefing")
        briefing = synthesize_evening_briefing(self.calendar_events, self.email_items)
        log.info("Evening briefing generated: %s", briefing.briefing_id)
        return briefing
    
    def triage_recent_emails(self) -> List[Dict[str, Any]]:
        """Perform autonomous email triage."""
        log.info("Triaging emails")
        triaged = triage_email(self.email_items)
        log.info("Email triage complete: %d categories", len(set(t['category'] for t in triaged)))
        return triaged
    
    def check_vault_access(self, record_id: str) -> Optional[VaultRecord]:
        """Check vault record access (requires PIN)."""
        if not self.vault_pin:
            log.warning("Vault access attempted without PIN")
            return None
        # In a real implementation, this would decrypt the record
        log.info("Vault access check for: %s", record_id)
        return None
    
    def get_conflicts_summary(self) -> str:
        """Get a summary of calendar conflicts."""
        if self.conflicts:
            return f"⚠️ {len(self.conflicts)} overlapping events detected"
        return "No conflicts"