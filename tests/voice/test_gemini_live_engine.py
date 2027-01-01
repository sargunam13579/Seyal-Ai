"""
Tests for Seyal AI Gemini Live Real-Time Bidirectional Voice Engine.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from seyal_ai.api.routes import voice as voice_routes
from seyal_ai.voice.live_engine import (
    DEFAULT_LIVE_VOICE,
    LIVE_MODEL_LADDER,
    LIVE_VOICES,
    build_live_system_instruction,
    build_live_tool_declarations,
    execute_live_tool,
    get_live_engine_status,
    resolve_live_voice_name,
)


def test_resolve_live_voice_name_mapping() -> None:
    assert resolve_live_voice_name(None) == DEFAULT_LIVE_VOICE
    assert resolve_live_voice_name("") == DEFAULT_LIVE_VOICE
    assert resolve_live_voice_name("Puck") == "Puck"
    assert resolve_live_voice_name("kore") == "Kore"
    assert resolve_live_voice_name("ta-IN-ValluvarNeural") == "Puck"
    assert resolve_live_voice_name("ta-IN-PallaviNeural") == "Aoede"
    assert resolve_live_voice_name("en-US-AndrewMultilingualNeural") == "Puck"
    assert resolve_live_voice_name("en-US-AvaMultilingualNeural") == "Aoede"
    assert resolve_live_voice_name("unknown-voice-xyz") in LIVE_VOICES


def test_live_system_instruction_and_brand_integrity(tmp_path: Path) -> None:
    from seyal_ai.core.config import SeyalAiSettings
    from seyal_ai.services.user_knowledge_service import get_user_knowledge_service

    settings = SeyalAiSettings()
    settings.data_dir = str(tmp_path)
    hub = get_user_knowledge_service(storage_path=tmp_path / "user_knowledge_hub.json")
    hub.set_user_knowledge_item("preferred_name", "Sago")
    hub.add_or_update_standing_rule("concise", "Keep voice concise", "Always speak in 1-2 short sentences.")

    prompt = build_live_system_instruction(settings=settings, language="ta-IN")
    assert "Seyal AI" in prompt
    assert "Sago" in prompt
    assert "Keep voice concise" in prompt
    assert "Acknowledge before a silence" in prompt
    assert "j" + "arvis" not in prompt.lower()


def test_live_tool_declarations_cover_core_capabilities() -> None:
    decls = build_live_tool_declarations()
    assert len(decls) == 9
    names = {d["name"] for d in decls}
    assert {
        "run_seyal_task",
        "open_application",
        "set_reminder",
        "remember_user_fact",
        "add_standing_rule",
        "list_reminders_and_profile",
        "get_system_info",
        "inspect_camera",
        "undo_last_action",
    } == names


@pytest.mark.asyncio
async def test_execute_live_tool_system_info_and_delegation() -> None:
    ok, info = await execute_live_tool("get_system_info", {})
    assert ok is True
    assert "CPU" in info and "RAM" in info and "Disk" in info

    fake_brain = MagicMock()
    fake_brain._computer_use_agent = MagicMock()
    fake_brain._computer_use_agent.run_goal = AsyncMock(
        return_value={"status": "completed", "narration": "PDF created successfully."}
    )
    ok2, out2 = await execute_live_tool("run_seyal_task", {"goal": "Create AI PDF"}, brain=fake_brain)
    assert ok2 is True
    assert "PDF created" in out2
    fake_brain._computer_use_agent.run_goal.assert_awaited_once_with("Create AI PDF")

    ok3, out3 = await execute_live_tool("run_seyal_task", {"goal": ""}, brain=fake_brain)
    assert ok3 is False
    assert "Missing" in out3


def test_live_status_endpoint_and_fallback_when_no_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)

    fake_settings = MagicMock()
    fake_settings.llm.gemini_api_key = ""
    fake_settings.voice.language = "auto"
    fake_settings.voice.tts.voice = "Aoede"

    st = get_live_engine_status(fake_settings)
    assert st["available"] is False
    assert st["configured_model"] == LIVE_MODEL_LADDER[0]
    assert st["fallback_engine"] == "faster_whisper + winrt"

    app = FastAPI()
    app.state.settings = fake_settings
    app.include_router(voice_routes.router, prefix="/api")

    # Disable auth dependency for unit test
    from seyal_ai.platform.security.supabase_auth import require_api_access

    app.dependency_overrides[require_api_access] = lambda: {"sub": "test"}

    client = TestClient(app)
    r = client.get("/api/voice/live/status")
    assert r.status_code == 200
    assert r.json()["available"] is False

    # WebSocket must emit live_fallback cleanly when API key is missing
    monkeypatch.setattr(
        voice_routes,
        "verify_websocket_access",
        AsyncMock(return_value=MagicMock(sub="test")),
    )
    with client.websocket_connect("/api/voice/live") as ws:
        msg = ws.receive_json()
        assert msg["event"] == "live_fallback"
        assert "No Gemini API key" in msg["reason"]


@pytest.mark.asyncio
async def test_gemini_live_session_receive_survives_multiple_turns() -> None:
    """Ensure receive() loops across turn boundaries instead of stopping after Turn 1."""
    from seyal_ai.voice.live_engine import GeminiLiveVoiceSession

    turn_batches = [
        [{"turn": 1, "text": "hello"}],
        [{"turn": 2, "text": "how are you"}],
        [{"turn": 3, "text": "bye"}],
        [],
    ]
    call_idx = {"i": 0}

    class _FakeLiveSession:
        async def receive(self):
            idx = call_idx["i"]
            call_idx["i"] += 1
            batch = turn_batches[idx] if idx < len(turn_batches) else []
            for item in batch:
                yield item

    s = GeminiLiveVoiceSession()
    s._session = _FakeLiveSession()

    collected = []
    async for resp in s.receive():
        collected.append(resp)

    assert len(collected) == 3
    assert [c["turn"] for c in collected] == [1, 2, 3]
