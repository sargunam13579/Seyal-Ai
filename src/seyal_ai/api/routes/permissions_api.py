"""
Seyal AI Permissions REST API Router.

Provides endpoints for inspecting, granting, revoking, batch-updating, and profiling
capability permission scopes with immediate Brain & Executor synchronization.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from seyal_ai.security.permissions import (
    PermissionScopeManager,
    ScopeStatus,
    get_permission_engine,
)

router = APIRouter(prefix="/permissions", tags=["permissions"])


def _get_scope_manager(request: Request) -> PermissionScopeManager:
    settings = getattr(request.app.state, "settings", None)
    storage_path = (
        settings.resolved_data_dir / "permissions.json" if settings is not None else None
    )
    return get_permission_engine(storage_path=storage_path).scope_manager


def _serialize_scope(v: ScopeStatus) -> dict[str, Any]:
    return {
        "scope": v.scope,
        "granted": v.granted,
        "mode": getattr(v, "mode", "allow" if v.granted else "block"),
        "last_accessed_at": getattr(v, "last_accessed_at", None),
        "last_accessed_by": getattr(v, "last_accessed_by", None),
        "description": v.description,
    }


def _serialize_scopes(scopes: dict[str, ScopeStatus]) -> dict[str, dict[str, Any]]:
    return {k: _serialize_scope(v) for k, v in scopes.items()}


class GrantScopeRequest(BaseModel):
    scope: str = Field(..., description="The permission scope to grant")


class RevokeScopeRequest(BaseModel):
    scope: str = Field(..., description="The permission scope to revoke")


class SetModeRequest(BaseModel):
    scope: str = Field(..., description="The permission scope to configure")
    mode: str = Field(..., description="The permission mode: 'allow', 'ask', or 'block'")


class BatchModesRequest(BaseModel):
    modes: dict[str, str] = Field(
        ..., description="Mapping of scope name to 'allow', 'ask', or 'block'"
    )


class ApplyProfileRequest(BaseModel):
    profile: str = Field(
        ...,
        description="Preset profile: 'zero_trust', 'paranoid', 'balanced', 'developer', or 'autonomous'",
    )


@router.get("", summary="List all permission scopes")
async def list_permissions(request: Request) -> dict[str, Any]:
    """Get the current status of all capability permission scopes."""
    scopes = _get_scope_manager(request).list_scopes()
    return {"scopes": _serialize_scopes(scopes)}


@router.post("/mode", summary="Set permission 3-way mode")
async def set_permission_mode(req: SetModeRequest, request: Request) -> dict[str, Any]:
    """Set 3-way permission mode: allow, ask, or block."""
    if req.mode not in ("allow", "ask", "block"):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid permission mode '{req.mode}'. Expected 'allow', 'ask', or 'block'.",
        )
    mgr = _get_scope_manager(request)
    mgr.set_mode(req.scope, req.mode)
    status = mgr.get_scope_status(req.scope)
    serialized = _serialize_scope(status) if status else {"scope": req.scope, "mode": req.mode, "granted": req.mode != "block"}
    return {
        "success": True,
        **serialized,
        "message": f"Permission scope '{req.scope}' set to '{req.mode}'.",
    }


@router.post("/batch", summary="Atomically set modes for multiple permission scopes")
async def set_permissions_batch(req: BatchModesRequest, request: Request) -> dict[str, Any]:
    """Atomically apply multiple scope mode updates in a single disk write."""
    for scope_name, mode in req.modes.items():
        if mode not in ("allow", "ask", "block"):
            raise HTTPException(
                status_code=400,
                detail=f"Invalid permission mode '{mode}' for scope '{scope_name}'.",
            )
    mgr = _get_scope_manager(request)
    scopes = mgr.set_modes_batch(req.modes)
    return {
        "success": True,
        "scopes": _serialize_scopes(scopes),
        "message": f"Updated {len(req.modes)} permission scopes.",
    }


@router.post("/grant", summary="Grant a permission scope")
async def grant_permission(req: GrantScopeRequest, request: Request) -> dict[str, Any]:
    """Explicitly grant a capability permission scope."""
    mgr = _get_scope_manager(request)
    mgr.grant_scope(req.scope)
    return {
        "success": True,
        "scope": req.scope,
        "granted": True,
        "mode": "allow",
        "message": f"Permission scope '{req.scope}' granted successfully.",
    }


@router.post("/revoke", summary="Revoke a permission scope")
async def revoke_permission(req: RevokeScopeRequest, request: Request) -> dict[str, Any]:
    """Explicitly revoke a capability permission scope."""
    mgr = _get_scope_manager(request)
    mgr.revoke_scope(req.scope)
    return {
        "success": True,
        "scope": req.scope,
        "granted": False,
        "mode": "block",
        "message": f"Permission scope '{req.scope}' revoked.",
    }


@router.post("/reset", summary="Reset permissions to defaults")
async def reset_permissions(request: Request) -> dict[str, Any]:
    """Reset all capability scopes to default blocked state (fail-closed)."""
    mgr = _get_scope_manager(request)
    mgr.reset_defaults()
    return {
        "success": True,
        "scopes": _serialize_scopes(mgr.list_scopes()),
        "message": "All permission scopes reset to default blocked state.",
    }


@router.post("/profile", summary="Apply preset permission profile")
async def apply_permission_profile(req: ApplyProfileRequest, request: Request) -> dict[str, Any]:
    """Apply 'zero_trust', 'paranoid', 'balanced', 'developer', or 'autonomous' permission presets."""
    mgr = _get_scope_manager(request)
    applied = mgr.apply_profile_defaults(req.profile)
    return {
        "success": True,
        "profile": req.profile,
        "applied": applied,
        "scopes": _serialize_scopes(mgr.list_scopes()),
    }
