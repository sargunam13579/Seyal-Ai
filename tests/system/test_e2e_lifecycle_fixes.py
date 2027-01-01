"""Regression tests verifying Start-to-End lifecycle fixes across API, auth, agents, and voice."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import jwt
import pytest
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient

from seyal_ai.agents.computer_use.agent import ConversationalComputerUseAgent
from seyal_ai.agents.computer_use.laptop.agent import LaptopAgent
from seyal_ai.agents.computer_use.protocol import (
    ActionType,
    ComputerAction,
    ScreenObservation,
    StepRecord,
)
from seyal_ai.api.app import create_app
from seyal_ai.api.routes.computer_use import _serialize_step_history
from seyal_ai.core.brain import SeyalAiBrain
from seyal_ai.core.config import (
    APISettings,
    LLMOllamaSettings,
    LLMSettings,
    SecuritySettings,
    SeyalAiSettings,
)
from seyal_ai.tools.devices.device_tools import ListDevicesTool


def test_step_record_history_serialization():
    """#1: StepRecord dataclasses convert cleanly to JSON-serializable dicts for SSE streams."""
    records = [
        StepRecord(
            step_number=1,
            observation=ScreenObservation(active_window="Notepad"),
            thought="Type greeting",
            action=ComputerAction(action_type=ActionType.TYPE_TEXT, text="hello", x=10, y=20),
            action_result={"success": True},
            success=True,
            elapsed_seconds=0.12,
        )
    ]
    serialized = _serialize_step_history(records)
    assert len(serialized) == 1
    assert serialized[0]["step"] == 1
    assert serialized[0]["thought"] == "Type greeting"
    assert serialized[0]["coordinates"] == [10, 20]


