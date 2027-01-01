"""
Integration tests for Seyal AI Smart Unprompted Check-ins (Proactive 2.0 — Feature #5).
"""

from __future__ import annotations

import datetime
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from seyal_ai.api.routes import proactive as proactive_routes
from seyal_ai.core.orchestrator import is_autonomous_tool_goal
from seyal_ai.services.proactive_daemon import ProactiveWorkerDaemon
from seyal_ai.services.user_knowledge_service import UserKnowledgeService
from seyal_ai.tools.personal.proactive_tools import ConfigureProactiveCheckinsTool
from seyal_ai.utils.events import EventBus


def _local_ts(year: int, month: int, day: int, hour: int, minute: int = 0) -> float:
    return datetime.datetime(year, month, day, hour, minute, 0).timestamp()


def _make_daemon(
    tmp_path: Path,
    window_title: str = "Visual Studio Code - main.py",
    ram_pct: float = 45.0,
) -> tuple[ProactiveWorkerDaemon, UserKnowledgeService, EventBus]:
    hub = UserKnowledgeService(file_path=tmp_path / "hub.json")
    hub.set_user_knowledge_item("preferred_name", "Sago")
    hub.set_user_knowledge_item("current_project", "Seyal AI")
    scheduler = MagicMock()
    scheduler.start = AsyncMock()
    scheduler.stop = AsyncMock()
    bus = EventBus()
    daemon = ProactiveWorkerDaemon(
        hub_service=hub,
        scheduler=scheduler,
        event_bus=bus,
        data_dir=tmp_path,
        active_window_provider=lambda: {"hwnd": 1, "title": window_title},
        ram_percent_provider=lambda: ram_pct,
    )
    return daemon, hub, bus


@pytest.mark.asyncio
async def test_silence_threshold_context_and_cooldown(tmp_path: Path) -> None:
    daemon, hub, _ = _make_daemon(tmp_path, window_title="Visual Studio Code - app.py")
    base = _local_ts(2027, 1, 2, 10, 0)
    hub.add_reminder("Push commit", target_time="in 5 hours", now_ts=base)

    # First tick seeds user activity at `base`
    r0 = await daemon.check_now(now_ts=base)
    assert r0["new_alerts_count"] == 0

    # 20 min silence -> still below 30 min threshold
    r1 = await daemon.check_now(now_ts=base + 20 * 60)
    assert r1["new_alerts_count"] == 0

    # 35 min silence -> fires personalized coding check-in
    r2 = await daemon.check_now(now_ts=base + 35 * 60)
    checkins = [a for a in r2["new_alerts"] if a["category"] == "checkin"]
    assert len(checkins) == 1
    assert "Sago" in checkins[0]["message"]
    assert "Seyal AI" in checkins[0]["message"]
    assert "1 pending reminder" in checkins[0]["message"]
    assert checkins[0]["metadata"]["window_kind"] == "coding"

    # 60 min (only 25 min since last check-in) -> blocked by 45 min cooldown
    r3 = await daemon.check_now(now_ts=base + 60 * 60)
    assert [a for a in r3["new_alerts"] if a["category"] == "checkin"] == []

    # 85 min (50 min since last check-in, silence still >= 30 min) -> fires rotated variant
    r4 = await daemon.check_now(now_ts=base + 85 * 60)
    checkins2 = [a for a in r4["new_alerts"] if a["category"] == "checkin"]
    assert len(checkins2) == 1
    assert checkins2[0]["message"] != checkins[0]["message"]


@pytest.mark.asyncio
async def test_quiet_hours_suppress_checkins_but_not_reminders(tmp_path: Path) -> None:
    daemon, hub, _ = _make_daemon(tmp_path, window_title="Desktop")
    late = _local_ts(2027, 1, 2, 23, 30)
    daemon.record_user_activity(now_ts=late - 40 * 60)
    hub.add_reminder("Take medicine", target_time="in 10 seconds", now_ts=late - 20)

    res = await daemon.check_now(now_ts=late)
    cats = [a["category"] for a in res["new_alerts"]]
    assert "reminder" in cats
    assert "checkin" not in cats
    assert daemon.get_checkin_config(now_ts=late)["in_quiet_hours"] is True


@pytest.mark.asyncio
async def test_fullscreen_game_suppression_and_force_override(tmp_path: Path) -> None:
    daemon, _, _ = _make_daemon(tmp_path, window_title="VALORANT  ")
    base = _local_ts(2027, 1, 2, 14, 0)
    daemon.record_user_activity(now_ts=base - 60 * 60)

    blocked = await daemon.check_now(now_ts=base)
    assert [a for a in blocked["new_alerts"] if a["category"] == "checkin"] == []

    forced = await daemon.trigger_smart_checkin_now(now_ts=base)
    assert forced["alert"] is not None
    assert forced["alert"]["category"] == "checkin"


