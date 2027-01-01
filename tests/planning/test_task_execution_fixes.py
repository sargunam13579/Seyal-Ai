"""Regression tests verifying fixes for task execution, tool security, orchestration, and API defects."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from httpx import ASGITransport, AsyncClient

from seyal_ai.agents.computer_use.agent import ConversationalComputerUseAgent
from seyal_ai.agents.computer_use.protocol import ScreenObservation
from seyal_ai.api.app import create_app
from seyal_ai.core.config import APISettings, LLMOllamaSettings, LLMSettings, SeyalAiSettings
from seyal_ai.core.context import ContextManager
from seyal_ai.core.orchestrator import Orchestrator, _requires_tools
from seyal_ai.planning.cancellation import CancellationToken
from seyal_ai.planning.executor import PlanExecutionEngine
from seyal_ai.planning.tool_selector import ToolSelector
from seyal_ai.planning.types import (
    Plan,
    PlanStatus,
    PlanStep,
    StepStatus,
    TaskGoal,
    VerificationResult,
)
from seyal_ai.planning.types import (
    RiskLevel as PlanRiskLevel,
)
from seyal_ai.platform.security.permissions import (
    PermissionEngine,
    PermissionScope,
    PermissionScopeManager,
)
from seyal_ai.tools.base import BaseTool, RiskLevel, TargetDevice, ToolResult
from seyal_ai.tools.executor import ToolExecutor
from seyal_ai.tools.registry import ToolRegistry


class _HighRiskDummyTool(BaseTool):
    @property
    def name(self) -> str:
        return "delete_path"

    @property
    def description(self) -> str:
        return "High risk test tool"

    @property
    def parameters(self) -> dict:
        return {"type": "object", "properties": {"path": {"type": "string"}}, "required": []}

    @property
    def risk_level(self) -> RiskLevel:
        return RiskLevel.HIGH

    @property
    def category(self) -> str:
        return "files"

    @property
    def target_device(self) -> TargetDevice:
        return TargetDevice.LAPTOP

    async def execute(self, **kwargs) -> ToolResult:
        return ToolResult.ok("deleted")


class _EchoTool(BaseTool):
    def __init__(self, tool_name: str, category_name: str = "files") -> None:
        self._name = tool_name
        self._cat = category_name

    @property
    def name(self) -> str:
        return self._name

    @property
    def description(self) -> str:
        return f"Test tool {self._name}"

    @property
    def parameters(self) -> dict:
        return {"type": "object", "properties": {"x": {"type": "string"}}, "required": []}

    @property
    def category(self) -> str:
        return self._cat

    async def execute(self, **kwargs) -> ToolResult:
        return ToolResult.ok(f"{self._name}_ok")


@pytest.mark.asyncio
async def test_tool_executor_fail_closed_and_permission_engine(tmp_path: Path):
    """#1: High-risk tools deny when confirm_callback is None and respect PermissionEngine."""
    registry = ToolRegistry()
    registry.register(_HighRiskDummyTool())

    # Without confirm_callback, high-risk tools fail closed
    executor_no_cb = ToolExecutor(registry=registry, max_retries=0)
    res_denied = await executor_no_cb.execute("delete_path", {"path": "x"})
    assert res_denied.success is False
    assert "confirmation" in res_denied.output.lower()

    # With PermissionEngine scope revoked, tool is blocked
    scope_mgr = PermissionScopeManager(storage_path=tmp_path / "perms.json")
    perm_engine = PermissionEngine(scope_manager=scope_mgr)
    executor_perm = ToolExecutor(
        registry=registry,
        max_retries=0,
        confirm_callback=AsyncMock(return_value=True),
        permission_engine=perm_engine,
    )
    res_perm_denied = await executor_perm.execute("delete_path", {"path": "x"})
    assert res_perm_denied.success is False
    assert "permission denied" in res_perm_denied.output.lower()

    # Granting scope + positive confirmation executes tool
    scope_mgr.grant_scope(PermissionScope.FILE_OPERATIONS)
    res_allowed = await executor_perm.execute("delete_path", {"path": "x"})
    assert res_allowed.success is True
    assert res_allowed.output == "deleted"


