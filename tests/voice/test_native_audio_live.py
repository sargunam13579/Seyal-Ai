"""
Unit tests for Seyal AI Native Python Direct Audio Bridge (sounddevice).
"""

from __future__ import annotations

import asyncio
import time
from unittest.mock import MagicMock

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from seyal_ai.api.routes import voice as voice_routes
from seyal_ai.voice.native_audio import (
    NativeAudioBridge,
    extract_viseme_frame,
    list_audio_devices,
    pcm16_level,
)


def test_pcm16_level_and_viseme_extraction() -> None:
    silence = np.zeros(1024, dtype=np.int16)
    assert pcm16_level(silence) == 0.0
    assert extract_viseme_frame(silence, 24000) == {"level": 0.0, "openness": 0.0, "width": 0.5}

    t = np.linspace(0, 1024 / 24000, 1024, endpoint=False)
    # 750Hz vowel-like wave (strong F1 high -> open jaw)
    tone = (np.sin(2 * np.pi * 750 * t) * 14000).astype(np.int16)
    lvl = pcm16_level(tone)
    vis = extract_viseme_frame(tone, 24000)
    assert lvl > 0.8
    assert vis["level"] > 0.8
    assert vis["openness"] > 0.6


def test_list_audio_devices_and_route() -> None:
    devs = list_audio_devices()
    assert "inputs" in devs and "outputs" in devs
    assert isinstance(devs["inputs"], list) and isinstance(devs["outputs"], list)

    app = FastAPI()
    app.include_router(voice_routes.router, prefix="/api")
    from seyal_ai.platform.security.supabase_auth import require_api_access

    app.dependency_overrides[require_api_access] = lambda: {"sub": "test"}
    client = TestClient(app)
    r = client.get("/api/voice/devices")
    assert r.status_code == 200
    assert "inputs" in r.json() and "outputs" in r.json()


@pytest.mark.asyncio
async def test_native_audio_bridge_echo_guard_mute_and_flush() -> None:
    loop = asyncio.get_running_loop()
    in_stream = MagicMock()
    out_stream = MagicMock()
    telemetry_events: list[dict] = []

    bridge = NativeAudioBridge(
        loop=loop,
        interrupt_enabled=False,
        on_telemetry=telemetry_events.append,
        input_stream_factory=lambda **kw: in_stream,
        output_stream_factory=lambda **kw: out_stream,
    )
    bridge.start()
    try:
        assert bridge.is_running is True
        in_stream.start.assert_called_once()
        out_stream.start.assert_called_once()

        # Loud mic chunk while idle -> enqueued
        loud = np.full((1024, 1), 2000, dtype=np.int16)
        bridge._mic_callback(loud, 1024, None, None)
        await asyncio.sleep(0.02)
        assert not bridge.pcm_in_queue.empty()
        got = bridge.pcm_in_queue.get_nowait()
        assert len(got) == 2048

        # Muted -> NOT enqueued
        bridge.set_muted(True)
        bridge._mic_callback(loud, 1024, None, None)
        await asyncio.sleep(0.02)
        assert bridge.pcm_in_queue.empty()
        bridge.set_muted(False)

        # Half-duplex EchoGuard -> suppressed while speaking
        bridge._is_speaking = True
        bridge._mic_callback(loud, 1024, None, None)
        await asyncio.sleep(0.02)
        assert bridge.pcm_in_queue.empty()
        bridge._is_speaking = False
        bridge._last_speak_end = time.monotonic() - 2.0

        # Output slicing & instant flush
        bridge.enqueue_output_pcm24k(bytes(2400 * 5))
        drained = bridge.flush_output()
        assert drained >= 1
        assert bridge.is_speaking is False
    finally:
        bridge.stop()
        assert bridge.is_running is False
        in_stream.stop.assert_called_once()
        out_stream.stop.assert_called_once()
