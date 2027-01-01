"""
Seyal AI Planning — Task Manager.

Central manager coordinating goal decomposition, task tracking, execution lifecycle,
cancellation tokens, and emergency stop systems.
"""

from __future__ import annotations

import re
import time
from typing import Any

from seyal_ai.core.confirmation import ConfirmationManager
from seyal_ai.llm.router import ModelRouter
from seyal_ai.planning.cancellation import CancellationManager
from seyal_ai.planning.executor import PlanExecutionEngine
from seyal_ai.planning.planner import TaskPlanner
from seyal_ai.planning.progress import ProgressTracker
from seyal_ai.planning.retry import RetrySystem
from seyal_ai.planning.tool_selector import ToolSelector
from seyal_ai.planning.types import ExecutionResult, Plan, PlanStatus, TaskGoal, TaskProgress
from seyal_ai.planning.verifier import ResultVerifier
from seyal_ai.tools.executor import ToolExecutor
from seyal_ai.tools.registry import ToolRegistry
from seyal_ai.utils.logging import get_logger

log = get_logger("planning.manager")

# Heuristic patterns identifying multi-step requests
_MULTI_STEP_PATTERNS = [
    re.compile(r"\b(?:find|search)\b.*\b(?:convert|rename|send|transfer)\b", re.IGNORECASE),
    re.compile(r"\b(?:first|then|after that|finally|and then)\b", re.IGNORECASE),
    re.compile(r"\b(?:convert\s+to\s+pdf\s+and\s+send)\b", re.IGNORECASE),
    re.compile(r"\b(?:step\s+1|step\s+2)\b", re.IGNORECASE),
    re.compile(r"\b(?:download\s+.*and\s+open)\b", re.IGNORECASE),
    re.compile(r"\b(?:create\s+.*and\s+deploy)\b", re.IGNORECASE),
]


