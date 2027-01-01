"""
Seyal AI Planning — Goal Decomposition & Task Planner.

Decomposes high-level user requests into sequenced, dependency-aware PlanStep items,
assesses action risks, generates verification checkpoints, and detects missing information.
"""

from __future__ import annotations

import json
import re
from typing import Any

from seyal_ai.llm.providers.base import LLMMessage, ModelTier
from seyal_ai.llm.router import ModelRouter
from seyal_ai.planning.types import (
    Plan,
    PlanStep,
    RiskLevel,
    TaskGoal,
)
from seyal_ai.utils.logging import get_logger

log = get_logger("planning.planner")

# High-risk action keywords requiring explicit confirmation
_RISKY_PATTERNS = [
    (
        re.compile(
            r"\b(?:delete|remove|erase|wipe|drop)\b|\bformat\s+(?:disk|drive|partition|[a-z]:)",
            re.IGNORECASE,
        ),
        RiskLevel.HIGH,
        "delete or erase data",
    ),
    (re.compile(r"\b(?:overwrite|replace\s+all)\b", re.IGNORECASE), RiskLevel.MEDIUM, "overwrite existing files"),
    (re.compile(r"\b(?:reboot|shutdown|restart|kill\s+process)\b", re.IGNORECASE), RiskLevel.HIGH, "perform system state alteration"),
    (re.compile(r"\b(?:send\s+password|share\s+token|export\s+credentials)\b", re.IGNORECASE), RiskLevel.CRITICAL, "export or transmit sensitive credentials"),
]


