from __future__ import annotations

import re
from typing import Any, List, Optional, Dict

from seyal_ai.utils.logging import get_logger

log = get_logger("life_os.email_triage")

CATEGORIES = ["URGENT", "ACTION_REQUIRED", "NEWSLETTER", "SPAM"]

EMAIL_PATTERN = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")

SPAM_KEYWORDS = ["viagra", "enlargement", "lottery", "inheritance", "prince", "nigerian", "courier", "anonymous"]

UNRULY_KEYWORDS = ["urgent", "action required", "important", "requires immediate attention", "time-sensitive"]


def classify_email(subject: str | List[Dict[str, Any]], body: str = "", sender: str = "") -> str | List[Dict[str, Any]]:
    """Classify one email or a batch, preserving explicit categories in batch input."""
    if isinstance(subject, list):
        classified = []
        for email in subject:
            item = dict(email)
            if item.get("category") not in CATEGORIES:
                item["category"] = classify_email(
                    str(item.get("subject", "")),
                    str(item.get("body", item.get("body_preview", ""))),
                    str(item.get("sender", "")),
                )
            classified.append(item)
        return classified

    text = (subject + " " + body).lower()
    for kw in SPAM_KEYWORDS:
        if kw in text:
            return "SPAM"
    if "spam" in text:
        return "SPAM"
    if "urgent" in text:
        return "URGENT"
    for kw in UNRULY_KEYWORDS:
        if kw in text:
            return "ACTION_REQUIRED"
    if len(subject) > 20:
        return "URGENT"
    return "NEWSLETTER"


def triage_email(emails: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Return copied email records annotated with their triage category."""
    return classify_email(emails)


def generate_draft_reply(email: Dict[str, Any]) -> str:
    """Create a reply draft for review; this function never sends email."""
    subject = str(email.get("subject", ""))
    return f"Draft reply to {subject}: Thank you for your message. I will follow up soon."


def extract_sender_name(sender: str) -> str:
    """Extract the name from an email sender address."""
    if "<" in sender:
        name = sender[: sender.index("<")].strip()
        return name.strip('" ')
    return sender.split("@")[0]


def is_valid_email(addr: str) -> bool:
    """Check if a string is a valid email address."""
    return bool(EMAIL_PATTERN.match(addr))