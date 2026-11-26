from __future__ import annotations

import hmac
from datetime import datetime
from typing import Any

from seyal_ai.features.life_os.briefing import (
    synthesize_evening_briefing,
    synthesize_morning_briefing,
)
from seyal_ai.features.life_os.calendar import detect_conflicts
from seyal_ai.features.life_os.email_triage import triage_email
from seyal_ai.features.life_os.models import DailyBriefing, VaultRecord
from seyal_ai.features.life_os.vault import decrypt_record, encrypt_record
from seyal_ai.utils.logging import get_logger

log = get_logger("life_os.manager")


class LifeOSManager:
    """Orchestrates daily routines, briefings, triage, and encrypted vault access."""

    def __init__(
        self,
        calendar_events: list[dict[str, Any]] | None = None,
        email_items: list[dict[str, Any]] | None = None,
        location: str = "",
        vault_pin: str | None = None,
        weather_forecast: str | None = None,
    ) -> None:
        self.calendar_events = calendar_events or []
        self.email_items = email_items or []
        self.location = location
        self.vault_pin = vault_pin
        self.weather_forecast = weather_forecast
        self.conflicts = detect_conflicts(self.calendar_events)
        self._vault_store: dict[str, str] = {}

    def generate_morning_briefing(
        self,
        completed_tasks: list[str] | None = None,
        rollover_tasks: list[str] | None = None,
    ) -> DailyBriefing:
        """Generate the morning briefing at 07:00 local time."""
        log.info("Generating morning briefing")
        briefing = synthesize_morning_briefing(
            self.calendar_events,
            self.email_items,
            location=self.location,
            weather_forecast=self.weather_forecast,
            completed_tasks=completed_tasks,
            rollover_tasks=rollover_tasks,
        )
        log.info("Morning briefing generated: %s", briefing.briefing_id)
        return briefing

    def generate_evening_briefing(
        self,
        completed_tasks: list[str] | None = None,
        rollover_tasks: list[str] | None = None,
    ) -> DailyBriefing:
        """Generate the evening briefing at 21:00 local time."""
        log.info("Generating evening briefing")
        briefing = synthesize_evening_briefing(
            self.calendar_events,
            self.email_items,
            completed_tasks=completed_tasks,
            rollover_tasks=rollover_tasks,
        )
        log.info("Evening briefing generated: %s", briefing.briefing_id)
        return briefing

    def triage_recent_emails(self) -> list[dict[str, Any]]:
        """Perform autonomous email triage."""
        log.info("Triaging emails")
        triaged = triage_email(self.email_items)
        log.info("Email triage complete: %d categories", len({t["category"] for t in triaged}))
        return triaged

    def store_vault_record(self, record: VaultRecord, master_key: str | None = None) -> str:
        """Encrypt and store a VaultRecord in memory for PIN-gated retrieval."""
        token = encrypt_record(record, master_key=master_key)
        self._vault_store[record.record_id] = token
        return token

    def check_vault_access(
        self,
        record_id: str,
        pin: str | None = None,
        master_key: str | None = None,
    ) -> VaultRecord | None:
        """Verify PIN and decrypt the requested VaultRecord if present."""
        if not self.vault_pin:
            log.warning("Vault access attempted without configured PIN")
            return None
        supplied_pin = self.vault_pin if pin is None else pin
        if not hmac.compare_digest(supplied_pin.encode("utf-8"), self.vault_pin.encode("utf-8")):
            log.warning("Vault access denied due to invalid PIN for record: %s", record_id)
            return None

        encrypted_payload = self._vault_store.get(record_id)
        if not encrypted_payload:
            log.info("Vault record not found: %s", record_id)
            return None

        return decrypt_record(encrypted_payload, master_key=master_key)

    def rank_tasks_by_urgency(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Sort tasks/events by nearest deadline (`end_time` or `deadline`) first."""
        def _deadline_key(item: dict[str, Any]) -> datetime:
            raw = item.get("deadline") or item.get("end_time") or item.get("start_time")
            if isinstance(raw, datetime):
                return raw
            if isinstance(raw, str):
                try:
                    return datetime.fromisoformat(raw)
                except ValueError:
                    return datetime.max
            return datetime.max

        return sorted(items, key=_deadline_key)

    def get_conflicts_summary(self) -> str:
        """Get a summary of calendar conflicts."""
        if self.conflicts:
            return f"Warning: {len(self.conflicts)} overlapping events detected"
        return "No conflicts"
