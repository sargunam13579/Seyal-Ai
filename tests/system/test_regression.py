"""
Seyal AI Regression Testing Suite.

Verifies real production implementations against previously identified regressions:
1. REGRESSION-01: EventBus Multi-Subscriber Dispatch, Detachment & Fault Isolation.
2. REGRESSION-02: VAD Acoustic Echo Suppression While Assistant Is Speaking.
3. REGRESSION-03: STT Whisper Hallucination Filtering & Pseudo-JSON Cleaning (`sanitize_transcribed_text`).
4. REGRESSION-04: Conversation Lock Isolation & Context Poisoning Rollback on Failed LLM Turns.
5. REGRESSION-05: Emergency Stop Idempotence & Safe Double-Cancellation.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import numpy as np
import pytest

from seyal_ai.core.brain import SeyalAiBrain
from seyal_ai.core.config import APISettings, LLMOllamaSettings, LLMSettings, SeyalAiSettings
from seyal_ai.core.context import ContextManager
from seyal_ai.core.orchestrator import Orchestrator
from seyal_ai.planning.cancellation import CancellationManager
from seyal_ai.tools.executor import ToolExecutor
from seyal_ai.tools.registry import ToolRegistry
from seyal_ai.utils.events import Event, EventBus
from seyal_ai.voice.stt.sanitizer import sanitize_transcribed_text
from seyal_ai.voice.vad import VADState, VoiceActivityDetector

# ===========================================================================
# 1. REGRESSION-01: EVENT BUS SUBSCRIBER DISPATCH & DETACHMENT INTEGRITY
# ===========================================================================


class TestEventBusListenerRegression:
    """Verifies real EventBus notifies multiple subscribers and isolates handler faults."""

    @pytest.mark.asyncio
    async def test_regression_event_bus_multiple_subscribers_and_detach(self) -> None:
        bus = EventBus()
        view_events: list[str] = []
        logger_events: list[str] = []

        async def view_handler(evt: Event) -> None:
            view_events.append(str(evt.data.get("text", "")))

        async def logger_handler(evt: Event) -> None:
            logger_events.append(str(evt.data.get("text", "")))

        async def failing_handler(evt: Event) -> None:
            raise RuntimeError("Transient UI listener error")

        bus.on("voice.transcript", view_handler)
        bus.on("voice.transcript", failing_handler)
        bus.on("voice.transcript", logger_handler)

        await bus.emit("voice.transcript", {"text": "Open visual studio code now"})
        assert view_events == ["Open visual studio code now"]
        assert logger_events == ["Open visual studio code now"]

        bus.off("voice.transcript", view_handler)
        await bus.emit("voice.transcript", {"text": "Second instruction"})
        assert view_events == ["Open visual studio code now"]
        assert logger_events == ["Open visual studio code now", "Second instruction"]


# ===========================================================================
# 2. REGRESSION-02: VAD ACOUSTIC ECHO SUPPRESSION WHILE SPEAKING
# ===========================================================================


class TestAcousticEchoSuppressionRegression:
    """Verifies real VoiceActivityDetector defers speech-start callbacks during assistant speech."""

    def test_regression_vad_defers_callback_while_assistant_speaking(self) -> None:
        speech_starts: list[bool] = []
        vad = VoiceActivityDetector(
            sample_rate=16000,
            energy_threshold=300,
            silence_threshold_ms=200,
            min_speech_ms=60,
            on_speech_start=lambda: speech_starts.append(True),
        )
        vad._use_silero = False

        # Audio heard while assistant is speaking defers on_speech_start instead of firing mid-speech
        t = np.linspace(0, 0.032, 512, endpoint=False)
        echo_chunk = (2200 * np.sin(2 * np.pi * 440 * t)).astype(np.int16)

        state = vad.process_chunk(echo_chunk, is_assistant_speaking=True)
        assert state == VADState.SPEECH
        assert vad._pending_callback is True
        assert speech_starts == []

        # Once assistant finishes speaking, the deferred callback fires immediately on next chunk
        silence_chunk = np.zeros(512, dtype=np.int16)
        vad.process_chunk(silence_chunk, is_assistant_speaking=False)
        assert vad._pending_callback is False
        assert len(speech_starts) == 1

        # Reset and verify normal IDLE -> SPEECH triggers callback immediately when not speaking
        vad.reset()
        barge_in_chunk = (9000 * np.sin(2 * np.pi * 440 * t)).astype(np.int16)
        state_direct = vad.process_chunk(barge_in_chunk, is_assistant_speaking=False)
        assert state_direct == VADState.SPEECH
        assert vad._pending_callback is False
        assert len(speech_starts) == 2


# ===========================================================================
# 3. REGRESSION-03: REAL STT HALLUCINATION & SANITIZATION REGRESSION
# ===========================================================================


class TestSTTHallucinationSanitizationRegression:
    """Verifies real `sanitize_transcribed_text` strips Whisper artifacts and pseudo-JSON."""

    def test_regression_whisper_hallucination_and_timestamp_filtering(self) -> None:
        hallucination_samples = [
            "[00:00.000]",
            "00:00",
            "00:00:00",
            "Subtitles by Amara.org",
            "Thank you for watching!",
            "Closed captions by Google",
            "can you call",
            "tamil news",
            "இனி தான்",
        ]
        for artifact in hallucination_samples:
            assert sanitize_transcribed_text(artifact) == "", f"Failed to filter '{artifact}'"

        valid_inputs = [
            "What time is it?",
            "Set a timer for 10 minutes",
            "Open my project folder",
        ]
        for speech in valid_inputs:
            assert sanitize_transcribed_text(speech) == speech

    def test_regression_pseudo_json_transcript_cleaning(self) -> None:
        raw_pseudo_json = '{"text": "open chrome browser", "language": "en"}'
        assert sanitize_transcribed_text(raw_pseudo_json) == "open chrome browser"

        fenced_json = '```json\n{"text": "check battery status", "language": "en"}\n```'
        assert sanitize_transcribed_text(fenced_json) == "check battery status"


# ===========================================================================
# 4. REGRESSION-04: CONVERSATION ISOLATION & FAILED-TURN ROLLBACK
# ===========================================================================


class TestContextIsolationAndRollbackRegression:
    """Verifies per-conversation isolation and Orchestrator context rollback on LLM errors."""

    @pytest.mark.asyncio
    async def test_regression_conversation_contexts_isolated_and_rollback_on_error(
        self, tmp_path: Path
    ) -> None:
        settings = SeyalAiSettings(
            data_dir=str(tmp_path / "reg-conv-data"),
            environment="test",
            log_level="ERROR",
            database_url="",
            api=APISettings(host="127.0.0.1"),
            llm=LLMSettings(ollama=LLMOllamaSettings(base_url="http://127.0.0.1:1")),
        )
        brain = SeyalAiBrain(settings)

        ctx_a = await brain.get_or_hydrate_context("conv-alpha")
        ctx_b = await brain.get_or_hydrate_context("conv-beta")
        assert ctx_a is not ctx_b

        ctx_a.add_user_message("Hello Alpha")
        assert ctx_a.message_count == 1
        assert ctx_b.message_count == 0

        # Ensure failing orchestrator call rolls back the dangling user turn
        registry = ToolRegistry()
        executor = ToolExecutor(registry=registry, max_retries=0)
        failing_router = MagicMock()
        failing_router.generate = AsyncMock(side_effect=RuntimeError("Upstream LLM timeout"))
        orch = Orchestrator(
            router=failing_router,
            registry=registry,
            executor=executor,
            context=ContextManager(),
        )

        with pytest.raises(RuntimeError, match="Upstream LLM timeout"):
            await orch.process("Trigger failure", allow_tools=False, context=ctx_b)

        assert ctx_b.message_count == 0
        assert isinstance(brain.get_conversation_lock("conv-alpha"), asyncio.Lock)

        # Temporary In-RAM session resets cleanly without DB dependencies
        brain.reset_conversation("conv-alpha")
        assert "conv-alpha" not in brain._contexts


# ===========================================================================
# 5. REGRESSION-05: EMERGENCY STOP IDEMPOTENCE
# ===========================================================================


class TestEmergencyStopRegression:
    """Verifies that emergency stop is safe to invoke repeatedly without unhandled exceptions."""

    def test_regression_emergency_stop_multiple_invocations(self) -> None:
        cancel_mgr = CancellationManager()
        token1 = cancel_mgr.create_token(plan_id="plan_alpha")
        token2 = cancel_mgr.create_token(plan_id="plan_beta")

        cancel_mgr.emergency_stop(reason="First kill trigger")
        cancel_mgr.emergency_stop(reason="Second kill trigger")
        cancel_mgr.emergency_stop(reason="Third kill trigger")

        assert token1.is_cancelled
        assert token1.is_emergency
        assert token2.is_cancelled
        assert token2.is_emergency
