"""
Seyal AI API — Safety Guardrails Routes.

REST endpoints for inspecting and configuring safety policies,
blacklisted directories, safe workspaces, and protected applications.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from seyal_ai.security.guardrails import (
    SafetyGuardrailsManager,
    SafetySettings,
    get_safety_guardrails,
)
from seyal_ai.utils.logging import get_logger

log = get_logger("api.safety")

router = APIRouter(prefix="/safety", tags=["safety"])


def _resolve_guardrails(request: Request) -> SafetyGuardrailsManager:
    settings = getattr(request.app.state, "settings", None)
    storage_path = (
        settings.resolved_data_dir / "safety.json" if settings is not None else None
    )
    return get_safety_guardrails(storage_path=storage_path)


@router.get("", response_model=SafetySettings, summary="Get safety guardrails settings")
async def get_safety_settings(request: Request) -> SafetySettings:
    """Retrieve current safety guardrails configuration."""
    guardrails = _resolve_guardrails(request)
    return guardrails.get_settings()


@router.put("", response_model=SafetySettings, summary="Update safety guardrails settings")
async def update_safety_settings(
    settings: SafetySettings, request: Request
) -> SafetySettings:
    """Update safety guardrails configuration, boundaries, and live confirmation timeout."""
    guardrails = _resolve_guardrails(request)
    try:
        updated = guardrails.update_settings(settings)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    # Live-sync confirmation timeout to Brain's ConfirmationManager
    brain = getattr(request.app.state, "brain", None)
    if brain is not None:
        conf_mgr = getattr(brain, "_confirmation", None)
        if conf_mgr is not None and hasattr(conf_mgr, "default_timeout"):
            conf_mgr.default_timeout = float(updated.confirmation_timeout_sec)

    log.info(
        "Updated safety settings via API: profile=%s timeout=%ss",
        updated.profile,
        updated.confirmation_timeout_sec,
    )
    return updated
