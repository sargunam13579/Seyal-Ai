"""
Integration tests for the 4-Phase Autonomous Worker Brain Upgrade:
- Phase 1: Unified Autonomous Voice Brain (voice -> Orchestrator -> tools without GUI clicking)
- Phase 2: True Parallel Multi-Task Worker Queue (concurrent workers finishing faster than sum)
- Phase 3: Proactive Worker Daemon (due reminder firing, auto-clear, low battery cooldown, REST routes)
- Phase 4: Personal Memory & Rules Integration (time parsing, persona prompt snippet, voice tools)
"""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient

from seyal_ai.agents.computer_use.agent import ConversationalComputerUseAgent
from seyal_ai.core.config import SeyalAiSettings
from seyal_ai.core.context import ContextManager
from seyal_ai.core.orchestrator import Orchestrator, is_autonomous_tool_goal
from seyal_ai.llm.providers.base import LLMResponse, ToolCallRequest
from seyal_ai.services.proactive_daemon import ProactiveWorkerDaemon
from seyal_ai.services.user_knowledge_service import (
    UserKnowledgeService,
    parse_reminder_due_ts,
)
from seyal_ai.tools.base import BaseTool, ToolResult
from seyal_ai.tools.executor import ToolExecutor
from seyal_ai.tools.personal import get_personal_hub_tools
from seyal_ai.tools.registry import ToolRegistry
from seyal_ai.tools.system import get_laptop_tools


class _DummyEchoTool(BaseTool):
    @property
    def name(self) -> str:
        return "inspect_camera"

    @property
    def description(self) -> str:
        return "Dummy camera tool for testing."

    @property
    def parameters(self) -> dict:
        return {"type": "object", "properties": {}, "required": []}

    @property
    def category(self) -> str:
        return "vision"

    async def execute(self, **kwargs) -> ToolResult:
        return ToolResult.ok("Detected 1 laptop and 1 coffee mug.")


def test_phase4_reminder_time_parsing_and_persona_snippet(tmp_path: Path) -> None:
    base_ts = 1_800_000_000.0
    assert abs((parse_reminder_due_ts("in 2 minutes", now_ts=base_ts) or 0) - (base_ts + 120)) < 0.01
    assert abs((parse_reminder_due_ts("5 minutes la", now_ts=base_ts) or 0) - (base_ts + 300)) < 0.01
    assert abs((parse_reminder_due_ts("in 30 seconds", now_ts=base_ts) or 0) - (base_ts + 30)) < 0.01
    assert abs((parse_reminder_due_ts("in 2 hours", now_ts=base_ts) or 0) - (base_ts + 7200)) < 0.01
    assert parse_reminder_due_ts("7:30 PM", now_ts=base_ts) is not None
    assert parse_reminder_due_ts("19:30", now_ts=base_ts) is not None
    assert parse_reminder_due_ts("2027-01-02T09:00:00", now_ts=base_ts) is not None

    svc = UserKnowledgeService(file_path=tmp_path / "hub.json")
    svc.set_user_knowledge_item("name", "Sago")
    svc.set_user_knowledge_item("goal", "Build Seyal AI")
    svc.add_or_update_standing_rule("call_sago", "Call user sago", "Always greet user as sago")
    rem = svc.add_reminder("Drink water", target_time="in 5 minutes", now_ts=base_ts)
    assert rem["due_ts"] == pytest.approx(base_ts + 300, abs=0.01)

    snippet = svc.build_persona_prompt_snippet(max_chars=700)
    assert "Sago" in snippet
    assert "Call user sago" in snippet
    assert "Drink water" in snippet
    assert len(snippet) <= 700


@pytest.mark.asyncio
async def test_phase4_personal_hub_tools_registered_and_work(tmp_path: Path) -> None:
    all_tool_names = {t.name for t in get_laptop_tools()}
    assert {
        "set_reminder",
        "remember_user_fact",
        "add_standing_rule",
        "list_reminders_and_profile",
    }.issubset(all_tool_names)

    svc = UserKnowledgeService(file_path=tmp_path / "hub.json")
    tools = {t.name: t for t in get_personal_hub_tools(service=svc)}

    r1 = await tools["remember_user_fact"].execute(key="college", value="Anna University")
    assert r1.success
    r2 = await tools["add_standing_rule"].execute(title="Short replies", description="Keep voice replies crisp")
    assert r2.success
    r3 = await tools["set_reminder"].execute(title="Submit lab report", target_time="in 10 minutes")
    assert r3.success
    r4 = await tools["list_reminders_and_profile"].execute()
    assert r4.success
    assert "Anna University" in r4.output
    assert "Short replies" in r4.output
    assert "Submit lab report" in r4.output


