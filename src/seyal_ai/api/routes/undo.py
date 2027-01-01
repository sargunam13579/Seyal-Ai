"""
Seyal AI Universal Undo Stack REST API Routes.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query

from seyal_ai.services.undo_stack import get_undo_stack

router = APIRouter(prefix="/undo", tags=["undo"])


@router.get("/history")
async def get_undo_history(limit: int = Query(default=10, ge=1, le=50)) -> dict[str, Any]:
    """Return recent reversible actions ordered newest-first."""
    actions = get_undo_stack().list_actions(limit=limit)
    return {"actions": actions, "count": len(actions)}


@router.post("/last")
async def post_undo_last() -> dict[str, Any]:
    """Undo the most recent reversible action."""
    return await get_undo_stack().undo_last()


@router.post("/clear")
async def post_undo_clear() -> dict[str, Any]:
    """Clear the undo stack and remove stored backups."""
    return {"cleared": get_undo_stack().clear()}