class TaskManager:
    """
    Central task and plan management engine for Seyal AI.
    """

    def __init__(
        self,
        router: ModelRouter | None = None,
        registry: ToolRegistry | None = None,
        tool_executor: ToolExecutor | None = None,
        confirmation_manager: ConfirmationManager | None = None,
    ) -> None:
        self.planner = TaskPlanner(router=router)
        self.cancellation = CancellationManager()
        self.progress = ProgressTracker()
        self.retry_system = RetrySystem()
        self.verifier = ResultVerifier()
        self.tool_selector = ToolSelector(registry=registry)
        self.tool_executor = tool_executor
        self.confirmation_manager = confirmation_manager or ConfirmationManager()

        self.execution_engine = PlanExecutionEngine(
            tool_selector=self.tool_selector,
            tool_executor=self.tool_executor,
            confirmation_manager=self.confirmation_manager,
            progress_tracker=self.progress,
            retry_system=self.retry_system,
            verifier=self.verifier,
        )

        self._plans: dict[str, Plan] = {}
        self._active_plan_id: str | None = None

    @property
    def active_plan(self) -> Plan | None:
        """Get the currently active plan if one is in progress."""
        if self._active_plan_id:
            return self._plans.get(self._active_plan_id)
        return None

    def is_multi_step_goal(self, text: str) -> bool:
        """
        Check if a user input looks like a multi-step task requiring the planning agent.
        """
        stripped = text.strip()
        for pat in _MULTI_STEP_PATTERNS:
            if pat.search(stripped):
                return True
        # Also check clauses separated by commas/and
        clauses = re.split(r",\s*|\s+and\s+|\s+then\s+", stripped)
        action_verbs = {"find", "search", "convert", "rename", "send", "transfer", "open", "delete", "copy", "verify"}
        verb_count = sum(1 for c in clauses if any(c.lower().strip().startswith(v) for v in action_verbs))
        return verb_count >= 2

    async def submit_goal(
        self, goal_text: str, context: dict[str, Any] | None = None
    ) -> Plan:
        """
        Create a new multi-step Plan for a goal and register it.
        """
        task_goal = TaskGoal(description=goal_text, context=context or {})
        plan = await self.planner.create_plan(task_goal)
        self._plans[plan.plan_id] = plan
        return plan

    async def execute_task(self, plan: Plan) -> ExecutionResult:
        """
        Execute an existing plan with cancellation management.
        """
        self._plans[plan.plan_id] = plan
        self._active_plan_id = plan.plan_id
        token = self.cancellation.create_token(plan.plan_id)

        try:
            result = await self.execution_engine.execute_plan(plan, token=token)
            return result
        finally:
            if self._active_plan_id == plan.plan_id:
                self._active_plan_id = None

    async def run_goal(
        self, goal_text: str, context: dict[str, Any] | None = None
    ) -> ExecutionResult:
        """
        High-level helper: Decomposes goal into plan and executes it immediately.
        """
        plan = await self.submit_goal(goal_text, context=context)
        return await self.execute_task(plan)

    def cancel_active_task(self, reason: str = "User requested cancellation") -> bool:
        """
        Gracefully cancel the currently active task.
        """
        if not self._active_plan_id:
            return False
        return self.cancel_task(self._active_plan_id, reason=reason)

    def cancel_task(self, plan_id: str, reason: str = "User requested cancellation") -> bool:
        """
        Cancel any tracked plan (running, pending, planning, or paused/waiting_permission).
        """
        token_cancelled = self.cancellation.cancel_task(plan_id, reason=reason)
        plan = self._plans.get(plan_id)
        if plan is not None and not plan.is_finished:
            plan.status = PlanStatus.CANCELLED
            plan.error = reason
            plan.completed_at = time.time()
            if self._active_plan_id == plan_id:
                self._active_plan_id = None
            return True
        return token_cancelled

    def emergency_stop(self, reason: str = "Seyal AI STOP emergency triggered") -> dict[str, Any]:
        """
        Immediately halt all active and paused tasks and background processes.
        """
        result = self.cancellation.emergency_stop(plan_id=None, reason=reason)
        now = time.time()
        stopped_plan_ids: list[str] = []
        for pid, plan in self._plans.items():
            if not plan.is_finished:
                plan.status = PlanStatus.CANCELLED
                plan.error = reason
                plan.completed_at = now
                stopped_plan_ids.append(pid)
        self._active_plan_id = None
        result["stopped_plans"] = stopped_plan_ids
        return result

    def purge_finished_tasks(self) -> int:
        """Remove finished plans (completed, failed, cancelled) while preserving active/paused plans."""
        finished_ids = [pid for pid, plan in self._plans.items() if plan.is_finished]
        for pid in finished_ids:
            del self._plans[pid]
        if finished_ids:
            log.info("Task manager purged %d finished task(s)", len(finished_ids))
        return len(finished_ids)

    def cleanup_expired_tasks(self, max_age_days: int = 30) -> int:
        """Purge tasks older than max_age_days (30 days default)."""
        cutoff = time.time() - (max_age_days * 86400)
        expired_ids = [
            pid
            for pid, p in self._plans.items()
            if getattr(p, "created_at", None) and p.created_at < cutoff
        ]
        for pid in expired_ids:
            del self._plans[pid]
            log.info("Task manager purged expired task %s (max_age_days=%s)", pid, max_age_days)
        return len(expired_ids)


    def get_task(self, plan_id: str) -> Plan | None:
        """Retrieve a plan by its ID."""
        self.cleanup_expired_tasks(30)
        return self._plans.get(plan_id)

    def get_task_progress(self, plan_id: str) -> TaskProgress | None:
        """Retrieve the progress metrics for a plan."""
        return self.progress.get_progress(plan_id)

    def list_tasks(self, max_age_days: int = 30) -> list[Plan]:
        """List all tracked plans, automatically deleting any tasks older than 30 days."""
        self.cleanup_expired_tasks(max_age_days)
        return list(self._plans.values())

