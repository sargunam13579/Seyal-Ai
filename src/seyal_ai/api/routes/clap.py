"""
Seyal AI Opt-In Clap-to-Launch REST API Routes.
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from seyal_ai.services.clap_daemon import get_clap_daemon

router = APIRouter(prefix="/clap", tags=["clap"])


class ClapConfigRequest(BaseModel):
    sensitivity: Literal["low", "medium", "high"] | None = None
    required_claps: int | None = Field(default=None, ge=2, le=3)
    cooldown_sec: float | None = Field(default=None, ge=1.0, le=60.0)
    action: Literal["focus_window", "wake_alert_only"] | None = None


@router.get("/status")
async def get_clap_status() -> dict:
    """Return Clap-to-Launch listener status (always OFF by default on boot)."""
    return get_clap_daemon().get_status()


@router.post("/start")
async def start_clap_listener() -> dict:
    """Explicitly start the opt-in Clap-to-Launch microphone listener."""
    return get_clap_daemon().start()


@router.post("/stop")
async def stop_clap_listener() -> dict:
    """Stop the Clap-to-Launch listener and release the microphone."""
    return get_clap_daemon().stop()


@router.post("/config")
async def update_clap_config(body: ClapConfigRequest) -> dict:
    """Update Clap-to-Launch sensitivity/clap-count preferences."""
    return get_clap_daemon().update_config(**body.model_dump(exclude_none=True))


@router.post("/test")
async def test_clap_trigger() -> dict:
    """Fire a safe dry-run clap wake event."""
    return get_clap_daemon().simulate_trigger()
