"""
Goal Pipeline, Macro Expansion, and Compound Multi-Intent Execution.
"""

from __future__ import annotations

import asyncio
import sys
from typing import TYPE_CHECKING, Any

from seyal_ai.agents.computer_use.decomposition import decompose_user_intents
from seyal_ai.agents.computer_use.protocol import AgentStatus, StepRecord
from seyal_ai.utils.logging import get_logger

if TYPE_CHECKING:
    from seyal_ai.llm.router import ModelRouter
    from seyal_ai.utils.events import EventBus

log = get_logger("agents.computer_use.execution.pipeline")


_EXCLUSIVE_GUI_MARKERS: tuple[str, ...] = (
    "click ", "double click", "right click", "type into", "drag and drop",
    "scroll down", "scroll up", "press key", "hotkey",
)


def _is_parallel_safe_subgoal(sub_goal: str) -> bool:
    """Return True if a sub-goal runs via backend autonomous tools without exclusive desktop GUI focus."""
    lowered = sub_goal.lower().strip()
    if not lowered:
        return False
    if any(marker in lowered for marker in _EXCLUSIVE_GUI_MARKERS):
        return False
    try:
        from seyal_ai.core.orchestrator import is_autonomous_tool_goal

        return is_autonomous_tool_goal(sub_goal)
    except Exception:
        return False


def _get_agent_attr(name: str, fallback: Any) -> Any:
    mod = sys.modules.get("seyal_ai.agents.computer_use.agent")
    return getattr(mod, name, fallback) if mod else fallback


