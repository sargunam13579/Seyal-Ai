"""User Knowledge and Rules Service.

Manages:
1. User Knowledge Vault (On-Demand Key-Value facts: name, college, course, etc.)
2. One-Time Reminders (Auto-cleared upon completion)
3. Standing Rules & Watchers (Permanent monitors with active/inactive toggles)
"""

from __future__ import annotations

import datetime
import json
import logging
import os
import re
import time
import uuid
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

HUB_DIR = Path(os.environ.get("SEYAL_AI_HOME", Path.home() / ".seyal_ai"))
HUB_FILE = HUB_DIR / "user_knowledge_hub.json"


def parse_reminder_due_ts(target_time: str | None, now_ts: float | None = None) -> float | None:
    """Parse natural English/Tanglish/ISO reminder times into a Unix epoch timestamp.

    Supports:
    - Relative durations: "in 5 minutes", "5 minutes la", "30 sec", "in 2 hours", "2 hrs la"
    - Clock times: "7:30 PM", "19:30", "8 PM", "8:15am" (rolls to tomorrow if already passed)
    - ISO-8601 strings: "2027-01-02T09:00:00"
    """
    raw = (target_time or "").strip()
    if not raw:
        return None
    base_ts = float(now_ts if now_ts is not None else time.time())
    lower = raw.lower().strip()

    # 1. Explicit relative duration (e.g., "in 5 minutes", "5 mins la", "2 hours", "30 sec")
    rel_matches = re.findall(
        r"(\d+(?:\.\d+)?)\s*(seconds?|secs?|s|minutes?|mins?|m|hours?|hrs?|h|days?|d)\b",
        lower,
    )
    if rel_matches and not re.search(r"\b(?:am|pm)\b", lower) and ":" not in lower:
        total_seconds = 0.0
        for num_str, unit in rel_matches:
            val = float(num_str)
            if unit.startswith("s"):
                total_seconds += val
            elif unit.startswith("m"):
                total_seconds += val * 60.0
            elif unit.startswith("h"):
                total_seconds += val * 3600.0
            elif unit.startswith("d"):
                total_seconds += val * 86400.0
        if total_seconds > 0:
            return base_ts + total_seconds

    # 2. ISO-8601 datetime string
    try:
        iso_candidate = raw.replace("Z", "+00:00")
        if "T" in iso_candidate or re.match(r"^\d{4}-\d{2}-\d{2}", iso_candidate):
            dt = datetime.datetime.fromisoformat(iso_candidate)
            if dt.tzinfo is None:
                return dt.timestamp()
            return dt.timestamp()
    except Exception:
        pass

    # 3. Clock time ("7:30 PM", "19:30", "8 PM", "tomorrow 9 AM")
    now_dt = datetime.datetime.fromtimestamp(base_ts)
    is_tomorrow = "tomorrow" in lower or "naalaikku" in lower or "nalaikku" in lower

    m_12h = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", lower)
    if m_12h:
        hour = int(m_12h.group(1))
        minute = int(m_12h.group(2) or 0)
        meridiem = m_12h.group(3)
        if 1 <= hour <= 12 and 0 <= minute <= 59:
            if meridiem == "pm" and hour != 12:
                hour += 12
            elif meridiem == "am" and hour == 12:
                hour = 0
            target_dt = now_dt.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if is_tomorrow or target_dt.timestamp() <= base_ts:
                target_dt += datetime.timedelta(days=1)
            return target_dt.timestamp()

    m_24h = re.search(r"\b([01]?\d|2[0-3]):([0-5]\d)\b", lower)
    if m_24h:
        hour = int(m_24h.group(1))
        minute = int(m_24h.group(2))
        target_dt = now_dt.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if is_tomorrow or target_dt.timestamp() <= base_ts:
            target_dt += datetime.timedelta(days=1)
        return target_dt.timestamp()

    if is_tomorrow:
        target_dt = (now_dt + datetime.timedelta(days=1)).replace(
            hour=9, minute=0, second=0, microsecond=0
        )
        return target_dt.timestamp()

    return None


def _get_default_hub() -> dict[str, Any]:
    return {
        "user_knowledge": {},
        "one_time_reminders": [],
        "standing_rules": {},
    }