@pytest.mark.asyncio
async def test_phase1_autonomous_voice_goal_routes_to_tools_without_gui_loop(tmp_path: Path) -> None:
    assert is_autonomous_tool_goal("Camera-la enna irukku?")
    assert is_autonomous_tool_goal("Enna reminders irukku?")
    assert is_autonomous_tool_goal("AI roadmap pathi PDF create pannu")
    assert is_autonomous_tool_goal("phone-la YouTube open pannu")
    assert is_autonomous_tool_goal("3D arc reactor generate pannu")
    assert not is_autonomous_tool_goal("inniki romba bore adikuthu")

    registry = ToolRegistry()
    registry.register(_DummyEchoTool())
    executor = ToolExecutor(registry=registry)

    fake_router = MagicMock()
    fake_router.generate = AsyncMock(
        side_effect=[
            LLMResponse(
                content=None,
                tool_calls=[ToolCallRequest(id="tc_1", name="inspect_camera", arguments={})],
            ),
            LLMResponse(content="Sago, camera-la oru laptop-um coffee mug-um theriyuthu."),
        ]
    )

    orchestrator = Orchestrator(
        router=fake_router,
        registry=registry,
        executor=executor,
        context=ContextManager(),
    )

    settings = SeyalAiSettings()
    settings.data_dir = str(tmp_path)
    agent = ConversationalComputerUseAgent(
        router=fake_router,
        settings=settings,
        orchestrator=orchestrator,
    )
    # Guarantee GUI grounding is never touched
    agent._grounding.observe_screen = AsyncMock(side_effect=AssertionError("GUI loop must not run!"))

    res = await agent._execute_single_goal_flow("Camera-la enna irukku?")
    assert res["status"] == "completed"
    assert res["is_task"] is True
    assert "laptop" in res["narration"].lower()
    assert len(res["tools_used"]) == 1
    assert res["tools_used"][0]["name"] == "inspect_camera"
    agent._grounding.observe_screen.assert_not_awaited()


@pytest.mark.asyncio
async def test_phase2_parallel_compound_workers_run_concurrently(tmp_path: Path) -> None:
    settings = SeyalAiSettings()
    settings.data_dir = str(tmp_path)
    agent = ConversationalComputerUseAgent(settings=settings)

    async def _slow_worker(sg: str) -> dict:
        await asyncio.sleep(0.25)
        return {
            "status": "completed",
            "intent": "TASK",
            "is_task": True,
            "goal": sg,
            "narration": f"Finished: {sg}",
            "steps_executed": 1,
            "tools_used": [{"name": "mock_tool", "success": True}],
        }

    agent._execute_single_goal_flow = _slow_worker  # type: ignore[method-assign]

    sub_goals = [
        "AI roadmap pathi PDF create pannu",
        "phone-la YouTube open pannu",
        "2 minutes-la water kudi nu remind pannu",
    ]
    start = time.perf_counter()
    res = await agent._run_compound_goals(sub_goals, original_instruction=" | ".join(sub_goals))
    elapsed = time.perf_counter() - start

    assert res["status"] == "completed"
    assert res["parallel_workers_used"] == 3
    assert res["sub_goals_executed"] == 3
    assert elapsed < 0.60, f"Expected parallel completion < 0.60s, got {elapsed:.3f}s"
    # Preserves original instruction order in merged narration
    assert res["narration"].index("PDF") < res["narration"].index("YouTube") < res["narration"].index("remind")


@pytest.mark.asyncio
async def test_phase3_proactive_daemon_reminder_fire_and_auto_clear(tmp_path: Path) -> None:
    hub = UserKnowledgeService(file_path=tmp_path / "hub.json")
    now = 1_800_000_000.0
    hub.add_reminder("Drink water", target_time="in 10 seconds", now_ts=now)
    assert len(hub.get_reminders()) == 1

    scheduler = MagicMock()
    scheduler.start = AsyncMock()
    scheduler.stop = AsyncMock()

    daemon = ProactiveWorkerDaemon(hub_service=hub, scheduler=scheduler, data_dir=tmp_path)
    # Not due yet
    early = await daemon.check_now(now_ts=now + 5)
    assert early["new_alerts_count"] == 0
    assert len(hub.get_reminders()) == 1

    # Due now -> fires alert & auto-removes reminder
    fired = await daemon.check_now(now_ts=now + 15)
    assert fired["new_alerts_count"] == 1
    assert "Drink water" in fired["new_alerts"][0]["message"]
    assert len(hub.get_reminders()) == 0
    assert daemon.get_status()["unread_alerts_count"] == 1

    # Ack clears unread count
    assert daemon.ack_alerts() == 1
    assert daemon.get_status()["unread_alerts_count"] == 0


def test_phase3_proactive_api_routes(tmp_path: Path) -> None:
    from fastapi import FastAPI

    from seyal_ai.api.routes import proactive

    app = FastAPI()
    app.include_router(proactive.router, prefix="/api")
    client = TestClient(app)

    st = client.get("/api/proactive/status")
    assert st.status_code == 200
    assert "daemon_running" in st.json()

    al = client.get("/api/proactive/alerts")
    assert al.status_code == 200
    assert "alerts" in al.json()

    chk = client.post("/api/proactive/check-now")
    assert chk.status_code == 200
    assert "new_alerts_count" in chk.json()

    ack = client.post("/api/proactive/alerts/ack", json={"alert_ids": None})
    assert ack.status_code == 200
    assert "acked_count" in ack.json()
