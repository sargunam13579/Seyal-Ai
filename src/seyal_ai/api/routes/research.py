"""Seyal AI — Research Agent API Routes.

Endpoints:
- POST /api/research/execute: Execute research and return structured report
- POST /api/research/execute/async: Queue background research task and return task_id immediately
- GET /api/research/status/{task_id}: Poll task status & completed result
"""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request
from pydantic import BaseModel

from seyal_ai.agents.research.agent import AutonomousResearchAgent
from seyal_ai.llm.router import ModelRouter
from seyal_ai.utils.logging import get_logger

log = get_logger("api.research")

router = APIRouter(prefix="/api/research", tags=["research"])


class ResearchExecuteRequest(BaseModel):
    topic: str


def _research_store_path() -> Path:
    return Path.home() / ".seyal_ai" / "research_tasks.json"


def _load_research_tasks() -> dict[str, dict[str, Any]]:
    path = _research_store_path()
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception as err:
            log.warning("Failed to load research tasks: %s", err)
    return {}


def _save_research_tasks(store: dict[str, dict[str, Any]]) -> None:
    try:
        path = _research_store_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(store, indent=2), encoding="utf-8")
    except Exception as err:
        log.warning("Failed to save research tasks: %s", err)


_task_store: dict[str, dict[str, Any]] = _load_research_tasks()
_background_tasks: set[asyncio.Task[None]] = set()


async def get_research_agent(request: Request) -> AutonomousResearchAgent:
    brain = getattr(request.app.state, "brain", None)
    router_inst = getattr(brain, "_router", None) if brain is not None else None
    return AutonomousResearchAgent(router=router_inst or ModelRouter())


def _resolve_topic(query_topic: str | None, body: ResearchExecuteRequest | None) -> str:
    topic = (body.topic if body is not None and body.topic else query_topic) or ""
    clean = topic.strip()
    if not clean:
        raise HTTPException(status_code=400, detail="Research 'topic' is required.")
    return clean


@router.post("/execute", response_model=dict[str, Any])
async def execute_research(
    request: Request,
    topic: str | None = Query(default=None),
    body: ResearchExecuteRequest | None = Body(default=None),
    agent: AutonomousResearchAgent = Depends(get_research_agent),
) -> dict[str, Any]:
    """Run autonomous research on *topic* synchronously and return the result."""
    clean_topic = _resolve_topic(topic, body)
    task_id = f"res_{abs(hash(clean_topic + str(time.time()))) % 1_000_000}"
    try:
        result = await agent.execute_research(clean_topic)
    except Exception as exc:  # noqa: BLE001
        _task_store[task_id] = {
            "status": "failed",
            "error": str(exc),
            "topic": clean_topic,
            "completed_at": time.time(),
        }
        _save_research_tasks(_task_store)
        raise HTTPException(status_code=500, detail=f"Research failed: {exc}") from exc

    _task_store[task_id] = {
        "status": "completed",
        "topic": clean_topic,
        "result": result,
        "completed_at": time.time(),
    }
    _save_research_tasks(_task_store)
    return {
        "task_id": task_id,
        "status": "completed",
        "topic": clean_topic,
        "result": result,
    }


@router.post("/execute/async", response_model=dict[str, Any])
async def execute_research_async(
    request: Request,
    topic: str | None = Query(default=None),
    body: ResearchExecuteRequest | None = Body(default=None),
    agent: AutonomousResearchAgent = Depends(get_research_agent),
) -> dict[str, Any]:
    """Queue autonomous research in the background and immediately return a task_id."""
    clean_topic = _resolve_topic(topic, body)
    task_id = f"res_{abs(hash(clean_topic + str(time.time()))) % 1_000_000}"
    _task_store[task_id] = {
        "status": "running",
        "topic": clean_topic,
        "started_at": time.time(),
    }
    _save_research_tasks(_task_store)

    async def _runner() -> None:
        try:
            result = await agent.execute_research(clean_topic)
            _task_store[task_id] = {
                "status": "completed",
                "topic": clean_topic,
                "result": result,
                "completed_at": time.time(),
            }
        except Exception as exc:  # noqa: BLE001
            _task_store[task_id] = {
                "status": "failed",
                "topic": clean_topic,
                "error": str(exc),
                "completed_at": time.time(),
            }
        finally:
            _save_research_tasks(_task_store)

    bg_task = asyncio.create_task(_runner())
    _background_tasks.add(bg_task)
    bg_task.add_done_callback(_background_tasks.discard)
    return {"task_id": task_id, "status": "running", "topic": clean_topic}


@router.get("/history", response_model=list[dict[str, Any]])
async def research_history(limit: int = Query(default=25, ge=1, le=100)) -> list[dict[str, Any]]:
    """Return recent research tasks sorted newest-first."""
    items = [
        {
            "task_id": tid,
            "topic": meta.get("topic", ""),
            "status": meta.get("status", "unknown"),
            "started_at": meta.get("started_at"),
            "completed_at": meta.get("completed_at"),
            "sources_count": (meta.get("result") or {}).get("sources_count", 0)
            if isinstance(meta.get("result"), dict)
            else 0,
            "error": meta.get("error"),
        }
        for tid, meta in _task_store.items()
    ]
    items.sort(key=lambda x: float(x.get("completed_at") or x.get("started_at") or 0.0), reverse=True)
    return items[:limit]


@router.delete("/history/{task_id}", response_model=dict[str, Any])
async def delete_research_history(task_id: str) -> dict[str, Any]:
    """Delete a saved research task from history."""
    if task_id not in _task_store:
        raise HTTPException(status_code=404, detail=f"Task {task_id} not found")
    _task_store.pop(task_id, None)
    _save_research_tasks(_task_store)
    return {"status": "deleted", "task_id": task_id}


@router.get("/status/{task_id}", response_model=dict[str, Any])
async def research_status(task_id: str, request: Request) -> dict[str, Any]:
    """Return the current status (and result if completed) of a research task."""
    task = _task_store.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail=f"Task {task_id} not found")
    return {
        "task_id": task_id,
        "status": task["status"],
        "topic": task["topic"],
        "completed_at": task.get("completed_at"),
        "result": task.get("result"),
        "error": task.get("error"),
    }
