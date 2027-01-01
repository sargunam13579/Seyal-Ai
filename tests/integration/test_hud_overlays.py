"""
Integration tests for Seyal AI In-Cockpit Center Overlays (News, Video, Quiz, Content Review).
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from seyal_ai.api.routes import hud_overlay as hud_routes
from seyal_ai.core.orchestrator import is_autonomous_tool_goal
from seyal_ai.services.hud_overlay import (
    HudOverlayService,
    extract_youtube_id,
)
from seyal_ai.tools.system import get_laptop_tools


def test_extract_youtube_id_variants() -> None:
    assert extract_youtube_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert extract_youtube_id("https://youtu.be/dQw4w9WgXcQ?t=12") == "dQw4w9WgXcQ"
    assert extract_youtube_id("https://www.youtube.com/shorts/dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert extract_youtube_id("https://www.youtube.com/embed/dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert extract_youtube_id("dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert extract_youtube_id("lofi hip hop beats") is None


def test_hud_overlay_service_lifecycle() -> None:
    svc = HudOverlayService()
    assert svc.get_state()["active"] is None
    v0 = svc.get_state()["version"]

    st1 = svc.show_news("AI News", [{"headline": "Headline 1", "source": "Reuters", "url": "https://example.com", "published": "Today"}])
    assert st1["active"]["kind"] == "news"
    assert st1["version"] > v0

    st2 = svc.show_video("Demo", "https://youtu.be/dQw4w9WgXcQ", youtube_id="dQw4w9WgXcQ")
    assert st2["active"]["kind"] == "video"
    assert st2["active"]["youtube_id"] == "dQw4w9WgXcQ"

    st3 = svc.show_quiz("Python", [{"question": "Q?", "options": ["A", "B"], "answer": "A"}])
    assert st3["active"]["kind"] == "quiz"
    res = svc.record_quiz_result(st3["active"]["id"], score=1, total=1)
    assert res["success"] is True

    st4 = svc.show_content("Spec Review", "Looks clean.", findings=[{"severity": "ok", "label": "Auth", "detail": "Safe"}])
    assert st4["active"]["kind"] == "content"
    assert len(st4["active"]["findings"]) == 1

    st5 = svc.dismiss()
    assert st5["active"] is None


def test_hud_overlay_tools_and_routing() -> None:
    tool_names = {t.name for t in get_laptop_tools()}
    assert {
        "show_news_overlay",
        "play_video_overlay",
        "start_quiz_overlay",
        "show_content_overlay",
    }.issubset(tool_names)

    assert is_autonomous_tool_goal("Today top news kaattu")
    assert is_autonomous_tool_goal("YouTube-la Lo-Fi play pannu")
    assert is_autonomous_tool_goal("Python pathi oru quiz podu")
    assert is_autonomous_tool_goal("show review of this document")


def test_hud_overlay_rest_routes() -> None:
    app = FastAPI()
    app.include_router(hud_routes.router, prefix="/api")
    client = TestClient(app)

    r_content = client.post(
        "/api/hud/overlay/content",
        json={"title": "Summary", "body": "All green.", "findings": [{"severity": "ok", "label": "Build", "detail": "OK"}]},
    )
    assert r_content.status_code == 200
    assert r_content.json()["active"]["kind"] == "content"

    r_quiz = client.post(
        "/api/hud/overlay/quiz",
        json={"topic": "Python", "num_questions": 2},
    )
    assert r_quiz.status_code == 200
    oid = r_quiz.json()["active"]["id"]
    assert len(r_quiz.json()["active"]["questions"]) == 2

    r_sub = client.post("/api/hud/overlay/quiz-submit", json={"overlay_id": oid, "score": 2, "total": 2})
    assert r_sub.status_code == 200
    assert r_sub.json()["success"] is True

    r_dis = client.post("/api/hud/overlay/dismiss")
    assert r_dis.status_code == 200
    assert r_dis.json()["active"] is None
