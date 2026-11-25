"""Seyal AI — Personal Agent API Routes.

Endpoints:
- POST /api/personal/execute: Process user input through the personal agent
- GET /api/personal/status: Get personal agent status
- POST /api/personal/remember: Store a personal fact
- GET /api/personal/memory: Retrieve personal memories
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from seyal_ai.agents.personal.agent import UniversalPersonalAgent
from seyal_ai.llm.router import ModelRouter
from seyal_ai.utils.events import get_event_bus

router = APIRouter(prefix="/api/personal", tags=["personal"])


# -----------------------------------------------------------
# In-memory task store (replace with Redis / DB in production)
# -----------------------------------------------------------

_task_store: dict[str, dict[str, Any]] = {}

# -----------------------------------------------------------
# Dependency: get personal agent
# -----------------------------------------------------------

async def get_personal_agent() -> UniversalPersonalAgent:
    router = ModelRouter()
    return UniversalPersonalAgent(router=router, memory=None)


# -----------------------------------------------------------
# POST /api/personal/execute
# -----------------------------------------------------------

@router.post("/execute", response_model=dict[str, Any])
async def execute_personal(request: dict[str, Any],
                          agent: UniversalPersonalAgent = Depends(get_personal_agent)) -> dict[str, Any]:
    """Process user input through the personal agent.

    Returns a response with context, memory updates, and device actions.
    """
    user_input = request.get("user_input", "")
    conversation_id = request.get("conversation_id", "default")

    try:
        result = await agent.converse(user_input)
    except Exception as exc:  # noqa: BLE001
        _task_store[conversation_id] = {
            "status": "failed",
            "error": str(exc),
            "conversation_id": conversation_id,
        }
        raise HTTPException(status_code=500, detail=f"Personal agent failed: {exc}")

    _task_store[conversation_id] = {
        "status": "completed",
        "conversation_id": conversation_id,
        "result": result,
    }
    return {
        "conversation_id": conversation_id,
        "status": "completed",
        "response": result["response_text"],
        "memory_updated": result.get("memory_updated", False),
        "device_action": result.get("device_action"),
    }


# -----------------------------------------------------------
# GET /api/personal/status
# -----------------------------------------------------------

@router.get("/status/{conversation_id}", response_model=dict[str, Any])
async def personal_status(conversation_id: str) -> dict[str, Any]:
    """Return the current status of a personal agent conversation."""
    task = _task_store.get(conversation_id)
    if not task:
        raise HTTPException(status_code=404, detail=f"Conversation {conversation_id} not found")
    return {
        "conversation_id": conversation_id,
        "status": task["status"],
        "error": task.get("error"),
    }


# -----------------------------------------------------------
# POST /api/personal/remember
# -----------------------------------------------------------

@router.post("/remember", response_model=dict[str, Any])
async def remember_fact(request: dict[str, Any],
                       agent: UniversalPersonalAgent = Depends(get_personal_agent)) -> dict[str, Any]:
    """Store a personal fact from user input."""
    user_input = request.get("user_input", "")
    
    # Extract the fact to remember from the user input
    # Simple heuristic: look for "Remember that..." or "I want to remember..."
    fact = user_input
    if "remember" in user_input.lower():
        # Try to extract the fact after "remember"
        parts = user_input.lower().split("remember")
        if len(parts) > 1:
            fact = parts[-1].strip()
    
    if not fact:
        raise HTTPException(status_code=400, detail="No fact specified to remember")
    
    try:
        # Create a PersonalRequest-like structure and process it
        result = await agent.converse(f"Remember this: {fact}")
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"Failed to remember: {exc}")
    
    return {
        "fact": fact,
        "memory_updated": result.get("memory_updated", False),
    }


# -----------------------------------------------------------
# GET /api/personal/memory
# -----------------------------------------------------------

@router.get("/memory/{conversation_id}", response_model=dict[str, Any])
async def personal_memory(conversation_id: str) -> dict[str, Any]:
    """Retrieve personal memories for a conversation."""
    # In production, this would query the memory store
    # For now, return empty
    return {
        "conversation_id": conversation_id,
        "memories": [],
        "count": 0,
    }