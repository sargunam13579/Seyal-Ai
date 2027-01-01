"""
Seyal AI Built-In Plugin: Game Launcher & Winget Update Scanner.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

PLUGIN_META = {
    "id": "game_updater_hub",
    "name": "Game & App Updater",
    "description": "Detect installed game launchers and scan read-only winget updates.",
    "version": "1.0.0",
    "category": "plugins",
    "keywords": ["game", "steam", "epic", "winget", "updates"],
}

TOOL_SCHEMA = {
    "name": "check_game_and_app_updates",
    "description": "Scan installed game launchers on Windows or list available winget package updates.",
    "parameters": {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["scan_launchers", "check_winget_updates"],
                "description": "Scanner action to run.",
            },
            "max_items": {"type": "integer", "description": "Maximum update lines to return (default: 10)."},
        },
        "required": [],
    },
}


def _scan_launchers() -> list[dict[str, str]]:
    pf = os.environ.get("PROGRAMFILES", r"C:\Program Files")
    pf86 = os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")
    local_app = os.environ.get("LOCALAPPDATA", "")

    candidates = [
        ("Steam", [Path(pf86) / "Steam" / "steam.exe", Path(pf) / "Steam" / "steam.exe"]),
        ("Epic Games", [Path(pf86) / "Epic Games" / "Launcher" / "Portal" / "Binaries" / "Win64" / "EpicGamesLauncher.exe"]),
        ("Riot Client", [Path(r"C:\Riot Games\Riot Client\RiotClientServices.exe")]),
        ("Ubisoft Connect", [Path(pf86) / "Ubisoft" / "Ubisoft Game Launcher" / "UbisoftConnect.exe"]),
        ("Xbox App", [Path(local_app) / "Microsoft" / "WindowsApps" / "XboxApp.exe"] if local_app else []),
    ]
    found: list[dict[str, str]] = []
    for name, paths in candidates:
        for p in paths:
            if p.exists():
                found.append({"name": name, "path": str(p)})
                break
    return found


def run(
    action: str = "scan_launchers",
    max_items: int = 10,
    **kwargs: Any,
) -> dict[str, Any]:
    act = (action or "scan_launchers").strip().lower()
    limit = max(1, min(30, int(max_items or 10)))

    if act == "scan_launchers":
        found = _scan_launchers()
        if found:
            names = ", ".join(item["name"] for item in found)
            msg = f"Detected {len(found)} game launcher(s): {names}."
        else:
            msg = "No standard game launchers detected in default install paths."
        return {"success": True, "message": msg, "launchers": found, "count": len(found)}

    if act == "check_winget_updates":
        winget_bin = shutil.which("winget")
        if not winget_bin:
            return {"success": False, "message": "winget CLI is not available on this system.", "updates": []}
        try:
            proc = subprocess.run(
                [winget_bin, "upgrade", "--accept-source-agreements"],
                capture_output=True,
                text=True,
                timeout=10,
            )
            lines = [ln.strip() for ln in (proc.stdout or "").splitlines() if ln.strip() and not ln.startswith("-")]
            updates = lines[-limit:] if lines else []
            return {
                "success": True,
                "message": f"Found {len(updates)} winget update line(s).",
                "updates": updates,
            }
        except Exception as exc:
            return {"success": False, "message": f"winget check failed: {exc}", "updates": []}

    return {"success": False, "message": f"Unsupported action '{act}'."}
