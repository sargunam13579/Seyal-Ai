"""Seyal AI — Personal Agent API Routes.

Endpoints:
- POST /api/personal/execute: Process user input through the personal agent
- GET /api/personal/status/{conversation_id}: Get personal agent status
- POST /api/personal/remember: Store a personal fact
- GET /api/personal/memory/{conversation_id}: Retrieve persisted personal memories
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from seyal_ai.agents.personal.agent import UniversalPersonalAgent
from seyal_ai.agents.personal.memory_connector import MemoryConnector
from seyal_ai.llm.router import ModelRouter
from seyal_ai.utils.logging import get_logger

log = get_logger("api.personal")

router = APIRouter(prefix="/api/personal", tags=["personal"])


def _task_store_path() -> Path:
    return Path.home() / ".seyal_ai" / "personal_tasks.json"


def _load_tasks() -> dict[str, dict[str, Any]]:
    path = _task_store_path()
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception as err:
            log.warning("Failed to load personal task store: %s", err)
    return {}


def _save_tasks(store: dict[str, dict[str, Any]]) -> None:
    try:
        path = _task_store_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(store, indent=2), encoding="utf-8")
    except Exception as err:
        log.warning("Failed to save personal task store: %s", err)


_task_store: dict[str, dict[str, Any]] = _load_tasks()
_memory_connector = MemoryConnector()


async def get_personal_agent() -> UniversalPersonalAgent:
    router_inst = ModelRouter()
    return UniversalPersonalAgent(router=router_inst, memory=None)


@router.post("/execute", response_model=dict[str, Any])
async def execute_personal(
    request: dict[str, Any],
    agent: UniversalPersonalAgent = Depends(get_personal_agent),
) -> dict[str, Any]:
    """Process user input through the personal agent."""
    user_input = str(request.get("user_input", ""))
    conversation_id = str(request.get("conversation_id", "default"))

    try:
        result = await agent.converse(user_input)
    except Exception as exc:  # noqa: BLE001
        _task_store[conversation_id] = {
            "status": "failed",
            "error": str(exc),
            "conversation_id": conversation_id,
        }
        _save_tasks(_task_store)
        raise HTTPException(status_code=500, detail=f"Personal agent failed: {exc}") from exc

    _task_store[conversation_id] = {
        "status": "completed",
        "conversation_id": conversation_id,
        "result": result,
    }
    _save_tasks(_task_store)
    return {
        "conversation_id": conversation_id,
        "status": "completed",
        "response": result.get("response", result.get("response_text", "")),
        "memory_updated": result.get("memory_updated", False),
        "device_action": result.get("device_action"),
    }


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


@router.post("/remember", response_model=dict[str, Any])
async def remember_fact(request: dict[str, Any]) -> dict[str, Any]:
    """Persist a personal fact from user input."""
    user_input = str(request.get("user_input", ""))
    fact = user_input.strip()
    if "remember" in user_input.lower():
        parts = user_input.lower().split("remember")
        if len(parts) > 1 and parts[-1].strip():
            fact = user_input[len(user_input) - len(parts[-1]) :].strip()

    if not fact:
        raise HTTPException(status_code=400, detail="No fact specified to remember")

    record = _memory_connector.commit(
        fact=fact,
        memory_type=str(request.get("memory_type", "semantic")),
        source_device=str(request.get("source_device", "laptop")),
    )
    return {
        "memory_id": record.memory_id,
        "fact": record.user_input,
        "memory_updated": True,
    }


@router.get("/memory/{conversation_id}", response_model=dict[str, Any])
async def personal_memory(conversation_id: str, query: str = "") -> dict[str, Any]:
    """Retrieve persisted personal memories (optionally ranked by query)."""
    records = _memory_connector.retrieve(query, top_k=20) if query.strip() else _memory_connector.list_all(limit=20)
    serialized = [r.model_dump(mode="json") for r in records if not r.sensitive]
    return {
        "conversation_id": conversation_id,
        "memories": serialized,
        "count": len(serialized),
    }
