from __future__ import annotations

import re
from typing import Any

from seyal_ai.utils.logging import get_logger

log = get_logger("life_os.email_triage")

CATEGORIES = ["URGENT", "ACTION_REQUIRED", "NEWSLETTER", "SPAM"]

EMAIL_PATTERN = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")

SPAM_KEYWORDS = (
    "viagra",
    "enlargement",
    "lottery",
    "inheritance",
    "prince",
    "nigerian",
    "spam",
    "buy now!",
    "claim your prize",
    "winner selected",
    "crypto giveaway",
    "limited time offer",
    "unsubscribe here",
    "free gift card",
)

URGENT_KEYWORDS = (
    "urgent",
    "critical",
    "outage",
    "sev1",
    "sev0",
    "immediately",
    "asap",
    "emergency",
    "security alert",
    "suspicious login",
    "password reset",
    "unauthorized",
    "server down",
    "production down",
    "avarasam",
    "உடனடி",
    "அவசரம்",
)

ACTION_KEYWORDS = (
    "action required",
    "important",
    "requires immediate attention",
    "time-sensitive",
    "please review",
    "approve",
    "approval",
    "deadline",
    "invoice",
    "payment due",
    "rsvp",
    "follow up",
    "interview",
    "offer letter",
    "meeting invite",
    "otp",
    "verification code",
    "shortlisted",
    "due date",
    "reply",
    "பதில்",
)


def classify_email(
    subject: str | list[dict[str, Any]],
    body: str = "",
    sender: str = "",
) -> str | list[dict[str, Any]]:
    """Classify one email or a batch, preserving explicit valid categories in batch input."""
    if isinstance(subject, list):
        classified: list[dict[str, Any]] = []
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

    text = f"{subject} {body} {sender}".lower()
    if any(kw in text for kw in SPAM_KEYWORDS):
        return "SPAM"
    if any(kw in text for kw in URGENT_KEYWORDS):
        return "URGENT"
    if any(kw in text for kw in ACTION_KEYWORDS):
        return "ACTION_REQUIRED"
    return "NEWSLETTER"


def triage_email(emails: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return copied email records annotated with their triage category."""
    result = classify_email(emails)
    return result if isinstance(result, list) else []


def generate_draft_reply(email: dict[str, Any]) -> str:
    """Create a draft reply for human review; strictly never sends email."""
    subject = str(email.get("subject", "your message")).strip() or "your message"
    sender = str(email.get("sender", "")).strip()
    recipient_name = extract_sender_name(sender) if sender else "there"
    return (
        f"[DRAFT - Not Sent] Re: {subject}\n"
        f"Hi {recipient_name},\n\n"
        f"Thank you for your email regarding '{subject}'. I have reviewed this and will follow up shortly.\n"
    )


def extract_sender_name(sender: str) -> str:
    """Extract the display name from an email sender address."""
    if "<" in sender:
        name = sender[: sender.index("<")].strip()
        return name.strip('" ')
    return sender.split("@")[0]


def is_valid_email(addr: str) -> bool:
    """Check if a string is a valid email address."""
    return bool(EMAIL_PATTERN.match(addr))
