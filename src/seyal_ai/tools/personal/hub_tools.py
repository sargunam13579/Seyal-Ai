"""
Seyal AI Personal Hub Tools (Reminders, User Bio-Data Facts, Standing Rules).

Enables voice-first personal assistant autonomy:
- "2 minutes-la water kudi nu remind pannu"
- "Remember that my college is Anna University"
- "Always reply in friendly Tanglish"
- "Enna reminders irukku?"
"""

from __future__ import annotations

import datetime
import re
from typing import Any

from seyal_ai.services.user_knowledge_service import (
    UserKnowledgeService,
    get_user_knowledge_service,
)
from seyal_ai.tools.base import BaseTool, RiskLevel, TargetDevice, ToolResult


def _resolve_hub_service(svc: UserKnowledgeService | None = None) -> UserKnowledgeService:
    if svc is not None:
        return svc
    from seyal_ai.core.config import get_settings

    hub_path = get_settings().resolved_data_dir / "user_knowledge_hub.json"
    return get_user_knowledge_service(storage_path=hub_path)


def _slugify_rule_id(title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_")
    return slug[:48] or "standing_rule"


class SetReminderTool(BaseTool):
    """Create a one-time spoken reminder scheduled by relative or clock time."""

    def __init__(self, service: UserKnowledgeService | None = None) -> None:
        self._service = service

    @property
    def name(self) -> str:
        return "set_reminder"

    @property
    def description(self) -> str:
        return (
            "Schedule a one-time proactive reminder that Seyal AI will automatically speak aloud "
            "when due. Supports relative times ('in 2 minutes', '5 minutes la', 'in 1 hour') "
            "and clock times ('7:30 PM', '19:30')."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "title": {
                    "type": "string",
                    "description": "What to remind the user about (e.g., 'Drink water').",
                },
                "target_time": {
                    "type": "string",
                    "description": "When to trigger (e.g., 'in 2 minutes', '5 minutes la', '7:30 PM').",
                },
                "notes": {
                    "type": "string",
                    "description": "Optional extra details for the reminder.",
                },
            },
            "required": ["title"],
        }

    @property
    def category(self) -> str:
        return "personal"

    @property
    def risk_level(self) -> RiskLevel:
        return RiskLevel.LOW

    @property
    def target_device(self) -> TargetDevice:
        return TargetDevice.LAPTOP

    async def execute(
        self,
        title: str = "",
        target_time: str = "",
        notes: str = "",
        **kwargs: Any,
    ) -> ToolResult:
        if not title.strip():
            return ToolResult.fail("Reminder 'title' is required.")
        try:
            rem = _resolve_hub_service(self._service).add_reminder(
                title=title.strip(),
                target_time=target_time.strip() or None,
                notes=notes.strip(),
            )
        except Exception as exc:
            return ToolResult.fail(str(exc))

        due_ts = rem.get("due_ts")
        if isinstance(due_ts, (int, float)):
            due_human = datetime.datetime.fromtimestamp(due_ts).strftime("%I:%M:%S %p")
            msg = f"Reminder set: '{rem['title']}' at {due_human} ({rem.get('target_time') or 'scheduled'})."
        else:
            msg = f"Reminder saved: '{rem['title']}'."
        return ToolResult.ok(msg, reminder=rem)


class RememberUserFactTool(BaseTool):
    """Save a personal bio-data detail, preference, or fact about the user."""

    def __init__(self, service: UserKnowledgeService | None = None) -> None:
        self._service = service

    @property
    def name(self) -> str:
        return "remember_user_fact"

    @property
    def description(self) -> str:
        return (
            "Store a personal user fact or bio-data detail (name, college, course, habit, "
            "favorite app, work schedule, etc.) in the persistent User Knowledge Vault so "
            "Seyal AI applies it automatically in future decisions."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "key": {
                    "type": "string",
                    "description": "Short label for the fact (e.g., 'college', 'goal', 'language').",
                },
                "value": {
                    "type": "string",
                    "description": "The value to remember.",
                },
            },
            "required": ["key", "value"],
        }

    @property
    def category(self) -> str:
        return "personal"

    @property
    def risk_level(self) -> RiskLevel:
        return RiskLevel.LOW

    @property
    def target_device(self) -> TargetDevice:
        return TargetDevice.LAPTOP

    async def execute(self, key: str = "", value: str = "", **kwargs: Any) -> ToolResult:
        if not key.strip() or not value.strip():
            return ToolResult.fail("Both 'key' and 'value' are required.")
        try:
            vault = _resolve_hub_service(self._service).set_user_knowledge_item(key, value)
        except Exception as exc:
            return ToolResult.fail(str(exc))
        return ToolResult.ok(f"Remembered {key.strip()}: {value.strip()}.", knowledge=vault)