@pytest.mark.asyncio
async def test_computer_use_stream_serializes_step_records(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """#1: /api/computer-use/stream returns valid SSE JSON even when OS task returns StepRecord objects."""
    settings = SeyalAiSettings(
        data_dir=str(tmp_path / "cu-stream-data"),
        environment="test",
        log_level="ERROR",
        database_url="",
        api=APISettings(host="127.0.0.1"),
        llm=LLMSettings(ollama=LLMOllamaSettings(base_url="http://127.0.0.1:1")),
    )
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        agent = app.state.brain.computer_use_agent
        monkeypatch.setattr(agent, "_classify_intent", AsyncMock(return_value="TASK"))
        monkeypatch.setattr(
            agent,
            "run_goal",
            AsyncMock(
                return_value={
                    "status": "completed",
                    "narration": "Done clicking",
                    "history": [
                        StepRecord(
                            step_number=1,
                            observation=ScreenObservation(active_window="Calc"),
                            thought="Click button",
                            action=ComputerAction(action_type=ActionType.CLICK, x=50, y=60),
                        )
                    ],
                }
            ),
        )
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post("/api/computer-use/stream", json={"goal": "open calculator and click 1"})
            assert resp.status_code == 200
            assert '"type": "done"' in resp.text
            assert '"step": 1' in resp.text


def test_previously_unprotected_routes_require_auth_in_production():
    """#2: laptop, memory, chat, and voice routes reject unauthenticated prod requests, and /conversations is removed."""
    secret = "super-secret-prod-jwt-key-32bytes!"
    prod_settings = SeyalAiSettings(
        environment="production",
        supabase_jwt_secret=secret,
        security=SecuritySettings(allow_dev_auth_bypass=False),
    )
    app = create_app(prod_settings)
    client = TestClient(app)

    assert client.get("/api/laptop/status").status_code == 401
    assert client.get("/api/memory/").status_code == 401
    assert client.post("/api/chat", data={"message": "hi"}).status_code == 401
    assert client.get("/api/voice/config").status_code == 401
    assert client.get("/api/conversations").status_code == 404

    token = jwt.encode(
        {"sub": "user-1", "aud": "authenticated", "exp": 2524608000},
        secret,
        algorithm="HS256",
    )
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/laptop/tools", headers=headers).status_code == 200
    assert client.get("/api/memory/", headers=headers).status_code == 200


@pytest.mark.asyncio
async def test_shared_device_and_memory_managers_across_routes_and_brain(tmp_path: Path):
    """#3: /api/devices and SeyalAiBrain / device tools share the exact same UnifiedDeviceManager."""
    settings = SeyalAiSettings(
        data_dir=str(tmp_path / "shared-mgr-data"),
        environment="test",
        log_level="ERROR",
        database_url="",
        api=APISettings(host="127.0.0.1"),
        llm=LLMSettings(ollama=LLMOllamaSettings(base_url="http://127.0.0.1:1")),
    )
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            reg = await client.post(
                "/api/devices/register",
                json={
                    "device_id": "shared_pixel_9",
                    "name": "Shared Pixel 9",
                    "device_type": "phone",
                },
            )
            assert reg.status_code == 200

        brain: SeyalAiBrain = app.state.brain
        assert brain.device_manager.get_device("shared_pixel_9") is not None
        tool_res = await ListDevicesTool().execute()
        assert "Shared Pixel 9" in tool_res.output


@pytest.mark.asyncio
async def test_laptop_agent_requires_confirmation_for_high_risk_tools():
    """#4: LaptopAgent does not auto-approve high-risk tools without explicit confirmation."""
    agent = LaptopAgent()
    res = await agent.execute_tool("delete_path", {"path": "C:/temp/fake.txt"}, skip_confirmation=False)
    assert res.success is False
    assert agent._confirmation.has_pending is True


@pytest.mark.asyncio
async def test_compound_goals_propagate_failure_and_permission_block(monkeypatch: pytest.MonkeyPatch) -> None:
    """#7: Compound goal pipeline halts and propagates failure instead of returning completed."""
    router = MagicMock()
    router.initialize = AsyncMock()
    agent = ConversationalComputerUseAgent(router=router)
    mock_flow = AsyncMock(
        return_value={
            "status": "permission_blocked",
            "narration": "Mouse permission disabled",
            "error": "Mouse permission disabled",
            "steps_executed": 0,
        }
    )
    monkeypatch.setattr(agent, "_execute_single_goal_flow", mock_flow)

    res = await agent._run_compound_goals(["click start", "open notepad"], original_instruction="click and open")
    assert res["status"] == "permission_blocked"
    assert mock_flow.call_count == 1


@pytest.mark.asyncio
async def test_voice_config_updates_without_running_pipeline(tmp_path: Path):
    """#7: PUT /api/voice/config updates settings even when local mic pipeline is stopped."""
    settings = SeyalAiSettings(
        data_dir=str(tmp_path / "voice-cfg-data"),
        environment="test",
        log_level="ERROR",
        database_url="",
        api=APISettings(host="127.0.0.1"),
        llm=LLMSettings(ollama=LLMOllamaSettings(base_url="http://127.0.0.1:1")),
    )
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.put(
                "/api/voice/config",
                json={"language": "ta-IN", "tts_speed": 1.15},
            )
            assert resp.status_code == 200
            data = resp.json()
            assert data["language"] == "ta-IN"
            assert data["tts_speed"] == 1.15


@pytest.mark.asyncio
async def test_session_reset_and_purge_clear_computer_use_history(tmp_path: Path):
    """Session reset endpoints clear both Brain contexts and Computer-Use agent _convo_history."""
    settings = SeyalAiSettings(
        data_dir=str(tmp_path / "reset-session-data"),
        environment="test",
        log_level="ERROR",
        database_url="",
        api=APISettings(host="127.0.0.1"),
        llm=LLMSettings(ollama=LLMOllamaSettings(base_url="http://127.0.0.1:1")),
    )
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        brain = app.state.brain
        ctx = await brain.get_or_hydrate_context("sess-xyz")
        ctx.add_user_message("hello")
        brain.computer_use_agent._convo_history.append({"role": "user", "content": "prior chat"})

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            res = await client.post("/api/chat/reset")
            assert res.status_code == 200
            assert "sess-xyz" not in brain._contexts
            assert brain.computer_use_agent._convo_history == []

            brain.computer_use_agent._convo_history.append({"role": "user", "content": "prior chat 2"})
            purge_res = await client.post("/api/system/data/purge-conversations")
            assert purge_res.status_code == 200
            assert brain.computer_use_agent._convo_history == []


@pytest.mark.asyncio
async def test_computer_use_chat_auto_learns_explicit_memory(tmp_path: Path):
    """Computer-use conversational mode persists explicit preference patterns via MemoryManager."""
    from seyal_ai.memory.manager import get_memory_manager

    router = MagicMock()
    router.initialize = AsyncMock()
    router.generate = AsyncMock(return_value=MagicMock(content="Saved!", has_tool_calls=False))

    agent = ConversationalComputerUseAgent(router=router)
    res = await agent._handle_conversational_query("Remember that my favorite editor is VSCode")
    assert res["status"] == "completed"

    recalled = await get_memory_manager().recall_memory("favorite_editor")
    assert recalled is not None
    assert "VSCode" in str(recalled.value)
    await get_memory_manager().storage.delete("favorite_editor")