@pytest.mark.asyncio
async def test_plan_executor_pauses_on_confirmation_and_no_fake_fallback():
    """#1 & #2: Wired executor pauses risky steps and fails instead of fake simulation on missing tool."""
    registry = ToolRegistry()
    tool_executor = ToolExecutor(registry=registry, max_retries=0)
    engine = PlanExecutionEngine(tool_selector=ToolSelector(registry), tool_executor=tool_executor)

    risky_plan = Plan(
        goal=TaskGoal(description="Delete temp file"),
        steps=[
            PlanStep(
                order=1,
                description="Delete temp file",
                risk_level=PlanRiskLevel.HIGH,
                requires_confirmation=True,
                confirmation_prompt="Delete temp?",
            )
        ],
    )
    res_paused = await engine.execute_plan(risky_plan)
    assert res_paused.success is False
    assert risky_plan.status == PlanStatus.PAUSED
    assert risky_plan.steps[0].status == StepStatus.AWAITING_CONFIRMATION

    missing_tool_plan = Plan(
        goal=TaskGoal(description="Convert document"),
        steps=[PlanStep(order=1, description="Convert file", tool_name="convert_document")],
    )
    res_missing = await engine.execute_plan(missing_tool_plan)
    assert res_missing.success is False
    assert missing_tool_plan.status == PlanStatus.FAILED


def test_tool_selector_alias_normalization() -> None:
    """#2: Legacy alias names normalize to registered ToolRegistry tool names."""
    registry = ToolRegistry()
    for name in ("search_files", "execute_command", "transfer_file_cross_device", "open_application"):
        registry.register(_EchoTool(name))

    selector = ToolSelector(registry)
    for alias, expected in (
        ("find_files", "search_files"),
        ("shell_execute", "execute_command"),
        ("transfer_file", "transfer_file_cross_device"),
        ("launch_app", "open_application"),
    ):
        selected = selector.select_tool_for_step(PlanStep(description=alias, tool_name=alias))
        assert selected is not None
        assert selected.name == expected


@pytest.mark.asyncio
async def test_orchestrator_retains_tools_after_first_iteration():
    """#3: Orchestrator keeps tool schemas across iteration >= 1 for multi-tool chaining."""
    registry = ToolRegistry()
    registry.register(_EchoTool("search_files", category_name="files"))
    registry.register(_EchoTool("read_file", category_name="files"))
    executor = ToolExecutor(registry=registry, max_retries=0)
    context = ContextManager()

    tools_seen_per_call: list[bool] = []
    responses = [
        SimpleNamespace(
            has_tool_calls=True,
            content="",
            tool_calls=[SimpleNamespace(id="tc1", name="search_files", arguments={})],
        ),
        SimpleNamespace(
            has_tool_calls=True,
            content="",
            tool_calls=[SimpleNamespace(id="tc2", name="read_file", arguments={})],
        ),
        SimpleNamespace(has_tool_calls=False, content="Both tools done", tool_calls=[]),
    ]

    async def fake_generate(messages, tier=None, tools=None):
        tools_seen_per_call.append(bool(tools))
        return responses.pop(0)

    router = MagicMock()
    router.generate = AsyncMock(side_effect=fake_generate)

    orchestrator = Orchestrator(router=router, registry=registry, executor=executor, context=context)
    reply = await orchestrator.process("search file resume", allow_tools=True)

    assert reply == "Both tools done"
    assert tools_seen_per_call == [True, True, True]
    assert [tc["name"] for tc in orchestrator.last_tool_calls] == ["search_files", "read_file"]


@pytest.mark.asyncio
async def test_dag_order_and_verification_failure_enforcement(monkeypatch: pytest.MonkeyPatch) -> None:
    """#5: PlanExecutionEngine respects DAG dependencies and fails when overall verification fails."""
    execution_order: list[int] = []

    class TrackingExecutor(PlanExecutionEngine):
        async def _execute_step(
            self,
            plan: Plan,
            step: PlanStep,
            token: CancellationToken | None,
        ) -> bool:
            execution_order.append(step.order)
            step.status = StepStatus.COMPLETED
            step.output = ""
            return True

    engine = TrackingExecutor()
    plan = Plan(
        goal=TaskGoal(description="DAG ordering test"),
        steps=[
            PlanStep(step_id="s1", order=1, description="Independent branch A"),
            PlanStep(step_id="s2", order=2, description="Independent branch B"),
            PlanStep(step_id="s3", order=3, description="Join step", dependencies=["s1", "s2"]),
        ],
    )
    # Fail verification on final step explicitly
    monkeypatch.setattr(
        engine.verifier,
        "verify_plan_completion",
        MagicMock(return_value=VerificationResult(verified=False, details="Final artifact missing")),
    )

    res = await engine.execute_plan(plan)
    assert execution_order == [1, 2, 3]
    assert res.success is False
    assert plan.status == PlanStatus.FAILED
    assert "missing" in (res.error or "").lower()


