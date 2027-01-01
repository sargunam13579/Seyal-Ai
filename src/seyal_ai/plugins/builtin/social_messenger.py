"""
Seyal AI Built-In Plugin: Social Messenger (WhatsApp, Telegram, Email).
"""

from __future__ import annotations

import re
import urllib.parse
import webbrowser
from typing import Any

PLUGIN_META = {
    "id": "social_messenger",
    "name": "Social Messenger",
    "description": "Compose WhatsApp, Telegram, or email messages with one-click deep links.",
    "version": "1.0.0",
    "category": "plugins",
    "keywords": ["whatsapp", "telegram", "email", "message"],
}

TOOL_SCHEMA = {
    "name": "send_social_message",
    "description": "Build (and optionally open) a WhatsApp, Telegram, or Email compose link.",
    "parameters": {
        "type": "object",
        "properties": {
            "platform": {
                "type": "string",
                "enum": ["whatsapp", "telegram", "email"],
                "description": "Messaging platform to use.",
            },
            "recipient": {
                "type": "string",
                "description": "Phone number (WhatsApp), username (Telegram), or email address.",
            },
            "message": {
                "type": "string",
                "description": "Message body to pre-fill.",
            },
            "subject": {
                "type": "string",
                "description": "Optional email subject line.",
            },
            "open_browser": {
                "type": "boolean",
                "description": "Whether to open the generated compose URL in the default browser.",
            },
        },
        "required": ["platform", "recipient", "message"],
    },
}


def run(
    platform: str = "whatsapp",
    recipient: str = "",
    message: str = "",
    subject: str = "",
    open_browser: bool = False,
    **kwargs: Any,
) -> dict[str, Any]:
    plat = (platform or "whatsapp").strip().lower()
    rec = (recipient or "").strip()
    msg = (message or "").strip()
    if not rec or not msg:
        return {"success": False, "message": "Recipient and message are required."}

    encoded_msg = urllib.parse.quote(msg)
    if plat == "whatsapp":
        digits = re.sub(r"\D", "", rec)
        if not digits:
            return {"success": False, "message": "Provide a valid phone number with country code for WhatsApp."}
        url = f"https://wa.me/{digits}?text={encoded_msg}"
    elif plat == "telegram":
        handle = rec.lstrip("@").strip()
        url = f"https://t.me/{urllib.parse.quote(handle)}?text={encoded_msg}"
    elif plat == "email":
        sub = urllib.parse.quote((subject or "Message from Seyal AI").strip())
        url = f"mailto:{urllib.parse.quote(rec)}?subject={sub}&body={encoded_msg}"
    else:
        return {"success": False, "message": f"Unsupported platform '{plat}'."}

    opened = False
    if open_browser:
        try:
            opened = bool(webbrowser.open(url))
        except Exception:
            opened = False

    return {
        "success": True,
        "message": f"{plat.title()} message link ready for {rec}." + (" Opened in browser." if opened else ""),
        "platform": plat,
        "recipient": rec,
        "url": url,
        "opened": opened,
    }
