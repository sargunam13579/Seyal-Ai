"""Runtime Computer Awareness & Control Configuration Store.

Provides a single source of truth bridging `~/.seyal_ai/settings_overrides.json`
(`computer_control` section) to live Computer-Use execution, visual grounding,
input physics, user mouse takeover guards, and safety/privacy blacklists.
"""

from __future__ import annotations

import json
from typing import Any

from seyal_ai.core.config import SeyalAiSettings, get_settings
from seyal_ai.utils.logging import get_logger

log = get_logger("agents.computer_use.control_config")

DEFAULT_COMPUTER_CONTROL_CONFIG: dict[str, Any] = {
    "cursorGlideSpeed": "natural",
    "keystrokeDelayMs": 35,
    "autoPauseOnUserMouseMove": True,
    "maskSensitiveInputFields": True,
    "somGroundingTags": True,
    "autoUpdateAwareness": True,
    "blacklistedApps": ["Bitwarden", "1Password", "KeePass", "Banking"],
}

_ACTIVE_CONTROL_CONFIG: dict[str, Any] | None = None


def _normalize_control_config(raw: dict[str, Any] | None) -> dict[str, Any]:
    merged: dict[str, Any] = dict(DEFAULT_COMPUTER_CONTROL_CONFIG)
    if isinstance(raw, dict):
        merged.update(raw)

    speed = str(merged.get("cursorGlideSpeed", "natural")).lower().strip()
    if speed not in ("natural", "smooth", "instant"):
        speed = "natural"
    merged["cursorGlideSpeed"] = speed

    try:
        delay = int(merged.get("keystrokeDelayMs", 35))
    except (TypeError, ValueError):
        delay = 35
    merged["keystrokeDelayMs"] = max(0, min(500, delay))

    merged["autoPauseOnUserMouseMove"] = bool(merged.get("autoPauseOnUserMouseMove", True))
    merged["maskSensitiveInputFields"] = bool(merged.get("maskSensitiveInputFields", True))
    merged["somGroundingTags"] = bool(merged.get("somGroundingTags", True))
    merged["autoUpdateAwareness"] = bool(merged.get("autoUpdateAwareness", True))

    raw_apps = merged.get("blacklistedApps")
    if isinstance(raw_apps, list):
        deduped: list[str] = []
        seen_lower: set[str] = set()
        for item in raw_apps:
            cleaned = str(item or "").strip()
            if cleaned and cleaned.lower() not in seen_lower:
                seen_lower.add(cleaned.lower())
                deduped.append(cleaned)
        merged["blacklistedApps"] = deduped
    else:
        merged["blacklistedApps"] = list(DEFAULT_COMPUTER_CONTROL_CONFIG["blacklistedApps"])

    return merged


def load_computer_control_config(settings: SeyalAiSettings | None = None) -> dict[str, Any]:
    """Load persisted computer_control config from settings_overrides.json."""
    cfg_settings = settings or get_settings()
    overrides_path = cfg_settings.resolved_data_dir / "settings_overrides.json"
    if overrides_path.exists():
        try:
            data = json.loads(overrides_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("computer_control"), dict):
                return _normalize_control_config(data["computer_control"])
        except Exception as exc:
            log.debug("Could not load computer_control overrides: %s", exc)
    return _normalize_control_config(None)


def get_active_computer_control_config(
    settings: SeyalAiSettings | None = None,
    reload_from_disk: bool = False,
) -> dict[str, Any]:
    """Return active in-process computer_control settings, loading from disk once if unset."""
    global _ACTIVE_CONTROL_CONFIG
    if reload_from_disk or _ACTIVE_CONTROL_CONFIG is None:
        _ACTIVE_CONTROL_CONFIG = load_computer_control_config(settings)
    return dict(_ACTIVE_CONTROL_CONFIG)


def set_active_computer_control_config(config: dict[str, Any]) -> dict[str, Any]:
    """Update active in-process computer_control settings and return normalized copy."""
    global _ACTIVE_CONTROL_CONFIG
    _ACTIVE_CONTROL_CONFIG = _normalize_control_config(config)
    return dict(_ACTIVE_CONTROL_CONFIG)
