"""
Seyal AI API — Planning & Multi-Step Task Routes.

Endpoints for submitting multi-step tasks, retrieving progress, managing plan steps,
and triggering graceful or emergency cancellations.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from seyal_ai.planning.manager import TaskManager
from seyal_ai.utils.logging import get_logger

log = get_logger("api.routes.tasks")

router = APIRouter(prefix="/tasks", tags=["Tasks & Planning"])

# Module-level singleton
_task_manager = TaskManager()


def get_task_manager() -> TaskManager:
    """Get the task manager instance."""
    return _task_manager


# --- Request & Response Models ---


class SubmitTaskRequest(BaseModel):
    goal: str = Field(..., description="High-level user goal description")
    context: dict[str, Any] = Field(default_factory=dict, description="Context variables")
    execute_now: bool = Field(default=True, description="Whether to execute immediately upon planning")


class CancelTaskRequest(BaseModel):
    reason: str = Field(default="User requested cancellation", description="Reason for cancellation")


class EmergencyStopRequest(BaseModel):
    reason: str = Field(default="EMERGENCY STOP triggered via API", description="Reason for emergency stop")


class TaskPermissionActionRequest(BaseModel):
    action: str = Field(default="grant", description="grant | deny")


class ClassifyTaskRequest(BaseModel):
    instruction: str = Field(..., min_length=1, description="Raw instruction to classify")


def _resolve_task_manager(request: Request | None) -> TaskManager:
    if request and hasattr(request.app.state, "brain"):
        brain = request.app.state.brain
        if hasattr(brain, "task_manager") and brain.task_manager:
            return brain.task_manager
    return _task_manager


def _stop_computer_use_agent(request: Request | None) -> bool:
    """Best-effort halt of any active ConversationalComputerUseAgent."""
    stopped = False
    try:
        if request and hasattr(request.app.state, "brain"):
            cu = getattr(request.app.state.brain, "_computer_use_agent", None)
            if cu is not None and hasattr(cu, "stop"):
                cu.stop()
                stopped = True
    except Exception:
        pass
    try:
        from seyal_ai.api.routes import computer_use as cu_routes

        cu_global = getattr(cu_routes, "_COMPUTER_USE_AGENT", None)
        if cu_global is not None and hasattr(cu_global, "stop"):
            cu_global.stop()
            stopped = True
    except Exception:
        pass
    return stopped


def _collect_all_tasks(mgr: TaskManager) -> list[dict[str, Any]]:
    """Combine planner tasks and TelemetryHub computer-use tasks, newest-first."""
    from seyal_ai.core.telemetry_hub import TelemetryHub

    by_id: dict[str, dict[str, Any]] = {}
    for plan in mgr.list_tasks():
        d = plan.to_dict()
        by_id[str(d.get("plan_id", ""))] = d
    for hub_task in TelemetryHub.get_instance().list_tasks():
        tid = str(hub_task.get("plan_id", ""))
        if tid and tid not in by_id:
            by_id[tid] = hub_task

    tasks = list(by_id.values())
    tasks.sort(key=lambda t: float(t.get("created_at") or 0.0), reverse=True)
    return tasks


# --- Routes ---


@router.post("", response_model=dict[str, Any])
async def submit_task(req: SubmitTaskRequest, request: Request) -> dict[str, Any]:
    """Submit a high-level goal, generate a multi-step plan, and optionally execute it."""
    if not req.goal.strip():
        raise HTTPException(status_code=400, detail="Task goal cannot be blank.")
    mgr = _resolve_task_manager(request)

    plan = await mgr.submit_goal(goal_text=req.goal, context=req.context)

    if req.execute_now:
        from seyal_ai.planning.task_types import TaskPermissionState
        from seyal_ai.planning.types import PlanStatus

        needs_clarif, clarif_question = mgr.planner.check_missing_clarifications(req.goal)
        if needs_clarif:
            plan.status = PlanStatus.PAUSED
            return {
                "plan": plan.to_dict(),
                "execution": None,
                "awaiting": "clarification",
                "question": clarif_question,
            }
        if plan.permission_state in (
            TaskPermissionState.PENDING.value,
            TaskPermissionState.DENIED.value,
        ):
            plan.status = PlanStatus.PAUSED
            return {
                "plan": plan.to_dict(),
                "execution": None,
                "awaiting": "permission",
            }

        exec_result = await mgr.execute_task(plan)
        return {
            "plan": plan.to_dict(),
            "execution": exec_result.to_dict(),
        }

    return {
        "plan": plan.to_dict(),
        "execution": None,
    }


@router.get("", response_model=dict[str, Any])
async def list_tasks(request: Request) -> dict[str, Any]:
    """List all tracked plans and live computer-use tasks, newest-first."""
    mgr = _resolve_task_manager(request)
    tasks = _collect_all_tasks(mgr)
    return {
        "count": len(tasks),
        "tasks": tasks,
    }


@router.delete("/finished", response_model=dict[str, Any])
async def purge_finished_tasks(request: Request) -> dict[str, Any]:
    """Purge all completed, failed, and cancelled tasks from backend memory."""
    from seyal_ai.core.telemetry_hub import TelemetryHub

    mgr = _resolve_task_manager(request)
    purged_plans = mgr.purge_finished_tasks()
    purged_hub = TelemetryHub.get_instance().purge_finished_tasks()
    remaining = _collect_all_tasks(mgr)
    return {
        "purged": purged_plans + purged_hub,
        "count": len(remaining),
        "tasks": remaining,
    }


@router.post("/emergency/stop", response_model=dict[str, Any])
async def trigger_emergency_stop(
    req: EmergencyStopRequest, request: Request
) -> dict[str, Any]:
    """Immediately halt all active plans, telemetry tasks, and computer-use execution."""
    from seyal_ai.core.telemetry_hub import TelemetryHub

    mgr = _resolve_task_manager(request)
    result = mgr.emergency_stop(reason=req.reason)
    hub_cancelled = TelemetryHub.get_instance().cancel_all_active(reason=req.reason)
    cu_stopped = _stop_computer_use_agent(request)
    result["telemetry_tasks_cancelled"] = hub_cancelled
    result["computer_use_stopped"] = cu_stopped
    return {
        "emergency_stop": True,
        "details": result,
    }


@router.post("/classify", response_model=dict[str, Any])
async def classify_task(req: ClassifyTaskRequest) -> dict[str, Any]:
    """Classify user instruction into intent (notify vs task) and type (1-4)."""
    from seyal_ai.planning.task_classifier import task_semantic_classifier

    spec = await task_semantic_classifier.classify_instruction(req.instruction)
    return spec.model_dump()


@router.get("/{task_id}", response_model=dict[str, Any])
async def get_task_details(task_id: str, request: Request) -> dict[str, Any]:
    """Get the full plan and step details for a specific task."""
    mgr = _resolve_task_manager(request)

    plan = mgr.get_task(task_id)
    if plan:
        progress = mgr.get_task_progress(task_id)
        return {
            "task": plan.to_dict(),
            "progress": progress.to_dict() if progress else None,
        }

    from seyal_ai.core.telemetry_hub import TelemetryHub

    hub_state = TelemetryHub.get_instance()._active_tasks.get(task_id)
    if hub_state is not None:
        return {"task": hub_state.to_task_dict(), "progress": None}

    raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found")


@router.post("/{task_id}/execute", response_model=dict[str, Any])
async def execute_task_by_id(task_id: str, request: Request) -> dict[str, Any]:
    """Execute a previously submitted plan."""
    mgr = _resolve_task_manager(request)

    plan = mgr.get_task(task_id)
    if not plan:
        raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found")

    result = await mgr.execute_task(plan)
    return {
        "task": plan.to_dict(),
        "result": result.to_dict(),
    }


@router.post("/{task_id}/cancel", response_model=dict[str, Any])
async def cancel_task_by_id(
    task_id: str, req: CancelTaskRequest, request: Request
) -> dict[str, Any]:
    """Gracefully cancel a running, pending, or paused task (planner or computer-use)."""
    from seyal_ai.core.telemetry_hub import TelemetryHub

    mgr = _resolve_task_manager(request)
    plan_cancelled = mgr.cancel_task(task_id, reason=req.reason)
    hub_cancelled = TelemetryHub.get_instance().cancel_task(task_id, reason=req.reason)
    if hub_cancelled:
        _stop_computer_use_agent(request)

    if not plan_cancelled and not hub_cancelled:
        raise HTTPException(
            status_code=404,
            detail=f"Active task '{task_id}' not found or already stopped",
        )

    return {
        "success": True,
        "task_id": task_id,
        "reason": req.reason,
    }


@router.post("/{task_id}/permission", response_model=dict[str, Any])
async def update_task_permission(
    task_id: str, req: TaskPermissionActionRequest, request: Request
) -> dict[str, Any]:
    """Grant or deny permission for a pending Type 2, 3, or 4 task or paused confirmation step."""
    action = req.action.strip().lower()
    if action not in ("grant", "deny"):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid permission action '{req.action}'. Must be 'grant' or 'deny'.",
        )

    mgr = _resolve_task_manager(request)
    plan = mgr.get_task(task_id)
    if not plan:
        raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found")

    from seyal_ai.planning.task_types import TaskPermissionState
    from seyal_ai.planning.types import PlanStatus

    if action == "grant":
        plan.permission_state = TaskPermissionState.GRANTED.value
        execution = await mgr.execute_task(plan)
        return {
            "task_id": task_id,
            "status": "permission_granted",
            "task": plan.to_dict(),
            "execution": execution.to_dict(),
        }
    else:
        plan.permission_state = TaskPermissionState.DENIED.value
        plan.status = PlanStatus.CANCELLED
        plan.error = "Permission denied by operator"
        return {"task_id": task_id, "status": "permission_denied", "task": plan.to_dict()}

