"""
Seyal AI Phone Remote Control Server Management API Routes.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from seyal_ai.services.phone_remote import get_phone_remote_server

router = APIRouter(prefix="/remote", tags=["remote"])


class StartRemoteRequest(BaseModel):
    port: int | None = Field(default=None, ge=1024, le=65535)


@router.get("/status")
async def get_remote_status() -> dict[str, Any]:
    """Return LAN Phone Remote server status, URL, PIN, QR SVG URI, and recent commands."""
    return get_phone_remote_server().get_status()


@router.post("/start")
async def start_remote_server(request: Request, body: StartRemoteRequest | None = None) -> dict[str, Any]:
    """Start the LAN Phone Remote web dashboard & generate a fresh QR code."""
    brain = getattr(request.app.state, "brain", None)
    port = body.port if body is not None else None
    return await get_phone_remote_server().start(brain=brain, port=port)


@router.post("/stop")
async def stop_remote_server() -> dict[str, Any]:
    """Stop the LAN Phone Remote web dashboard."""
    return await get_phone_remote_server().stop()


@router.post("/rotate-key")
async def rotate_remote_key() -> dict[str, Any]:
    """Rotate URL access key and 6-digit PIN, disconnecting previously paired browsers."""
    return get_phone_remote_server().rotate_key()