class UserKnowledgeService:
    def __init__(self, file_path: Path = HUB_FILE) -> None:
        self.file_path = Path(file_path).resolve()
        self._ensure_file_exists()

    def _ensure_file_exists(self) -> None:
        try:
            self.file_path.parent.mkdir(parents=True, exist_ok=True)
            if not self.file_path.exists():
                self._save(_get_default_hub())
        except Exception as e:
            logger.error("Failed to initialize user knowledge hub file: %s", e)

    def _load(self) -> dict[str, Any]:
        try:
            if not self.file_path.exists():
                return _get_default_hub()
            with open(self.file_path, encoding="utf-8") as f:
                data = json.load(f)
                if not isinstance(data, dict):
                    return _get_default_hub()
                data.setdefault("user_knowledge", {})
                data.setdefault("one_time_reminders", [])
                data.setdefault("standing_rules", {})
                return data
        except Exception as e:
            logger.error("Error reading user knowledge hub: %s", e)
            return _get_default_hub()

    def _save(self, data: dict[str, Any]) -> bool:
        try:
            self.file_path.parent.mkdir(parents=True, exist_ok=True)
            temp_path = self.file_path.with_suffix(".tmp")
            with open(temp_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            temp_path.replace(self.file_path)
            return True
        except Exception as e:
            logger.error("Error saving user knowledge hub: %s", e)
            return False

    # -------------------------------------------------------------
    # 1. User Knowledge Vault (Key-Values)
    # -------------------------------------------------------------
    def get_user_knowledge(self) -> dict[str, str]:
        data = self._load()
        return data.get("user_knowledge", {})

    def set_user_knowledge_item(self, key: str, value: str) -> dict[str, str]:
        cleaned_key = key.strip()
        if not cleaned_key:
            raise ValueError("Knowledge key cannot be empty.")
        data = self._load()
        data["user_knowledge"][cleaned_key] = value.strip()
        self._save(data)
        return data["user_knowledge"]

    def delete_user_knowledge_item(self, key: str) -> dict[str, str]:
        data = self._load()
        cleaned_key = key.strip()
        if cleaned_key in data["user_knowledge"]:
            del data["user_knowledge"][cleaned_key]
            self._save(data)
        return data["user_knowledge"]

    # -------------------------------------------------------------
    # 2. One-Time Reminders (Auto-cleared on completion)
    # -------------------------------------------------------------
    def get_reminders(self) -> list[dict[str, Any]]:
        data = self._load()
        return data.get("one_time_reminders", [])

    def add_reminder(
        self,
        title: str,
        target_time: str | None = None,
        notes: str = "",
        now_ts: float | None = None,
    ) -> dict[str, Any]:
        cleaned_title = title.strip()
        if not cleaned_title:
            raise ValueError("Reminder title cannot be empty.")
        cleaned_target = (target_time or "").strip()
        created_at = float(now_ts if now_ts is not None else time.time())
        due_ts = parse_reminder_due_ts(cleaned_target, now_ts=created_at)
        data = self._load()
        reminder_id = f"rem_{int(created_at)}_{uuid.uuid4().hex[:6]}"
        reminder: dict[str, Any] = {
            "id": reminder_id,
            "title": cleaned_title,
            "target_time": cleaned_target,
            "due_ts": due_ts,
            "notes": notes.strip(),
            "created_at": created_at,
            "status": "pending",
        }
        data["one_time_reminders"].append(reminder)
        self._save(data)
        return reminder

    def get_due_reminders(self, now_ts: float | None = None) -> list[dict[str, Any]]:
        """Return pending one-time reminders whose due_ts has arrived."""
        current_ts = float(now_ts if now_ts is not None else time.time())
        due: list[dict[str, Any]] = []
        for rem in self.get_reminders():
            if not isinstance(rem, dict) or rem.get("status", "pending") != "pending":
                continue
            rem_due = rem.get("due_ts")
            if rem_due is None and rem.get("target_time"):
                base = float(rem.get("created_at") or current_ts)
                rem_due = parse_reminder_due_ts(str(rem["target_time"]), now_ts=base)
            if isinstance(rem_due, (int, float)) and rem_due <= current_ts:
                due.append(rem)
        return due

    def complete_and_remove_reminder(self, reminder_id: str) -> bool:
        """Removes the reminder from the list upon execution/completion."""
        data = self._load()
        original_len = len(data["one_time_reminders"])
        data["one_time_reminders"] = [
            r for r in data["one_time_reminders"] if r.get("id") != reminder_id
        ]
        if len(data["one_time_reminders"]) < original_len:
            self._save(data)
            return True
        return False

    # -------------------------------------------------------------
    # 3. Standing Rules & Watchers (Never removed, active toggled)
    # -------------------------------------------------------------
    def get_standing_rules(self) -> dict[str, dict[str, Any]]:
        data = self._load()
        return data.get("standing_rules", {})

    def add_or_update_standing_rule(
        self,
        rule_id: str,
        title: str,
        description: str = "",
        trigger_type: str = "custom",
        active: bool = True,
    ) -> dict[str, Any]:
        cleaned_id = rule_id.strip()
        cleaned_title = title.strip()
        if not cleaned_id or not cleaned_title:
            raise ValueError("Standing rule id and title cannot be empty.")
        data = self._load()
        rule = {
            "id": cleaned_id,
            "title": cleaned_title,
            "description": description.strip(),
            "trigger_type": trigger_type,
            "active": active,
            "updated_at": time.time(),
        }
        data["standing_rules"][cleaned_id] = rule
        self._save(data)
        return rule

    def toggle_standing_rule(self, rule_id: str, active: bool | None = None) -> dict[str, Any] | None:
        data = self._load()
        if rule_id not in data["standing_rules"]:
            return None
        current_active = data["standing_rules"][rule_id].get("active", True)
        new_active = not current_active if active is None else active
        data["standing_rules"][rule_id]["active"] = new_active
        data["standing_rules"][rule_id]["updated_at"] = time.time()
        self._save(data)
        return data["standing_rules"][rule_id]

    def delete_standing_rule(self, rule_id: str) -> bool:
        data = self._load()
        if rule_id in data["standing_rules"]:
            del data["standing_rules"][rule_id]
            self._save(data)
            return True
        return False

    # -------------------------------------------------------------
    # Full Hub Payload & Reset
    # -------------------------------------------------------------
    def get_full_hub(self) -> dict[str, Any]:
        return self._load()

    def save_hub(self, data: dict[str, Any]) -> bool:
        """Save full hub payload."""
        return self._save(data)

    def get_knowledge_context(self) -> str:
        """Return a compiled string of user knowledge, active standing rules (with full directives), and pending reminders."""
        data = self._load()
        facts = data.get("user_knowledge", {})
        rules = data.get("standing_rules", {})
        reminders = data.get("one_time_reminders", [])

        parts: list[str] = []
        if facts:
            facts_str = "\n".join(f"- {k}: {v}" for k, v in facts.items())
            parts.append(f"User Facts:\n{facts_str}")
        if rules:
            active_rule_lines: list[str] = []
            for r in rules.values():
                if not isinstance(r, dict) or not r.get("active", True):
                    continue
                title = str(r.get("title") or "").strip()
                desc = str(r.get("description") or "").strip()
                trig = str(r.get("trigger_type") or "").strip()
                if not title:
                    continue
                line = f"- [{trig}] {title}" if trig else f"- {title}"
                if desc:
                    line += f": {desc}"
                active_rule_lines.append(line)
            if active_rule_lines:
                parts.append("Active Standing Rules (MANDATORY):\n" + "\n".join(active_rule_lines))
        if reminders:
            rem_lines: list[str] = []
            for r in reminders[:10]:
                if not isinstance(r, dict) or not r.get("title"):
                    continue
                t_str = f" (due: {r['target_time']})" if r.get("target_time") else ""
                n_str = f" — {r['notes']}" if r.get("notes") else ""
                rem_lines.append(f"- {r['title']}{t_str}{n_str}")
            if rem_lines:
                parts.append("Pending One-Time Reminders:\n" + "\n".join(rem_lines))
        return "\n\n".join(parts)

    def build_persona_prompt_snippet(self, max_chars: int = 700) -> str:
        """Return a compact persona/rules/reminders block (<= max_chars) for LLM prompts."""
        ctx = self.get_knowledge_context().strip()
        if not ctx:
            return ""
        if len(ctx) <= max_chars:
            return ctx
        return ctx[: max_chars - 3].rstrip() + "..."

    def wipe_all(self) -> bool:
        """Reset the user knowledge hub, clearing all facts, reminders, and standing rules."""
        return self._save(_get_default_hub())


_services_by_path: dict[Path, UserKnowledgeService] = {}


def get_user_knowledge_service(storage_path: Path | str | None = None) -> UserKnowledgeService:
    """Return path-keyed UserKnowledgeService (defaulting to HUB_FILE)."""
    target = Path(storage_path).resolve() if storage_path is not None else HUB_FILE.resolve()
    svc = _services_by_path.get(target)
    if svc is None:
        svc = UserKnowledgeService(file_path=target)
        _services_by_path[target] = svc
    return svc


# Default singleton preserved for backward compatibility
user_knowledge_service = get_user_knowledge_service()
