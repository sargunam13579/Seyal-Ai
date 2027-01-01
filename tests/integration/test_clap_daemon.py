"""
Integration tests for Seyal AI Opt-in Clap-to-Launch Daemon (Feature #6).
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from seyal_ai.api.routes import clap as clap_routes
from seyal_ai.core.orchestrator import is_autonomous_tool_goal
from seyal_ai.services.clap_daemon import (
    ClapSignalAnalyzer,
    ClapToLaunchDaemon,
    reset_clap_daemon,
)
from seyal_ai.services.proactive_daemon import get_proactive_daemon
from seyal_ai.tools.system.clap_tools import ManageClapLaunchTool


def _make_clap_frame(size: int = 512, amp: float = 0.85) -> np.ndarray:
    """Create a realistic high-crest, high-ZCR sharp clap impulse frame."""
    rng = np.random.default_rng(42)
    frame = np.zeros(size, dtype=np.float32)
    # Short broadband burst (~20 samples) with alternating sign flips
    burst = rng.choice([-1.0, 1.0], size=24).astype(np.float32) * amp
    burst[12] = amp
    frame[100:124] = burst
    # Tiny alternating ripple for realistic high-frequency transient decay
    tail = (np.arange(40) % 2 * 2 - 1).astype(np.float32) * (amp * 0.12)
    frame[124:164] = tail
    return frame


def test_clap_analyzer_dsp_double_clap_echo_and_cooldown() -> None:
    analyzer = ClapSignalAnalyzer(sensitivity="medium", required_claps=2, cooldown_sec=5.0)

    # Silence & continuous speech-like sine wave must NOT trigger
    silence = np.zeros(512, dtype=np.float32)
    t = np.linspace(0, 0.032, 512, endpoint=False, dtype=np.float32)
    sine_wave = 0.5 * np.sin(2 * np.pi * 440 * t)
    assert analyzer.process_frame(silence, now_ts=1.0) is False
    assert analyzer.process_frame(sine_wave, now_ts=1.1) is False

    clap = _make_clap_frame()
    # Single clap alone -> False
    assert analyzer.process_frame(clap, now_ts=2.00) is False
    # Echo too close (0.05s) -> ignored
    assert analyzer.process_frame(clap, now_ts=2.05) is False
    # Second clap too late (1.2s gap) -> resets gesture window -> False
    assert analyzer.process_frame(clap, now_ts=3.20) is False
    # Genuine double-clap (0.30s apart) -> triggers ONCE
    assert analyzer.process_frame(clap, now_ts=3.50) is True
    # Cooldown blocks immediate retry
    assert analyzer.process_frame(clap, now_ts=4.00) is False
    assert analyzer.process_frame(clap, now_ts=4.30) is False
    # After 5s cooldown expires -> genuine double-clap triggers again
    assert analyzer.process_frame(clap, now_ts=10.00) is False
    assert analyzer.process_frame(clap, now_ts=10.30) is True


def test_strict_default_off_and_config_reload(tmp_path: Path) -> None:
    d1 = reset_clap_daemon(data_dir=tmp_path)
    st = d1.get_status()
    assert st["running"] is False
    assert st["enabled"] is False
    assert st["auto_start_disabled"] is True

    d1.update_config(sensitivity="high", required_claps=3, action="wake_alert_only")
    # Even reloading a fresh daemon must stay strictly OFF
    d2 = ClapToLaunchDaemon(data_dir=tmp_path)
    st2 = d2.get_status()
    assert st2["running"] is False
    assert st2["enabled"] is False
    assert st2["sensitivity"] == "high"
    assert st2["required_claps"] == 3
    assert st2["action"] == "wake_alert_only"


def test_daemon_start_stop_mic_error_and_simulate(tmp_path: Path) -> None:
    fake_stream = MagicMock()
    events: list[dict] = []
    daemon = ClapToLaunchDaemon(
        data_dir=tmp_path,
        stream_factory=lambda **kw: fake_stream,
        on_trigger=events.append,
    )
    daemon.update_config(action="wake_alert_only")

    st_on = daemon.start()
    assert st_on["running"] is True and st_on["enabled"] is True
    fake_stream.start.assert_called_once()

    sim = daemon.simulate_trigger()
    assert sim["triggered"] is True
    assert len(events) == 1
    assert any(a["category"] == "clap_wake" for a in get_proactive_daemon().get_alerts())

    st_off = daemon.stop()
    assert st_off["running"] is False and st_off["enabled"] is False
    fake_stream.stop.assert_called_once()
    fake_stream.close.assert_called_once()

    # Graceful error when microphone cannot be opened
    def _boom(**kw):
        raise RuntimeError("No input device")

    broken = ClapToLaunchDaemon(data_dir=tmp_path, stream_factory=_boom)
    st_err = broken.start()
    assert st_err["running"] is False
    assert st_err["enabled"] is False
    assert "No input device" in (st_err["last_error"] or "")


@pytest.mark.asyncio
async def test_tool_orchestrator_and_rest_routes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert is_autonomous_tool_goal("enable clap to launch") is True
    assert is_autonomous_tool_goal("clap status") is True

    fake_stream = MagicMock()
    daemon = ClapToLaunchDaemon(data_dir=tmp_path, stream_factory=lambda **kw: fake_stream)
    daemon.update_config(action="wake_alert_only")
    tool = ManageClapLaunchTool(daemon=daemon)

    s0 = await tool.execute(action="status")
    assert s0.success and "OFF by default" in s0.output

    s1 = await tool.execute(action="configure", sensitivity="low", required_claps=3)
    assert s1.success and s1.data["status"]["sensitivity"] == "low"

    s2 = await tool.execute(action="start")
    assert s2.success and s2.data["status"]["running"] is True

    s3 = await tool.execute(action="test")
    assert s3.success and s3.data["triggered"] is True

    s4 = await tool.execute(action="stop")
    assert s4.success and s4.data["status"]["running"] is False

    monkeypatch.setattr(clap_routes, "get_clap_daemon", lambda: daemon)
    app = FastAPI()
    app.include_router(clap_routes.router, prefix="/api")
    client = TestClient(app)

    assert client.get("/api/clap/status").json()["running"] is False
    assert client.post("/api/clap/config", json={"sensitivity": "high"}).json()["sensitivity"] == "high"
    assert client.post("/api/clap/start").json()["running"] is True
    assert client.post("/api/clap/test").json()["triggered"] is True
    assert client.post("/api/clap/stop").json()["running"] is False
