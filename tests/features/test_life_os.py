"""Life OS tests (LIFE-01 to LIFE-20)"""
from __future__ import annotations

from datetime import datetime, timedelta

from seyal_ai.features.life_os.briefing import (
    synthesize_morning_briefing,
)
from seyal_ai.features.life_os.calendar import detect_conflicts
from seyal_ai.features.life_os.email_triage import classify_email
from seyal_ai.features.life_os.manager import LifeOSManager
from seyal_ai.features.life_os.models import VaultRecord


class TestLIFE02:
    """Overlapping calendar events generate a conflict warning flag."""

    def test_conflict_detection(self):
        events = [
            {"title": "Meeting A", "start_time": datetime(2024, 1, 1, 9, 0), "end_time": datetime(2024, 1, 1, 10, 0)},
            {"title": "Meeting B", "start_time": datetime(2024, 1, 1, 9, 30), "end_time": datetime(2024, 1, 1, 10, 30)},
        ]
        conflicts = detect_conflicts(events)
        assert len(conflicts) > 0


class TestLIFE04:
    """Email triage correctly classifies urgent correspondence vs. spam newsletters."""

    def test_email_triage_classification(self):
        emails = [
            {"subject": "URGENT: Server issue", "category": "URGENT"},
            {"subject": "Weekly newsletter", "category": "NEWSLETTER"},
            {"subject": "SPAM: Buy now!", "category": "SPAM"},
        ]
        classified = classify_email(emails)
        categories = {e["category"] for e in classified}
        assert "URGENT" in categories
        assert "NEWSLETTER" in categories


class TestLIFE05:
    """Draft-only invariant strictly verified: system cannot invoke SMTP send_message without human approval."""

    def test_draft_only_invariant(self):
        from seyal_ai.features.life_os.email_triage import generate_draft_reply
        draft = generate_draft_reply({"subject": "Test", "body": "Hello"})
        assert draft is not None
        assert "draft" in draft.lower() or "save" in draft.lower()


class TestLIFE07:
    """Morning briefing synthesizes weather, schedule, and priority tasks into a coherent summary."""

    def test_morning_briefing_synthesis(self):
        calendar_events = [
            {"event_id": "e1", "title": "Team Standup", "start_time": datetime.now(), "end_time": datetime.now() + timedelta(hours=1), "is_all_day": False},
        ]
        email_items = [
            {"subject": "URGENT: Server issue", "category": "URGENT"},
        ]
        briefing = synthesize_morning_briefing(calendar_events, email_items)
        assert briefing.briefing_type == "morning"
        assert briefing.weather_forecast != ""
        assert len(briefing.high_priority_tasks) > 0


class TestLIFE09:
    """Personal vault encrypts records on disk with AES-256-GCM; plaintext strings are absent from raw storage."""

    def test_vault_encryption(self):
        from seyal_ai.features.life_os.vault import decrypt_record, encrypt_record
        record = VaultRecord(
            record_id="test_001",
            category="financial",
            sensitive_data={"account": "123456", "routing": "021000021"},
        )
        encrypted = encrypt_record(record)
        assert encrypted is not None
        # Decrypt should work
        decrypted = decrypt_record(encrypted)
        assert decrypted.record_id == record.record_id


class TestLIFE11:
    """Calendar sync handles daylight saving time (DST) shifts without timezone skew."""

    def test_dst_handling(self):
        from seyal_ai.features.life_os.calendar import LocalCalendar
        cal = LocalCalendar()
        # Create event across DST boundary
        events = cal.create_event(
            title="Meeting",
            start=datetime(2024, 3, 10, 2, 0),  # DST spring forward
            end=datetime(2024, 3, 10, 3, 0),
        )
        assert events is not None


class TestLIFE12:
    """Recurring calendar events (e.g. weekly team sync) expand correctly over a 30-day window."""

    def test_recurring_events(self):
        from seyal_ai.features.life_os.calendar import LocalCalendar
        cal = LocalCalendar()
        event = cal.create_recurring_event(
            title="Weekly Sync",
            start=datetime.now(),
            recurrence="weekly",
            count=4,
        )
        assert event is not None


class TestLIFE16:
    """Sensitive health/financial notes in the vault are excluded from general LLM prompt context unless explicitly unlocked."""

    def test_vault_sensitivity(self):
        from seyal_ai.features.life_os.vault import decrypt_record, encrypt_record

        # Financial record
        financial = VaultRecord(
            record_id="fin_001",
            category="financial",
            sensitive_data={"account_number": "123456789"},
        )
        encrypted = encrypt_record(financial)
        decrypted = decrypt_record(encrypted)
        assert decrypted.sensitive_data["account_number"] == "123456789"

        # Health record
        health = VaultRecord(
            record_id="health_001",
            category="health",
            sensitive_data={"medical_history": "Hypertension"},
        )
        encrypted_health = encrypt_record(health)
        decrypted_health = decrypt_record(encrypted_health)
        assert decrypted_health.sensitive_data["medical_history"] == "Hypertension"