@pytest.mark.asyncio
async def test_activity_event_resets_silence_and_ram_guard(tmp_path: Path) -> None:
    daemon, _, bus = _make_daemon(tmp_path, window_title="Chrome", ram_pct=94.2)
    await daemon.start()
    try:
        t0 = _local_ts(2027, 1, 2, 15, 0)
        daemon.record_user_activity(now_ts=t0)
        # Emit user.message via EventBus -> updates activity ts to wall clock
        await bus.emit("user.message", {"content": "hello"})
        assert daemon._last_user_activity_ts is not None
        assert daemon._last_user_activity_ts != t0

        # Reset activity to deterministic t0, advance 2 min -> RAM guard fires once
        daemon.record_user_activity(now_ts=t0)
        r1 = await daemon.check_now(now_ts=t0 + 120)
        ram_alerts = [a for a in r1["new_alerts"] if a["category"] == "system"]
        assert len(ram_alerts) == 1
        assert "94%" in ram_alerts[0]["message"]

        # 5 min later -> still inside 30 min RAM cooldown
        r2 = await daemon.check_now(now_ts=t0 + 300)
        assert [a for a in r2["new_alerts"] if a["category"] == "system"] == []
    finally:
        await daemon.stop()


@pytest.mark.asyncio
async def test_snooze_and_config_persistence(tmp_path: Path) -> None:
    d1, _, _ = _make_daemon(tmp_path)
    d1.update_checkin_config(
        smart_checkins_enabled=True,
        silence_threshold_min=20,
        cooldown_min=30,
        quiet_hours_start=22,
        quiet_hours_end=8,
    )
    base = _local_ts(2027, 1, 2, 12, 0)
    snoozed = d1.snooze_checkins(minutes=60, now_ts=base)
    assert snoozed["is_snoozed"] is True

    # Reload a fresh daemon from same data_dir
    d2, _, _ = _make_daemon(tmp_path)
    cfg = d2.get_checkin_config(now_ts=base + 30 * 60)
    assert cfg["silence_threshold_min"] == 20
    assert cfg["cooldown_min"] == 30
    assert cfg["quiet_hours_start"] == 22
    assert cfg["quiet_hours_end"] == 8
    assert cfg["is_snoozed"] is True

    d2.record_user_activity(now_ts=base - 60 * 60)
    # Still snoozed at +30m
    assert [a for a in (await d2.check_now(now_ts=base + 30 * 60))["new_alerts"] if a["category"] == "checkin"] == []
    # Snooze expired at +61m
    assert len([a for a in (await d2.check_now(now_ts=base + 61 * 60))["new_alerts"] if a["category"] == "checkin"]) == 1


@pytest.mark.asyncio
async def test_tool_orchestrator_and_rest_routes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert is_autonomous_tool_goal("check-ins off pannu") is True
    assert is_autonomous_tool_goal("snooze check-in for 1 hour") is True

    daemon, _, _ = _make_daemon(tmp_path)
    tool = ConfigureProactiveCheckinsTool(daemon=daemon)

    s0 = await tool.execute(action="status")
    assert s0.success and "enabled" in s0.output

    s1 = await tool.execute(action="disable")
    assert s1.success and s1.data["config"]["smart_checkins_enabled"] is False

    s2 = await tool.execute(action="enable")
    assert s2.success and s2.data["config"]["smart_checkins_enabled"] is True

    s3 = await tool.execute(action="configure", silence_minutes=15, cooldown_minutes=25, quiet_hours_start=23, quiet_hours_end=6)
    assert s3.success and s3.data["config"]["silence_threshold_min"] == 15

    s4 = await tool.execute(action="snooze", snooze_minutes=30)
    assert s4.success and s4.data["config"]["is_snoozed"] is True

    s5 = await tool.execute(action="checkin_now")
    assert s5.success and s5.data["alert"] is not None

    monkeypatch.setattr(proactive_routes, "get_proactive_daemon", lambda: daemon)
    app = FastAPI()
    app.include_router(proactive_routes.router, prefix="/api")
    client = TestClient(app)

    assert client.get("/api/proactive/config").status_code == 200
    assert client.post("/api/proactive/config", json={"silence_threshold_min": 40, "clear_snooze": True}).json()["silence_threshold_min"] == 40
    assert client.post("/api/proactive/snooze", json={"minutes": 45}).json()["is_snoozed"] is True
    assert client.post("/api/proactive/activity", json={"source": "mic"}).json()["last_user_activity_ts"] > 0
    assert client.post("/api/proactive/checkin-now").json()["alert"] is not None
