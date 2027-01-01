"""
Seyal AI API — Conversational Computer-Use Agent Endpoints.

Provides REST and telemetry endpoints for autonomous computer-use tasks,
live conversational steering, screen element inspection, and emergency controls.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from seyal_ai.agents.computer_use.actions import ComputerActionExecutor
from seyal_ai.agents.computer_use.agent import (
    UNIVERSAL_CONVO_FALLBACK,
    ConversationalComputerUseAgent,
    generate_task_acknowledgment,
)
from seyal_ai.agents.computer_use.protocol import (
    ActionType,
    AgentStatus,
    ComputerAction,
    SteeringInstruction,
)
from seyal_ai.llm.prompts.language_guardrail import (
    get_localized_response,
    get_user_language_profile,
)
from seyal_ai.utils.logging import get_logger

log = get_logger("api.routes.computer_use")

router = APIRouter(prefix="/computer-use", tags=["Conversational Computer Use"])

# Global singleton instance of the computer use agent for live session management
_COMPUTER_USE_AGENT: ConversationalComputerUseAgent | None = None


def get_agent(request: Request | None = None) -> ConversationalComputerUseAgent:
    global _COMPUTER_USE_AGENT
    if request is not None:
        brain = getattr(request.app.state, "brain", None)
        if brain is not None and getattr(brain, "computer_use_agent", None) is not None:
            return brain.computer_use_agent
    if _COMPUTER_USE_AGENT is None:
        _COMPUTER_USE_AGENT = ConversationalComputerUseAgent()
    return _COMPUTER_USE_AGENT


def _serialize_step_history(history: list[Any]) -> list[dict[str, Any]]:
    """Convert StepRecord dataclass instances into JSON-serializable dictionaries."""
    serialized: list[dict[str, Any]] = []
    for item in history or []:
        if isinstance(item, dict):
            serialized.append(item)
        else:
            action = getattr(item, "action", None)
            serialized.append(
                {
                    "step": getattr(item, "step_number", 0),
                    "thought": getattr(item, "thought", ""),
                    "action": str(getattr(action, "action_type", "")) if action else "",
                    "coordinates": [getattr(action, "x", None), getattr(action, "y", None)] if action else [None, None],
                    "success": bool(getattr(item, "success", True)),
                    "elapsed_seconds": getattr(item, "elapsed_seconds", 0.0),
                }
            )
    return serialized


class RunGoalRequest(BaseModel):
    goal: str = Field(..., description="The conversational computer-use goal to achieve.")
    max_steps: int = Field(default=20, ge=1, le=50, description="Max iterative steps.")
    auto_confirm: bool = Field(default=False, description="Auto-confirm standard actions.")
    conversation_id: str | None = Field(default=None, description="Optional conversation ID to append to.")


class SteerRequest(BaseModel):
    instruction: str = Field(..., description="Conversational guidance or correction instruction.")
    interrupt: bool = Field(default=True, description="Whether to interrupt current sub-action immediately.")


class DirectActionRequest(BaseModel):
    action_type: str = Field(..., description="Action primitive: click, double_click, right_click, type_text, hotkey, mouse_scroll, open_app, focus_window, window_close")
    x: int | None = None
    y: int | None = None
    text: str | None = None
    app_name: str | None = None
    key: str | None = None
    direction: str = "down"
    amount: int = 3


@router.get("/status")
async def get_computer_use_status(request: Request) -> dict[str, Any]:
    """Get current status, telemetry, and step history of the computer-use agent."""
    agent = get_agent(request)
    is_task_running = getattr(agent, "is_task_running", False)
    return {
        "status": str(agent.status),
        "is_task": bool(is_task_running),
        "history_count": len(agent.history),
        "history": _serialize_step_history(agent.history),
    }


@router.post("/run")
async def run_computer_use_goal(
    req: RunGoalRequest,
    background_tasks: BackgroundTasks,
    request: Request,
) -> dict[str, Any]:
    """Start an autonomous conversational computer-use goal or handle stop commands."""
    agent = get_agent(request)
    goal_lower = req.goal.strip().lower()

    from seyal_ai.core.telemetry_hub import TelemetryHub
    from seyal_ai.planning.steering_router import IntentClassification, SteeringIntentRouter

    is_running = agent.status in (AgentStatus.ACTING, AgentStatus.THINKING, AgentStatus.OBSERVING) or getattr(agent, "is_task_running", False)

    # 1. If agent is currently running a task, handle via intelligent 3-Way Intent Router
    if is_running:
        router = SteeringIntentRouter()
        active_goal = getattr(agent, "_active_goal", None)
        intent_res = await router.classify(req.goal, active_task_goal=active_goal)

        if intent_res.category == IntentClassification.CANCEL:
            agent.request_stop()
            agent._status = AgentStatus.IDLE
            mt, kl = get_user_language_profile()
            return {
                "status": "stopped",
                "narration": get_localized_response("stop_operation", mt, kl, current_input=req.goal),
                "conversation_id": req.conversation_id,
                "steps_executed": len(agent.history),
            }

        if intent_res.category == IntentClassification.STATUS_QUERY:
            telemetry_narrative = TelemetryHub.get_instance().get_live_status_narrative()
            if not telemetry_narrative:
                telemetry_narrative = f"Task '{active_goal or 'Computer Task'}' is currently running."
            return {
                "status": "in_progress",
                "narration": telemetry_narrative,
                "conversation_id": req.conversation_id,
                "steps_executed": len(agent.history),
            }

        if intent_res.category == IntentClassification.SIDE_QUERY:
            # Answer side query concurrently without stopping the background task!
            brain = getattr(request.app.state, "brain", None)
            if brain:
                side_resp = await brain.process(
                    req.goal,
                    allow_tools=False,
                    conversation_id=req.conversation_id,
                )
            else:
                side_resp = "Got it! Keeping the task running while we chat."
            return {
                "status": "in_progress",
                "narration": side_resp,
                "conversation_id": req.conversation_id,
                "steps_executed": len(agent.history),
            }

        if intent_res.category in (IntentClassification.STEER, IntentClassification.PIVOT):
            await agent.steer(req.goal)
            return {
                "status": "steered",
                "narration": f"Steering received: {req.goal}",
                "conversation_id": req.conversation_id,
                "steps_executed": len(agent.history),
            }

        # New task requested: gracefully stop prior task to start new goal
        log.info("Starting new task requested while agent was busy; transitioning to: %s", req.goal)
        agent.request_stop()
        await asyncio.sleep(0.3)
        agent._status = AgentStatus.IDLE

    # 2. If idle and received a standalone stop/halt command
    elif any(goal_lower == kw or goal_lower.startswith(kw + " ") for kw in ("stop", "cancel", "niruthu", "pause", "halt", "quit", "exit")):
        agent.request_stop()
        agent._status = AgentStatus.IDLE
        mt, kl = get_user_language_profile()
        return {
            "status": "stopped",
            "narration": get_localized_response("stop_operation", mt, kl, current_input=req.goal),
            "conversation_id": req.conversation_id,
            "steps_executed": len(agent.history),
        }

    # 3. Launch task
    result = await agent.run_goal(goal=req.goal, auto_confirm=req.auto_confirm)

    return result


@router.post("/stream")
async def stream_computer_use_goal(
    req: RunGoalRequest,
    request: Request,
):
    """
    Stream conversational or computer-use responses in real-time using Server-Sent Events (SSE).
    """
    agent = get_agent(request)
    goal_lower = req.goal.strip().lower()

    # 1. Stop keywords check
    stop_keywords = [
        "stop", "cancel", "halt", "quit", "exit", "stop it", "stop opening", "stop task",
        "niruthu", "niruthappa", "cancel pannu", "stop pannu", "vendaam", "venaam",
    ]
    if any(goal_lower == kw or goal_lower.startswith("stop ") or goal_lower.startswith("cancel ") or goal_lower.startswith("niruthu ") for kw in stop_keywords):
        agent.request_stop()
        agent._status = AgentStatus.IDLE
        mt, kl = get_user_language_profile()
        async def stop_generator():
            data = json.dumps({
                "type": "done",
                "status": "stopped",
                "narration": get_localized_response("stop_operation", mt, kl),
                "conversation_id": req.conversation_id,
                "steps_executed": len(agent.history),
                "is_task": False,
            })
            yield f"data: {data}\n\n"
        return StreamingResponse(stop_generator(), media_type="text/event-stream")

    # 2. Busy handling
    if agent.status in (AgentStatus.ACTING, AgentStatus.THINKING, AgentStatus.OBSERVING):
        log.info("Agent is busy; auto-stopping prior task: %s", req.goal)
        agent.request_stop()
        await asyncio.sleep(0.3)
        agent._status = AgentStatus.IDLE

    active_conv_id = req.conversation_id or str(uuid.uuid4())

    # Classify intent (instantaneous < 0.1ms deterministic routing)
    intent = await agent._classify_intent(req.goal)

    async def sse_generator():
        collected_chunks = []
        if intent in ("CHAT", "CONVERSATION", "CONVERSATION_GREETING"):
            yield f"data: {json.dumps({'type': 'start', 'conversation_id': active_conv_id, 'is_task': False})}\n\n"
            async for chunk in agent.stream_conversational_query(req.goal):
                collected_chunks.append(chunk)
                yield f"data: {json.dumps({'type': 'chunk', 'text': chunk})}\n\n"

            full_text = "".join(collected_chunks).strip() or UNIVERSAL_CONVO_FALLBACK
            yield f"data: {json.dumps({'type': 'done', 'conversation_id': active_conv_id, 'narration': full_text, 'is_task': False, 'status': 'completed'})}\n\n"
        elif intent == "SYSTEM_WEATHER":
            yield f"data: {json.dumps({'type': 'start', 'conversation_id': active_conv_id, 'is_task': False})}\n\n"
            res = await agent._handle_weather_query(req.goal)
            narr = res.get("narration", "")
            yield f"data: {json.dumps({'type': 'chunk', 'text': narr})}\n\n"
            yield f"data: {json.dumps({'type': 'done', 'conversation_id': active_conv_id, 'narration': narr, 'is_task': False, 'status': 'completed'})}\n\n"
        elif intent == "SYSTEM_BATTERY":
            yield f"data: {json.dumps({'type': 'start', 'conversation_id': active_conv_id, 'is_task': False})}\n\n"
            res = await agent._handle_battery_query(req.goal)
            narr = res.get("narration", "")
            yield f"data: {json.dumps({'type': 'chunk', 'text': narr})}\n\n"
            yield f"data: {json.dumps({'type': 'done', 'conversation_id': active_conv_id, 'narration': narr, 'is_task': False, 'status': 'completed'})}\n\n"
        else:
            # OS Task execution
            try:
                ack_narration = await generate_task_acknowledgment(req.goal, agent._router)
                yield f"data: {json.dumps({'type': 'start', 'conversation_id': active_conv_id, 'is_task': True})}\n\n"
                yield f"data: {json.dumps({'type': 'ack', 'text': ack_narration})}\n\n"

                result = await agent.run_goal(goal=req.goal, auto_confirm=req.auto_confirm)
                final_narr = result.get("narration") or ack_narration
                serialized_history = _serialize_step_history(result.get("history", []))
                steps_taken = len(serialized_history)
                final_status = result.get("status", "completed")

                yield f"data: {json.dumps({'type': 'done', 'conversation_id': active_conv_id, 'narration': final_narr, 'is_task': True, 'status': final_status, 'error': result.get('error'), 'history': serialized_history, 'steps_executed': steps_taken})}\n\n"
            except Exception as stream_err:
                log.exception("Computer-use SSE stream error: %s", stream_err)
                err_msg = f"Computer-use execution error: {stream_err}"
                yield f"data: {json.dumps({'type': 'done', 'conversation_id': active_conv_id, 'narration': err_msg, 'is_task': True, 'status': 'failed', 'error': err_msg, 'history': [], 'steps_executed': 0})}\n\n"

    return StreamingResponse(
        sse_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/steer")
async def steer_computer_use(req: SteerRequest, request: Request) -> dict[str, Any]:
    """Inject conversational guidance mid-execution into the active Computer-Use agent."""
    agent = get_agent(request)
    await agent.steer(SteeringInstruction(instruction=req.instruction, interrupt_current_action=req.interrupt))
    return {
        "status": "steered",
        "instruction": req.instruction,
        "message": "Conversational steering instruction queued successfully.",
    }


@router.post("/stop")
async def stop_computer_use(request: Request) -> dict[str, Any]:
    """Emergency stop any currently running computer-use operation."""
    agent = get_agent(request)
    agent.request_stop()
    return {
        "status": "stopped",
        "message": "Emergency stop signal sent to Computer-Use Agent.",
    }


@router.get("/observe")
async def observe_screen_state(
    request: Request,
    tag_elements: bool | None = None,
    mask_sensitive: bool | None = None,
) -> dict[str, Any]:
    """Capture live screen state with Set-of-Marks grounding, sensitive-field masking, and permission enforcement."""
    from seyal_ai.security.permissions import PermissionScope, get_permission_engine

    settings = getattr(request.app.state, "settings", None)
    perm_storage = settings.resolved_data_dir / "permissions.json" if settings is not None else None
    perm_engine = get_permission_engine(storage_path=perm_storage)
    screen_status = perm_engine.get_scope_status(PermissionScope.SCREEN_CAPTURE)
    if screen_status is not None and (screen_status.mode == "block" or not screen_status.granted):
        return {
            "status": "blocked",
            "blocked": True,
            "error": "Screen Capture & Multimodal Vision permission is blocked in Settings → Permissions.",
            "screen_width": 0,
            "screen_height": 0,
            "active_window": "",
            "detected_elements_count": 0,
            "detected_elements": [],
            "masked_regions_count": 0,
            "image_mime": "image/png",
            "som_base64_image": None,
            "base64_image": None,
            "timestamp": 0.0,
        }

    agent = get_agent(request)
    obs = await agent.observe(tag_elements=tag_elements, mask_sensitive=mask_sensitive)
    if not obs.blocked:
        perm_engine.record_access(PermissionScope.SCREEN_CAPTURE, accessor="Screen Observer")
    return {
        "status": "blocked" if obs.blocked else "observed",
        "blocked": bool(obs.blocked),
        "error": obs.error,
        "screen_width": obs.screen_width,
        "screen_height": obs.screen_height,
        "active_window": obs.active_window,
        "detected_elements_count": len(obs.detected_elements),
        "detected_elements": obs.detected_elements,
        "masked_regions_count": obs.masked_regions_count,
        "image_mime": obs.image_mime,
        "som_base64_image": obs.som_base64_image,
        "base64_image": obs.base64_image,
        "timestamp": obs.timestamp,
    }


@router.post("/action")
async def execute_direct_action(req: DirectActionRequest, request: Request) -> dict[str, Any]:
    """Directly execute a single low-level computer action using the active runtime executor."""
    try:
        act_type = ActionType(req.action_type)
    except ValueError as err:
        raise HTTPException(
            status_code=400, detail=f"Unsupported action type '{req.action_type}'"
        ) from err

    agent = get_agent(request)
    executor = getattr(agent, "_executor", None) or ComputerActionExecutor()
    action = ComputerAction(
        action_type=act_type,
        x=req.x,
        y=req.y,
        text=req.text,
        app_name=req.app_name,
        key=req.key,
        direction=req.direction,
        amount=req.amount,
    )
    result = await executor.execute(action)
    return result


@router.get("/welcome")
async def get_welcome_greeting(request: Request, user_name: str = "Friend") -> dict[str, Any]:
    """Generate dynamic, context-aware personalized welcome greeting based on memory and time of day."""
    agent = get_agent(request)
    greeting = await agent.generate_welcome_greeting(user_name=user_name)
    return {"greeting": greeting}
