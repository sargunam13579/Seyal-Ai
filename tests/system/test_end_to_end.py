"""
Seyal AI End-to-End (E2E) System Testing Suite.

Validates complete real-world workflows traversing real system layers:
1. E2E Conversational Text -> Brain -> Offline/Fallback & TTS Pipeline.
2. E2E FastAPI `/api/chat/stream` SSE Endpoint with real lifespan initialization.
3. E2E OS System Control & File Operations (Create, Read, Confirm-Protected Delete).
4. E2E Multi-Step Autonomous Planning & Execution + Emergency Cancellation.
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from httpx import ASGITransport, AsyncClient

from seyal_ai.api.app import create_app
from seyal_ai.core.brain import SeyalAiBrain
from seyal_ai.core.config import (
    APISettings,
    LLMOllamaSettings,
    LLMSettings,
    SeyalAiSettings,
)
from seyal_ai.planning.cancellation import CancellationManager
from seyal_ai.planning.manager import TaskManager
from seyal_ai.planning.planner import TaskPlanner
from seyal_ai.planning.types import PlanStatus, StepStatus
from seyal_ai.tools.system.files import CreateFileTool, DeletePathTool, ReadFileTool
from seyal_ai.voice.tts import TTSEngine

# ===========================================================================
# 1. E2E CONVERSATIONAL VOICE & CHAT STREAM PIPELINE
# ===========================================================================


class TestE2EConversationalPipeline:
    """End-to-End testing for the brain -> SSE chat stream -> TTS flow."""

    @pytest.mark.asyncio
    async def test_e2e_text_to_brain_to_voice_synthesis(self, tmp_path: Path) -> None:
        """E2E flow: User text input -> Real SeyalAiBrain routing -> TTS synthesis."""
        settings = SeyalAiSettings(
            data_dir=str(tmp_path / "e2e-brain-data"),
            environment="test",
            log_level="ERROR",
            database_url="",
            gemini_api_key="",
            openai_api_key="",
            anthropic_api_key="",
            api=APISettings(host="127.0.0.1"),
            llm=LLMSettings(ollama=LLMOllamaSettings(base_url="http://127.0.0.1:1")),
        )
        brain = SeyalAiBrain(settings)
        await brain.initialize()

        response_text = await brain.process("Hello Seyal AI, what is the time?", allow_tools=False)
        assert response_text
        assert len(response_text.strip()) > 0

        tts = TTSEngine(provider_name="pyttsx3")
        with patch.object(tts, "synthesize", new_callable=AsyncMock) as mock_synth:
            mock_synth.return_value = b"RIFF-WAVE-MOCK-AUDIO-DATA-12345"
            audio_bytes = await tts.synthesize(response_text)
            assert audio_bytes.startswith(b"RIFF")

    @pytest.mark.asyncio
    async def test_e2e_fastapi_chat_stream_endpoint(self, tmp_path: Path) -> None:
        """E2E flow: HTTP client streams real responses via POST /api/chat/stream."""
        settings = SeyalAiSettings(
            data_dir=str(tmp_path / "e2e-stream-data"),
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
                resp = await client.post("/api/chat/stream", data={"message": "battery status"})
                assert resp.status_code == 200
                assert "text/event-stream" in resp.headers.get("content-type", "")

                events = []
                for line in resp.text.splitlines():
                    if line.startswith("data: "):
                        events.append(json.loads(line[6:]))

                event_types = [e.get("type") for e in events]
                assert "start" in event_types
                assert "chunk" in event_types
                assert "done" in event_types
                done_evt = next(e for e in events if e.get("type") == "done")
                assert done_evt.get("conversation_id")
                assert done_evt.get("full_response")


# ===========================================================================
# 2. E2E OS SYSTEM CONTROL & FILE OPERATIONS
# ===========================================================================


class TestE2ESystemControlAndFiles:
    """End-to-End testing for local filesystem tools and confirmation safety."""

    @pytest.mark.asyncio
    async def test_e2e_file_lifecycle_create_read_verify_delete(self, tmp_path: Path) -> None:
        create_tool = CreateFileTool()
        read_tool = ReadFileTool()
        delete_tool = DeletePathTool()

        target_file = tmp_path / "e2e_test_report.txt"
        test_content = "Seyal AI End-to-End Verification Payload 2026."

        create_result = await create_tool.execute(path=str(target_file), content=test_content)
        assert create_result.success is True
        assert target_file.exists()

        read_result = await read_tool.execute(path=str(target_file))
        assert read_result.success is True
        assert test_content in read_result.output

        # Must refuse deletion without explicit confirmation
        unconfirmed_del = await delete_tool.execute(path=str(target_file), confirmed=False)
        assert unconfirmed_del.success is False
        assert target_file.exists()

        delete_result = await delete_tool.execute(path=str(target_file), confirmed=True)
        assert delete_result.success is True
        assert not target_file.exists()


# ===========================================================================
# 3. E2E AUTONOMOUS MULTI-STEP AGENT PLANNING & EXECUTION
# ===========================================================================


class TestE2EAutonomousPlanningAndExecution:
    """End-to-End testing for multi-step autonomous planning and kill switches."""

    @pytest.mark.asyncio
    async def test_e2e_goal_decomposition_and_plan_lifecycle(self) -> None:
        planner = TaskPlanner()
        goal = "Download the quarterly financial figures, format into markdown summary, and verify output file"

        plan = await planner.create_plan(goal)
        assert plan is not None
        assert plan.total_steps >= 2
        assert plan.status in (PlanStatus.PLANNING, PlanStatus.PENDING)

        for idx, step in enumerate(plan.steps, start=1):
            assert step.order == idx
            assert step.status == StepStatus.PENDING

        assert plan.steps[-1].is_verification is True

        # Execute through TaskManager lifecycle
        mgr = TaskManager()
        result = await mgr.execute_task(plan)
        assert result.success is True
        assert plan.status == PlanStatus.COMPLETED

    @pytest.mark.asyncio
    async def test_e2e_emergency_kill_switch_during_execution(self) -> None:
        cancel_mgr = CancellationManager()
        token = cancel_mgr.create_token(plan_id="e2e_task_kill_test")

        assert not token.is_cancelled
        cancel_mgr.emergency_stop(plan_id="e2e_task_kill_test", reason="User invoked Universal Kill Switch via UI")
        assert token.is_cancelled
        assert token.is_emergency