class PipelineExecutionMixin:
    """Provides methods for goal pipeline management, macro expansion, and compound multi-intent execution."""

    if TYPE_CHECKING:
        _router: ModelRouter
        _event_bus: EventBus
        _status: AgentStatus
        _is_task_running: bool
        _stop_requested: bool
        _pivot_requested: bool
        _pivot_goal: str | None
        _current_task: str
        _history: list[StepRecord]

        async def _classify_and_store_memory(self, user_input: str) -> None: ...
        async def _execute_single_goal_flow(self, goal: str) -> dict[str, Any]: ...

    async def run_goal(self, goal: str, auto_confirm: bool = False) -> dict[str, Any]:
        """
        Execute an end-to-end goal as a Unified Dual-Engine (Chatbot + Computer-Use Agent).
        """
        self._stop_requested = False
        self._pivot_requested = False
        self._pivot_goal = None
        self._current_task = goal
        self._history.clear()
        self._is_task_running = False
        self._status = AgentStatus.IDLE

        # Background 3-Tier memory learning (LOW discarded, MEDIUM/HIGH stored)
        asyncio.create_task(self._classify_and_store_memory(goal))

        # 0. Custom Voice Macros & Compound Automations
        try:
            from seyal_ai.accessibility.custom_commands import CustomCommandManager
            cmd_mgr = CustomCommandManager()
            expanded_actions = cmd_mgr.match_and_expand(goal)
            if expanded_actions and len(expanded_actions) > 1:
                log.info("Expanded custom macro '%s' into %d actions: %s", goal, len(expanded_actions), expanded_actions)
                return await self._run_compound_goals(expanded_actions, original_instruction=goal)
        except Exception as macro_err:
            log.debug("Macro expansion notice: %s", macro_err)

        # Case 1: Dynamic Multi-Intent Decomposition (Zero Hardcoding)
        decomp_fn = _get_agent_attr("decompose_user_intents", decompose_user_intents)
        sub_goals = await decomp_fn(goal, self._router)
        if len(sub_goals) > 1:
            log.info("Compound Multi-Intent detected (%d sub-goals): %s", len(sub_goals), sub_goals)
            return await self._run_compound_goals(sub_goals, original_instruction=goal)

        return await self._execute_single_goal_flow(goal)

    async def _run_compound_goals(self, sub_goals: list[str], original_instruction: str) -> dict[str, Any]:
        """
        Executes compound sub-goals with true parallel worker concurrency for
        tool-based sub-goals (camera, docs, research, 3D, Android ADB, reminders/persona)
        while keeping exclusive GUI mouse/keyboard goals serialized safely.
        """
        self._is_task_running = True
        indexed_goals = [(idx, sg, _is_parallel_safe_subgoal(sg)) for idx, sg in enumerate(sub_goals)]
        parallel_items = [(idx, sg) for idx, sg, is_par in indexed_goals if is_par]
        serial_items = [(idx, sg) for idx, sg, is_par in indexed_goals if not is_par]

        results_by_idx: dict[int, dict[str, Any]] = {}
        final_status = "completed"
        final_error: str | None = None
        pending_question: str | None = None
        parallel_workers_used = 0

        # Launch parallel-safe autonomous tool workers concurrently right away
        parallel_tasks: list[asyncio.Task[tuple[int, dict[str, Any]]]] = []
        if len(parallel_items) >= 2 or (parallel_items and serial_items):
            parallel_workers_used = len(parallel_items)
            log.info(
                "Launching %d parallel worker task(s) alongside %d serial task(s)",
                len(parallel_items),
                len(serial_items),
            )

            async def _run_indexed(worker_idx: int, worker_goal: str) -> tuple[int, dict[str, Any]]:
                try:
                    return worker_idx, await self._execute_single_goal_flow(worker_goal)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    log.warning("Parallel worker [%d] failed: %s", worker_idx + 1, exc)
                    return worker_idx, {
                        "status": "failed",
                        "narration": f"Worker error: {exc}",
                        "error": str(exc),
                        "steps_executed": 0,
                    }

            for idx, sg in parallel_items:
                parallel_tasks.append(asyncio.create_task(_run_indexed(idx, sg)))
        else:
            # Single item (or all serial): keep ordered execution
            serial_items = [(idx, sg) for idx, sg, _ in indexed_goals]

        # Run serial/GUI items sequentially while parallel workers run in the background
        for order_pos, (idx, sub_goal) in enumerate(serial_items):
            if self._stop_requested:
                log.info("Compound execution halted by emergency stop.")
                final_status = "stopped"
                break
            if self._pivot_requested and self._pivot_goal:
                log.info("Mid-task pivot engaged during compound execution: %s", self._pivot_goal)
                for ptask in parallel_tasks:
                    ptask.cancel()
                self._pivot_requested = False
                piv_goal = self._pivot_goal
                self._pivot_goal = None
                return await self.run_goal(piv_goal)

            log.info("Executing Serial Sub-Goal [%d/%d]: '%s'", idx + 1, len(sub_goals), sub_goal)
            res = await self._execute_single_goal_flow(sub_goal)
            results_by_idx[idx] = res
            narr = res.get("narration") or ""
            res_status = res.get("status", "completed")
            if res_status in ("stopped", "permission_blocked", "failed", "waiting_user"):
                final_status = res_status
                final_error = res.get("error") or res.get("reason")
                pending_question = res.get("question")
                break

            if (order_pos < len(serial_items) - 1 or parallel_tasks) and narr:
                await self._event_bus.emit(
                    "computer_use.narrate",
                    {"narration": narr, "step": idx + 1, "is_pipelined": True},
                )

        # Gather parallel workers as each finishes, emitting live voice narration
        if parallel_tasks:
            if final_status == "stopped":
                for ptask in parallel_tasks:
                    if not ptask.done():
                        ptask.cancel()
            for done_coro in asyncio.as_completed(parallel_tasks):
                try:
                    matched_idx, res = await done_coro
                except asyncio.CancelledError:
                    continue
                results_by_idx[matched_idx] = res
                narr = res.get("narration") or ""
                if narr:
                    await self._event_bus.emit(
                        "computer_use.narrate",
                        {
                            "narration": narr,
                            "step": matched_idx + 1,
                            "is_pipelined": True,
                            "parallel": True,
                        },
                    )

        # Merge results cleanly in the original instruction order
        combined_narrations: list[str] = []
        combined_tools: list[dict[str, Any]] = []
        total_steps = 0
        for idx in range(len(sub_goals)):
            res = results_by_idx.get(idx)
            if not res:
                continue
            narr = (res.get("narration") or "").strip()
            if narr:
                combined_narrations.append(narr)
            total_steps += int(res.get("steps_executed", 0) or 0)
            if isinstance(res.get("tools_used"), list):
                combined_tools.extend(res["tools_used"])
            if final_status == "completed" and res.get("status") == "failed":
                final_status = "partial_failure"
                final_error = final_error or res.get("error") or res.get("reason")

        self._is_task_running = False
        final_narr = (
            " ".join(combined_narrations)
            if combined_narrations
            else (final_error or "Completed your requests!")
        )
        payload: dict[str, Any] = {
            "status": final_status,
            "intent": "TASK",
            "is_task": True,
            "goal": original_instruction,
            "narration": final_narr,
            "sub_goals_executed": len(results_by_idx),
            "parallel_workers_used": parallel_workers_used,
            "tools_used": combined_tools,
            "steps_executed": total_steps,
            "total_steps": total_steps,
            "history": self._history,
        }
        if final_error:
            payload["error"] = final_error
        if pending_question:
            payload["question"] = pending_question
        return payload