class AddStandingRuleTool(BaseTool):
    """Create or update a permanent standing rule or behavioral habit preference."""

    def __init__(self, service: UserKnowledgeService | None = None) -> None:
        self._service = service

    @property
    def name(self) -> str:
        return "add_standing_rule"

    @property
    def description(self) -> str:
        return (
            "Create or update a permanent standing rule that Seyal AI must always follow "
            "(e.g., 'Always call me sago', 'Warn before battery drops below 20%')."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "title": {
                    "type": "string",
                    "description": "Short rule title.",
                },
                "description": {
                    "type": "string",
                    "description": "Exact directive to always follow.",
                },
                "rule_id": {
                    "type": "string",
                    "description": "Optional identifier slug; auto-generated if omitted.",
                },
                "trigger_type": {
                    "type": "string",
                    "description": "Optional trigger category (e.g., 'behavior', 'battery', 'custom').",
                },
            },
            "required": ["title"],
        }

    @property
    def category(self) -> str:
        return "personal"

    @property
    def risk_level(self) -> RiskLevel:
        return RiskLevel.LOW

    @property
    def target_device(self) -> TargetDevice:
        return TargetDevice.LAPTOP

    async def execute(
        self,
        title: str = "",
        description: str = "",
        rule_id: str = "",
        trigger_type: str = "behavior",
        **kwargs: Any,
    ) -> ToolResult:
        if not title.strip():
            return ToolResult.fail("Rule 'title' is required.")
        rid = rule_id.strip() or _slugify_rule_id(title)
        try:
            rule = _resolve_hub_service(self._service).add_or_update_standing_rule(
                rule_id=rid,
                title=title.strip(),
                description=description.strip(),
                trigger_type=trigger_type.strip() or "behavior",
                active=True,
            )
        except Exception as exc:
            return ToolResult.fail(str(exc))
        return ToolResult.ok(f"Standing rule saved: '{rule['title']}'.", rule=rule)


class ListRemindersAndProfileTool(BaseTool):
    """List pending reminders, stored user bio-data facts, and active standing rules."""

    def __init__(self, service: UserKnowledgeService | None = None) -> None:
        self._service = service

    @property
    def name(self) -> str:
        return "list_reminders_and_profile"

    @property
    def description(self) -> str:
        return (
            "Read all pending one-time reminders, stored user bio-data facts, and active "
            "standing rules from the User Knowledge Hub."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {"type": "object", "properties": {}, "required": []}

    @property
    def category(self) -> str:
        return "personal"

    @property
    def risk_level(self) -> RiskLevel:
        return RiskLevel.LOW

    @property
    def target_device(self) -> TargetDevice:
        return TargetDevice.LAPTOP

    async def execute(self, **kwargs: Any) -> ToolResult:
        svc = _resolve_hub_service(self._service)
        hub = svc.get_full_hub()
        reminders = hub.get("one_time_reminders", [])
        facts = hub.get("user_knowledge", {})
        rules = {
            k: v
            for k, v in (hub.get("standing_rules", {}) or {}).items()
            if isinstance(v, dict) and v.get("active", True)
        }
        snippet = svc.build_persona_prompt_snippet(max_chars=1200)
        if not snippet:
            return ToolResult.ok(
                "No reminders, user facts, or standing rules saved yet.",
                reminders=[],
                facts={},
                active_rules={},
            )
        return ToolResult.ok(
            snippet,
            reminders=reminders,
            facts=facts,
            active_rules=rules,
        )


def get_personal_hub_tools(service: UserKnowledgeService | None = None) -> list[BaseTool]:
    """Return all personal hub voice tools (reminders, bio-data, standing rules, smart check-ins)."""
    from seyal_ai.tools.personal.proactive_tools import ConfigureProactiveCheckinsTool

    return [
        SetReminderTool(service=service),
        RememberUserFactTool(service=service),
        AddStandingRuleTool(service=service),
        ListRemindersAndProfileTool(service=service),
        ConfigureProactiveCheckinsTool(),
    ]