class TaskPlanner:
    """
    Analyzes complex user goals and compiles executable step-by-step plans.
    """

    def __init__(self, router: ModelRouter | None = None) -> None:
        self._router = router

    async def create_plan(
        self, goal: str | TaskGoal, context: dict[str, Any] | None = None
    ) -> Plan:
        """
        Create a detailed execution plan for a goal.
        """
        task_goal = goal if isinstance(goal, TaskGoal) else TaskGoal(description=goal, context=context or {})
        plan = Plan(goal=task_goal)

        # Production local-ONNX-first path (0.9ms, zero cloud call even when online)
        if self._router is None or isinstance(self._router, ModelRouter):
            local_steps = self._try_decompose_with_local_onnx(task_goal, min_conf=0.80)
            if local_steps:
                plan.steps = local_steps
                self._post_process_plan(plan)
                return plan

        # Attempt LLM-assisted decomposition if a model is available
        if self._router and self._router.has_providers:
            try:
                llm_plan = await self._decompose_with_llm(task_goal)
                if llm_plan and len(llm_plan) > 0:
                    plan.steps = llm_plan
                    self._post_process_plan(plan)
                    return plan
            except Exception as e:
                log.warning("LLM planning fallback to heuristic decomposition: %s", e)

        # Fallback to deterministic heuristic / local ONNX decomposition
        plan.steps = self._decompose_heuristically(task_goal)
        self._post_process_plan(plan)
        return plan

    def _post_process_plan(self, plan: Plan) -> None:
        """
        Assign order indices, preserve explicit parallel DAG dependencies (falling back
        to sequential only when no DAG metadata is present), evaluate risk levels,
        and ensure verification checkpoints depend on all terminal leaf steps.
        """
        has_explicit_dag = any(
            bool(s.dependencies) or s.parameters.get("_parallel_wave") is not None
            for s in plan.steps
        )
        for i, step in enumerate(plan.steps, start=1):
            step.order = i
            if not has_explicit_dag and i > 1 and not step.dependencies:
                step.dependencies = [plan.steps[i - 2].step_id]
            # Check for risk
            risk, prompt = self.assess_step_risk(step.description)
            if risk in (RiskLevel.HIGH, RiskLevel.CRITICAL):
                step.risk_level = risk
                step.requires_confirmation = True
                step.confirmation_prompt = prompt or f"Confirm action: {step.description}?"

        # Ensure final verification step exists and waits for ALL terminal leaf steps
        if plan.steps and not plan.steps[-1].is_verification:
            referenced: set[str] = set()
            id_lookup: dict[str, str] = {}
            for s in plan.steps:
                id_lookup[s.step_id] = s.step_id
                id_lookup[f"step_{s.order}"] = s.step_id
            for s in plan.steps:
                for dep in s.dependencies:
                    if dep in id_lookup:
                        referenced.add(id_lookup[dep])
            leaf_deps = [s.step_id for s in plan.steps if s.step_id not in referenced]
            if not leaf_deps:
                leaf_deps = [plan.steps[-1].step_id]
            verif_step = PlanStep(
                order=len(plan.steps) + 1,
                description=f"Verify completion of goal: {plan.goal.description}",
                is_verification=True,
                dependencies=leaf_deps,
            )
            plan.steps.append(verif_step)

    def assess_step_risk(self, description: str) -> tuple[RiskLevel, str | None]:
        """
        Evaluate description for risky or destructive actions.
        """
        for pattern, level, reason in _RISKY_PATTERNS:
            if pattern.search(description):
                return level, f"This step will {reason}. Are you sure you want to proceed?"
        return RiskLevel.LOW, None

    def check_missing_clarifications(self, goal_text: str) -> tuple[bool, str | None]:
        """
        Detect if a user goal lacks critical parameters that require asking the user before execution.
        """
        text = goal_text.lower()

        if "send to phone" in text and "which phone" in text:
            return True, "Which phone would you like to send this to?"
        if "convert it" in text and not any(ext in text for ext in ["pdf", "word", "image", "png", "text", "html"]):
            return True, "What format would you like to convert it to (e.g., PDF)?"

        return False, None

    async def _decompose_with_llm(self, goal: TaskGoal) -> list[PlanStep]:
        """
        Use an LLM to generate structured sequential steps.
        """
        assert self._router is not None

        prompt = f"""You are the Seyal AI Agent Planner. Break down the user's goal into discrete dependency-aware steps so independent tasks run in parallel.
Goal: "{goal.description}"

Respond ONLY with a JSON array of step objects:
[
  {{
    "description": "Step description",
    "tool_name": "tool_name_or_null",
    "parameters": {{}},
    "dependencies": [],
    "requires_confirmation": false,
    "is_verification": false
  }}
]
Use "dependencies": [] for independent steps that can run concurrently, or ["step_1", ...] for steps that depend on earlier steps (1-indexed).
"""
        messages = [
            LLMMessage(role="system", content="You are a planning engine that returns JSON."),
            LLMMessage(role="user", content=prompt),
        ]

        response = await self._router.generate(messages=messages, tier=ModelTier.FAST)
        content = response.content or "[]"

        # Clean markdown wrappers if present
        if "```json" in content:
            content = content.split("```json")[1].split("```")[0].strip()
        elif "```" in content:
            content = content.split("```")[1].split("```")[0].strip()

        data = json.loads(content)
        steps: list[PlanStep] = []
        for i, item in enumerate(data, start=1):
            raw_deps = item.get("dependencies") or []
            deps = [str(d) for d in raw_deps if d] if isinstance(raw_deps, list) else []
            step = PlanStep(
                order=i,
                description=item.get("description", f"Step {i}"),
                tool_name=item.get("tool_name"),
                parameters=item.get("parameters", {}),
                dependencies=deps,
                requires_confirmation=item.get("requires_confirmation", False),
                is_verification=item.get("is_verification", False),
            )
            steps.append(step)
        return steps

    def _try_decompose_with_local_onnx(
        self,
        goal: TaskGoal,
        min_conf: float = 0.0,
    ) -> list[PlanStep] | None:
        """Run local ONNX Task Splitter & Shortcut Engine; return steps if confidence >= min_conf."""
        text = goal.description.strip()
        cleaned_goal = re.sub(
            r"^(?:(?:hey|ok|okay|hi|hello)\s+)?(?:seyal(?:\s+ai)?)[,\s:!-]+",
            "",
            text,
            flags=re.IGNORECASE,
        ).strip() or text

        try:
            from seyal_ai.models import get_task_splitter

            splitter = get_task_splitter()
            if splitter is None:
                return None
            analysis = splitter.analyze(cleaned_goal)
            sub_tasks = analysis.get("sub_tasks") or []
            waves = analysis.get("execution_plan_waves") or []
            if not sub_tasks:
                return None
            if min_conf > 0.0:
                confs = [float(t.get("boundary_confidence", 0.0)) for t in sub_tasks]
                if min(confs) < min_conf:
                    return None

            steps_by_idx: dict[int, PlanStep] = {}
            for t in sub_tasks:
                idx = int(t["index"])
                params: dict[str, Any] = {}
                shortcut_key = t.get("shortcut_key")
                if shortcut_key and shortcut_key != "NONE":
                    params["shortcut_key"] = shortcut_key
                if t.get("execution_mode"):
                    params["execution_mode"] = t["execution_mode"]
                desc = str(t["text"]).strip()
                steps_by_idx[idx] = PlanStep(
                    order=idx + 1,
                    description=desc[0].upper() + desc[1:] if desc else f"Step {idx + 1}",
                    parameters=params,
                )

            ordered_steps: list[PlanStep] = []
            prev_wave_ids: list[str] = []
            if waves:
                for wave_num, wave in enumerate(waves):
                    cur_ids: list[str] = []
                    for task_idx in wave.get("task_indices", []):
                        st = steps_by_idx.get(int(task_idx))
                        if st is None:
                            continue
                        st.parameters["_parallel_wave"] = wave_num
                        st.dependencies = list(prev_wave_ids)
                        ordered_steps.append(st)
                        cur_ids.append(st.step_id)
                    if cur_ids:
                        prev_wave_ids = cur_ids
            else:
                ordered_steps = [steps_by_idx[k] for k in sorted(steps_by_idx)]

            return ordered_steps or None
        except Exception as err:
            log.debug("Local ONNX task splitter fallback to clause regex: %s", err)
            return None

    def _decompose_heuristically(self, goal: TaskGoal) -> list[PlanStep]:
        """
        Offline neural + fallback multi-task DAG planner (zero hardcoded user demos).
        """
        local_steps = self._try_decompose_with_local_onnx(goal, min_conf=0.0)
        if local_steps:
            return local_steps

        text = goal.description.strip()
        cleaned_goal = re.sub(
            r"^(?:(?:hey|ok|okay|hi|hello)\s+)?(?:seyal(?:\s+ai)?)[,\s:!-]+",
            "",
            text,
            flags=re.IGNORECASE,
        ).strip() or text

        # Secondary offline fallback: generic clause splitting
        clauses = re.split(r",\s*(?:and\s+)?|\s+and\s+|\s+then\s+", cleaned_goal)
        cleaned_clauses = [c.strip() for c in clauses if len(c.strip()) > 3]
        if not cleaned_clauses:
            cleaned_clauses = [cleaned_goal]

        return [
            PlanStep(order=i, description=clause[0].upper() + clause[1:])
            for i, clause in enumerate(cleaned_clauses, start=1)
        ]
