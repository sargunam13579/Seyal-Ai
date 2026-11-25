"""Seyal AI — Research Agent API Routes.

Endpoints:
- POST /api/research/execute: Initiates an autonomous research task.
- GET /api/research/status/{task_id}: Streams/polls real-time progress.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response

from seyal_ai.agents.research.agent import AutonomousResearchAgent
from seyal_ai.llm.router import ModelRouter
from seyal_ai.utils.events import get_event_bus

router = APIRouter(prefix="/api/research", tags=["research"])


# -----------------------------------------------------------
# In-memory task store (replace with Redis / DB in production)
# -----------------------------------------------------------

_task_store: dict[str, dict[str, Any]] = {}

# -----------------------------------------------------------
# Dependency: get research agent
# -----------------------------------------------------------

async def get_research_agent() -> AutonomousResearchAgent:
    router = ModelRouter()
    return AutonomousResearchAgent(router=router)


# -----------------------------------------------------------
# POST /api/research/execute
# -----------------------------------------------------------

@router.post("/execute", response_model=dict[str, Any])
async def execute_research(
    request: Request,
    topic: str,
    agent: AutonomousResearchAgent = Depends(get_research_agent),
) -> dict[str, Any]:
    """Start autonomous research on *topic*.

    Returns a task_id that can be used with GET /api/research/status/{task_id}.
    """
    task_id = f"res_{hash(topic + str(time.time())) % 1_000_000}"
    try:
        result = await agent.execute_research(topic)
    except Exception as exc:  # noqa: BLE001
        _task_store[task_id] = {
            "status": "failed",
            "error": str(exc),
            "topic": topic,
            "completed_at": time.time(),
        }
        raise HTTPException(status_code=500, detail=f"Research failed: {exc}")

    _task_store[task_id] = {
        "status": "completed",
        "topic": topic,
        "result": result,
        "completed_at": time.time(),
    }
    return {
        "task_id": task_id,
        "status": "completed",
        "topic": topic,
        "result": result,
    }


# -----------------------------------------------------------
# GET /api/research/status/{task_id}
# -----------------------------------------------------------

@router.get("/status/{task_id}", response_model=dict[str, Any])
async def research_status(task_id: str, request: Request) -> dict[str, Any]:
    """Return the current status of a research task.

    In a production system this would use Server-Sent Events (SSE) or
    Redis pub/sub for real-time streaming.
    """
    task = _task_store.get(task_id)
    if not task:
        # Try to check if the task is still running via the agent's event bus
        # For now, return 404
        raise HTTPException(status_code=404, detail=f"Task {task_id} not found")
    return {
        "task_id": task_id,
        "status": task["status"],
        "topic": task["topic"],
        "completed_at": task.get("completed_at"),
    }