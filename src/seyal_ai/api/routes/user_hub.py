"""Seyal AI API — User Knowledge & Rules Hub Endpoints.

Provides endpoints for:
1. User Knowledge Vault (Key-Values)
2. One-Time Reminders (Add, Fetch, Auto-remove on Complete)
3. Standing Rules & Watchers (Add, Fetch, Toggle, Delete)
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from seyal_ai.services.user_knowledge_service import (
    UserKnowledgeService,
    get_user_knowledge_service,
)

router = APIRouter(prefix="/user-hub", tags=["User Knowledge & Rules Hub"])


def _resolve_hub_service(request: Request) -> UserKnowledgeService:
    settings = getattr(request.app.state, "settings", None)
    storage_path = (
        settings.resolved_data_dir / "user_knowledge_hub.json" if settings is not None else None
    )
    return get_user_knowledge_service(storage_path=storage_path)


def _invalidate_agent_telemetry_cache(request: Request) -> None:
    """Clear 60s telemetry prompt cache so new facts/rules/reminders take effect on the very next turn."""
    brain = getattr(request.app.state, "brain", None)
    if brain is not None:
        cu_agent = getattr(brain, "_computer_use_agent", None)
        if cu_agent is not None:
            cu_agent._telemetry_cache = None
    try:
        from seyal_ai.api.routes import computer_use as cu_routes

        if getattr(cu_routes, "_COMPUTER_USE_AGENT", None) is not None:
            cu_routes._COMPUTER_USE_AGENT._telemetry_cache = None  # type: ignore[union-attr]
    except Exception:
        pass


class KnowledgeItemRequest(BaseModel):
    key: str = Field(..., min_length=1)
    value: str


class AddReminderRequest(BaseModel):
    title: str = Field(..., min_length=1)
    target_time: str | None = None
    notes: str | None = ""


class StandingRuleRequest(BaseModel):
    id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    description: str | None = ""
    trigger_type: str | None = "custom"
    active: bool = True


class ToggleRuleRequest(BaseModel):
    active: bool | None = None


@router.get("")
async def get_full_hub(request: Request) -> dict[str, Any]:
    """Fetch the complete User Knowledge Hub state."""
    return _resolve_hub_service(request).get_full_hub()


# -------------------------------------------------------------
# 1. User Knowledge Vault
# -------------------------------------------------------------
@router.get("/knowledge")
async def get_knowledge(request: Request) -> dict[str, str]:
    return _resolve_hub_service(request).get_user_knowledge()


@router.post("/knowledge")
async def set_knowledge(req: KnowledgeItemRequest, request: Request) -> dict[str, str]:
    if not req.key.strip():
        raise HTTPException(status_code=400, detail="Knowledge key cannot be blank.")
    svc = _resolve_hub_service(request)
    updated = svc.set_user_knowledge_item(req.key, req.value)
    _invalidate_agent_telemetry_cache(request)
    return updated


@router.delete("/knowledge/{key:path}")
async def delete_knowledge(key: str, request: Request) -> dict[str, str]:
    svc = _resolve_hub_service(request)
    updated = svc.delete_user_knowledge_item(key)
    _invalidate_agent_telemetry_cache(request)
    return updated


# -------------------------------------------------------------
# 2. One-Time Reminders
# -------------------------------------------------------------
@router.get("/reminders")
async def get_reminders(request: Request) -> list[dict[str, Any]]:
    return _resolve_hub_service(request).get_reminders()


@router.post("/reminders")
async def add_reminder(req: AddReminderRequest, request: Request) -> dict[str, Any]:
    if not req.title.strip():
        raise HTTPException(status_code=400, detail="Reminder title cannot be blank.")
    svc = _resolve_hub_service(request)
    created = svc.add_reminder(
        title=req.title,
        target_time=req.target_time,
        notes=req.notes or "",
    )
    _invalidate_agent_telemetry_cache(request)
    return {
        **created,
        "reminder": created,
        "one_time_reminders": svc.get_reminders(),
    }


@router.delete("/reminders/{reminder_id}")
async def complete_and_remove_reminder(reminder_id: str, request: Request) -> dict[str, Any]:
    svc = _resolve_hub_service(request)
    removed = svc.complete_and_remove_reminder(reminder_id)
    if not removed:
        raise HTTPException(status_code=404, detail="Reminder not found")
    _invalidate_agent_telemetry_cache(request)
    return {
        "status": "success",
        "removed_id": reminder_id,
        "one_time_reminders": svc.get_reminders(),
    }


# -------------------------------------------------------------
# 3. Standing Rules & Watchers
# -------------------------------------------------------------
@router.get("/standing-rules")
async def get_standing_rules(request: Request) -> dict[str, dict[str, Any]]:
    return _resolve_hub_service(request).get_standing_rules()


@router.post("/standing-rules")
async def add_or_update_standing_rule(req: StandingRuleRequest, request: Request) -> dict[str, Any]:
    if not req.id.strip() or not req.title.strip():
        raise HTTPException(status_code=400, detail="Standing rule id and title cannot be blank.")
    svc = _resolve_hub_service(request)
    saved = svc.add_or_update_standing_rule(
        rule_id=req.id,
        title=req.title,
        description=req.description or "",
        trigger_type=req.trigger_type or "custom",
        active=req.active,
    )
    _invalidate_agent_telemetry_cache(request)
    return {
        **saved,
        "rule": saved,
        "standing_rules": svc.get_standing_rules(),
    }


@router.put("/standing-rules/{rule_id}/toggle")
async def toggle_standing_rule(
    rule_id: str, request: Request, req: ToggleRuleRequest | None = None
) -> dict[str, Any]:
    svc = _resolve_hub_service(request)
    active = req.active if req else None
    updated = svc.toggle_standing_rule(rule_id, active)
    if not updated:
        raise HTTPException(status_code=404, detail="Standing rule not found")
    _invalidate_agent_telemetry_cache(request)
    return {
        **updated,
        "rule": updated,
        "standing_rules": svc.get_standing_rules(),
    }


@router.delete("/standing-rules/{rule_id}")
async def delete_standing_rule(rule_id: str, request: Request) -> dict[str, Any]:
    svc = _resolve_hub_service(request)
    deleted = svc.delete_standing_rule(rule_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Standing rule not found")
    _invalidate_agent_telemetry_cache(request)
    return {
        "status": "success",
        "deleted_id": rule_id,
        "standing_rules": svc.get_standing_rules(),
    }
