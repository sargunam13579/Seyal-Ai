"""
Seyal AI API — Personalization Routes.

REST endpoints for inspecting and updating user communication tone,
custom prompt instructions, proactivity, language mirroring, and output preferences.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from seyal_ai.personalization import (
    PersonalizationConfig,
    PersonalizationManager,
    get_personalization_manager,
)
from seyal_ai.utils.logging import get_logger

log = get_logger("api.personalization")

router = APIRouter(prefix="/personalization", tags=["personalization"])


def _resolve_manager(request: Request) -> PersonalizationManager:
    settings = getattr(request.app.state, "settings", None)
    storage_path = (
        settings.resolved_data_dir / "personalization.json" if settings is not None else None
    )
    return get_personalization_manager(storage_path=storage_path)


@router.get("", response_model=PersonalizationConfig, summary="Get personalization settings")
async def get_personalization(request: Request) -> PersonalizationConfig:
    """Retrieve current personalization configuration including tone and custom instructions."""
    return _resolve_manager(request).get_config()


@router.put("", response_model=PersonalizationConfig, summary="Update personalization settings")
async def update_personalization(
    config: PersonalizationConfig,
    request: Request,
) -> PersonalizationConfig:
    """Update personalization configuration and dynamically refresh Brain & Agent prompts."""
    manager = _resolve_manager(request)
    try:
        updated = manager.update_config(config)
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err

    # Dynamically refresh Brain's system prompt if brain is active
    brain = getattr(request.app.state, "brain", None)
    if brain and hasattr(brain, "_refresh_system_prompt"):
        try:
            brain._refresh_system_prompt()
            log.info("Refreshed Brain system prompt with updated personalization.")
        except Exception as err:
            log.warning("Could not refresh system prompt: %s", err)

    return updated