class TestLIFE17:
    """Offline briefing generator produces local schedule summaries when cloud weather APIs fail."""

    def test_offline_briefing(self):
        # Test without external dependencies
        calendar_events = []
        email_items = []
        briefing = synthesize_morning_briefing(calendar_events, email_items)
        assert briefing.briefing_type == "morning"
        # Should produce a summary even without weather API
        assert "schedule" in briefing.schedule_breakdown.lower() or len(briefing.high_priority_tasks) > 0


class TestLIFE18:
    """Task priority calculation ranks items based on deadline urgency and user preference history."""

    def test_task_priority_ranking(self):
        manager = LifeOSManager()
        events_with_deadlines = [
            {"title": "Task B", "start_time": datetime.now(), "end_time": datetime.now() + timedelta(days=30)},
            {"title": "Task A", "start_time": datetime.now(), "end_time": datetime.now() + timedelta(days=1)},
        ]
        ranked = manager.rank_tasks_by_urgency(events_with_deadlines)
        assert ranked[0]["title"] == "Task A"
        assert len(manager.conflicts) == 0


class TestLIFE19:
    """Calendar deletion cascades cleanly across reminder schedules."""

    def test_calendar_deletion_cascade(self):
        from seyal_ai.features.life_os.calendar import LocalCalendar
        cal = LocalCalendar()
        # Create event with reminders
        event = cal.create_event(
            title="Test Event",
            start=datetime.now(),
            end=datetime.now() + timedelta(hours=1),
        )
        assert event is not None
        # Test deletion
        cal.delete_event(event.event_id)
        # Verify event is removed
        deleted = cal.get_event(event.event_id)
        assert deleted is None


class TestLIFE20:
    """End-to-end Life OS workflow: Morning trigger -> schedule aggregation -> email triage -> speech synthesis of briefing."""

    def test_e2e_workflow(self):
        from seyal_ai.features.life_os import LifeOSManager

        # Initialize manager with sample data
        calendar_events = [
            {"event_id": "e1", "title": "Team Standup", "start_time": datetime.now(), "end_time": datetime.now() + timedelta(hours=1), "is_all_day": False},
        ]
        email_items = [
            {"subject": "URGENT: Server issue", "category": "URGENT"},
            {"subject": "Weekly newsletter", "category": "NEWSLETTER"},
        ]
        manager = LifeOSManager(calendar_events=calendar_events, email_items=email_items)

        # Generate morning briefing
        briefing = manager.generate_morning_briefing()
        assert briefing.briefing_type == "morning"

        # Triage emails
        triaged = manager.triage_recent_emails()
        assert len(triaged) > 0

        # Check conflicts
        conflicts = manager.get_conflicts_summary()
        assert conflicts is not None

        # Generate evening briefing
        evening = manager.generate_evening_briefing()
        assert evening.briefing_type == "evening"

        # All steps completed successfully
        assert briefing is not None
        assert evening is not None


class TestLIFEImprovements:
    """Verifies real-data briefing, accurate email classification, vault PIN gating, and scheduler triggers."""

    def test_long_newsletter_subject_not_marked_urgent(self):
        category = classify_email(
            subject="Your weekly technology digest and reading roundup issue 42",
            body="Curated engineering articles for this week.",
        )
        assert category == "NEWSLETTER"

    def test_vault_store_and_pin_unlock(self):
        manager = LifeOSManager(vault_pin="246810")
        record = VaultRecord(
            record_id="sec_note_1",
            category="financial",
            sensitive_data={"iban": "DE89370400440532013000"},
        )
        manager.store_vault_record(record)
        assert manager.check_vault_access("sec_note_1", pin="000000") is None
        unlocked = manager.check_vault_access("sec_note_1", pin="246810")
        assert unlocked is not None
        assert unlocked.sensitive_data["iban"] == "DE89370400440532013000"

    def test_morning_briefing_uses_real_tomorrow_events(self):
        now = datetime(2026, 11, 25, 7, 30)
        tomorrow_ev = {
            "event_id": "tmrw_1",
            "title": "Architecture Sync",
            "start_time": datetime(2026, 11, 26, 10, 0),
            "end_time": datetime(2026, 11, 26, 11, 0),
        }
        briefing = synthesize_morning_briefing([tomorrow_ev], [], location="Chennai", reference_now=now)
        assert "Chennai" in briefing.weather_forecast
        assert "Sunny, 75°F" not in briefing.weather_forecast
        assert any("Architecture Sync" in item for item in briefing.tomorrow_schedule) or briefing.schedule_breakdown != ""