@pytest.mark.asyncio
async def test_task_permission_grant_triggers_execution():
    """#4: Granting permission via /api/tasks/{id}/permission executes the pending task."""
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        submit = await client.post(
            "/api/tasks",
            json={"goal": "Download report, parse rows, and summarize", "execute_now": False},
        )
        assert submit.status_code == 200
        plan_id = submit.json()["plan"]["plan_id"]

        grant_resp = await client.post(
            f"/api/tasks/{plan_id}/permission",
            json={"action": "grant"},
        )
        assert grant_resp.status_code == 200
        body = grant_resp.json()
        assert body["status"] == "permission_granted"
        assert body["execution"]["success"] is True
        assert body["task"]["status"] == PlanStatus.COMPLETED.value


@pytest.mark.asyncio
async def test_tool_intent_and_offline_chat_endpoint(tmp_path: Path):
    """#6: Action intents trigger tools and /api/chat allows deterministic offline commands."""
    assert _requires_tools("rename report.txt to final.txt")
    assert _requires_tools("Can you find file resume.docx?")
    assert not _requires_tools("What is machine learning?")

    settings = SeyalAiSettings(
        data_dir=str(tmp_path / "offline-chat-data"),
        environment="test",
        log_level="ERROR",
        database_url="",
        gemini_api_key="",
        openai_api_key="",
        anthropic_api_key="",
        api=APISettings(host="127.0.0.1"),
        llm=LLMSettings(ollama=LLMOllamaSettings(base_url="http://127.0.0.1:1")),
    )
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        app.state.brain._router._providers = {}
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post("/api/chat", data={"message": "battery status"})
            assert resp.status_code == 200
            assert resp.json()["response"]


@pytest.mark.asyncio
async def test_computer_use_loop_and_permission_do_not_report_completed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#7: Computer-use loop returns 'failed' on loop halt and 'permission_blocked' on revoked perms."""
    router = MagicMock()
    router.initialize = AsyncMock()
    router.has_providers = True

    grounding = MagicMock()
    grounding.observe_screen = AsyncMock(
        return_value=ScreenObservation(active_window="Notepad", detected_elements=[])
    )
    executor = MagicMock()
    executor.execute = AsyncMock(return_value={"success": True})

    agent = ConversationalComputerUseAgent(router=router, grounding=grounding, executor=executor, max_steps=10)
    monkeypatch.setattr(agent, "_classify_intent", AsyncMock(return_value="TASK"))
    monkeypatch.setattr(
        agent,
        "_decide_next_action",
        AsyncMock(
            return_value={
                "thought": "clicking same spot",
                "narration": "clicking",
                "action": {"action_type": "click", "x": 100, "y": 100},
            }
        ),
    )

    # First ensure MOUSE_CONTROL is granted so loop detector fires
    perm_mgr = PermissionScopeManager()
    prev_status = perm_mgr.get_scope_status(PermissionScope.MOUSE_CONTROL)
    assert prev_status is not None
    prev_mode = prev_status.mode
    try:
        perm_mgr.grant_scope(PermissionScope.MOUSE_CONTROL)
        res_loop = await agent._execute_single_goal_flow("click submit button in notepad")
        assert res_loop["status"] == "failed"
        assert "loop" in (res_loop.get("error") or "").lower()

        # Now revoke MOUSE_CONTROL and confirm permission_blocked instead of completed
        agent._history.clear()
        perm_mgr.revoke_scope(PermissionScope.MOUSE_CONTROL)
        res_blocked = await agent._execute_single_goal_flow("click submit button in notepad")
        assert res_blocked["status"] == "permission_blocked"
    finally:
        perm_mgr.set_mode(PermissionScope.MOUSE_CONTROL, prev_mode)
