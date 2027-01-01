"""
Seyal AI Hot-Drop Plugins REST API Routes.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from seyal_ai.services.plugin_loader import get_plugin_manager

router = APIRouter(prefix="/plugins", tags=["plugins"])


class TogglePluginRequest(BaseModel):
    enabled: bool


class CreatePluginRequest(BaseModel):
    plugin_id: str = Field(..., min_length=2, max_length=41)
    code: str = Field(..., min_length=1)
    overwrite: bool = False


@router.get("")
async def list_plugins() -> dict[str, Any]:
    """List all discovered built-in and user hot-drop plugins."""
    plugins = get_plugin_manager().list_plugins()
    loaded = sum(1 for p in plugins if p.get("loaded"))
    return {"plugins": plugins, "count": len(plugins), "loaded_count": loaded}


@router.post("/reload")
async def reload_plugins() -> dict[str, Any]:
    """Rescan and hot-reload all built-in and user plugins into the live registry."""
    return get_plugin_manager().reload_plugins()


@router.post("/{plugin_id}/toggle")
async def toggle_plugin(plugin_id: str, body: TogglePluginRequest) -> dict[str, Any]:
    """Enable or disable a plugin and hot-reload."""
    try:
        return get_plugin_manager().set_plugin_enabled(plugin_id, enabled=body.enabled)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/create")
async def create_plugin(body: CreatePluginRequest) -> dict[str, Any]:
    """Validate, write, and hot-load a new single-file user plugin."""
    try:
        return get_plugin_manager().create_user_plugin(
            plugin_id=body.plugin_id,
            code=body.code,
            overwrite=body.overwrite,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/{plugin_id}")
async def delete_plugin(plugin_id: str) -> dict[str, Any]:
    """Delete a user plugin file (refuses deleting built-in plugins)."""
    try:
        return get_plugin_manager().delete_user_plugin(plugin_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
