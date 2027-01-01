"""
Seyal AI API — Model Context Protocol (MCP) Endpoints.

REST API for configuring, pinging, toggling, deleting, resetting, and syncing MCP servers
with the live Seyal AI ToolRegistry.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from seyal_ai.mcp.manager import McpManager, get_mcp_manager
from seyal_ai.mcp.types import McpServerConfig
from seyal_ai.tools.registry import ToolRegistry

router = APIRouter(prefix="/mcp", tags=["Model Context Protocol"])


class ToggleRequest(BaseModel):
    enabled: bool


def _resolve_mcp_manager(request: Request) -> McpManager:
    settings = getattr(request.app.state, "settings", None)
    storage_path = (
        settings.resolved_data_dir / "mcp_servers.json" if settings is not None else None
    )
    return get_mcp_manager(storage_path=storage_path)


def _resolve_registry(request: Request) -> ToolRegistry | None:
    brain = getattr(request.app.state, "brain", None)
    if brain is None:
        return None
    registry = getattr(brain, "_registry", None)
    return registry if isinstance(registry, ToolRegistry) else None


@router.get("/servers", summary="List all configured MCP servers")
async def list_mcp_servers(request: Request) -> dict[str, Any]:
    """Retrieve all MCP servers with their current connection status and tool count."""
    mgr = _resolve_mcp_manager(request)
    servers = await mgr.get_servers()
    return {
        "success": True,
        "servers": [s.model_dump() for s in servers],
    }


@router.post("/servers/{server_id}/toggle", summary="Enable or disable an MCP server")
async def toggle_mcp_server(
    server_id: str, req: ToggleRequest, request: Request
) -> dict[str, Any]:
    """Toggle an MCP server's enabled status, launching or stopping the server and syncing tools."""
    mgr = _resolve_mcp_manager(request)
    updated = await mgr.toggle_server(server_id, req.enabled, registry=_resolve_registry(request))
    if not updated:
        raise HTTPException(status_code=404, detail=f"MCP server '{server_id}' not found")
    return {
        "success": True,
        "server": updated.model_dump(),
    }


@router.post("/servers/{server_id}/ping", summary="Ping an MCP server")
async def ping_mcp_server(server_id: str, request: Request) -> dict[str, Any]:
    """Send a live ping to test MCP connection latency and refresh discovered tools."""
    mgr = _resolve_mcp_manager(request)
    latency, cfg = await mgr.ping_server(server_id, registry=_resolve_registry(request))
    if cfg is None:
        raise HTTPException(status_code=404, detail=f"MCP server '{server_id}' not found")
    return {
        "success": latency >= 0,
        "server_id": server_id,
        "ping_ms": latency,
        "status": cfg.status.value,
        "tools": cfg.tools,
        "error": cfg.last_error,
        "server": cfg.model_dump(),
    }


@router.post("/servers", summary="Add or update an MCP server configuration")
async def save_mcp_server(config: McpServerConfig, request: Request) -> dict[str, Any]:
    """Save custom or updated MCP server configuration, connecting immediately if enabled."""
    mgr = _resolve_mcp_manager(request)
    saved = await mgr.save_server(
        config,
        connect_if_enabled=True,
        registry=_resolve_registry(request),
    )
    return {
        "success": True,
        "server": saved.model_dump(),
    }


@router.delete("/servers/{server_id}", summary="Delete an MCP server configuration")
async def delete_mcp_server(server_id: str, request: Request) -> dict[str, Any]:
    """Stop and persistently remove an MCP server configuration."""
    mgr = _resolve_mcp_manager(request)
    removed = await mgr.delete_server(server_id, registry=_resolve_registry(request))
    if not removed:
        raise HTTPException(status_code=404, detail=f"MCP server '{server_id}' not found")
    return {
        "success": True,
        "server_id": server_id,
    }


@router.post("/servers/reset", summary="Reset MCP servers to factory presets")
async def reset_mcp_servers(request: Request) -> dict[str, Any]:
    """Stop all active MCP servers and restore default preset list persistently."""
    mgr = _resolve_mcp_manager(request)
    defaults = await mgr.reset_defaults(registry=_resolve_registry(request))
    return {
        "success": True,
        "servers": [s.model_dump() for s in defaults],
    }
