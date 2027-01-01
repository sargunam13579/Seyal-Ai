"""
Seyal AI In-Cockpit Overlay REST API Routes.
"""

from __future__ import annotations

import urllib.parse
from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from seyal_ai.services.hud_overlay import (
    extract_youtube_id,
    fetch_live_news,
    generate_quiz_questions,
    get_hud_overlay_service,
    search_youtube_video_id,
)

router = APIRouter(prefix="/hud", tags=["hud"])


class NewsOverlayRequest(BaseModel):
    topic: str = Field(default="top world news")
    max_items: int = Field(default=6, ge=1, le=12)


class VideoOverlayRequest(BaseModel):
    query_or_url: str = Field(..., min_length=1)
    title: str = Field(default="")


class QuizOverlayRequest(BaseModel):
    topic: str = Field(..., min_length=1)
    num_questions: int = Field(default=4, ge=1, le=6)
    questions: list[dict[str, Any]] | None = None


class ContentOverlayRequest(BaseModel):
    title: str = Field(..., min_length=1)
    body: str = Field(default="")
    subtitle: str = Field(default="")
    findings: list[dict[str, str]] | None = None


class QuizSubmitRequest(BaseModel):
    overlay_id: str = Field(..., min_length=1)
    score: int = Field(..., ge=0)
    total: int = Field(..., ge=1)


class DismissOverlayRequest(BaseModel):
    overlay_id: str | None = None


@router.get("/overlay")
async def get_overlay_state() -> dict[str, Any]:
    """Return the currently active in-cockpit overlay (or null when idle)."""
    return get_hud_overlay_service().get_state()


@router.post("/overlay/dismiss")
async def dismiss_overlay(body: DismissOverlayRequest | None = None) -> dict[str, Any]:
    """Dismiss the currently active in-cockpit overlay."""
    oid = body.overlay_id if body is not None else None
    return get_hud_overlay_service().dismiss(overlay_id=oid)


@router.post("/overlay/news")
async def post_news_overlay(body: NewsOverlayRequest) -> dict[str, Any]:
    """Fetch live Google News RSS headlines and project them in the cockpit."""
    items = await fetch_live_news(topic=body.topic, max_items=body.max_items)
    return get_hud_overlay_service().show_news(topic=body.topic, items=items)


@router.post("/overlay/video")
async def post_video_overlay(body: VideoOverlayRequest) -> dict[str, Any]:
    """Resolve a YouTube URL/query or direct media URL and project it in the cockpit."""
    raw = body.query_or_url.strip()
    yt_id = extract_youtube_id(raw)
    title = body.title.strip()
    video_url = raw

    if not yt_id and not raw.lower().endswith((".mp4", ".webm", ".ogg")):
        yt_id, found_title = await search_youtube_video_id(raw)
        if not title:
            title = found_title or raw
        if not yt_id:
            video_url = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(raw)}"
    if not title:
        title = raw

    return get_hud_overlay_service().show_video(
        title=title,
        video_url=video_url,
        youtube_id=yt_id,
        query=raw,
    )


@router.post("/overlay/quiz")
async def post_quiz_overlay(request: Request, body: QuizOverlayRequest) -> dict[str, Any]:
    """Generate or display an interactive quiz right inside the cockpit."""
    brain = getattr(request.app.state, "brain", None)
    router_obj = getattr(brain, "_router", None) if brain is not None else None
    questions = body.questions
    if not questions:
        questions = await generate_quiz_questions(
            topic=body.topic,
            num_questions=body.num_questions,
            router=router_obj,
        )
    return get_hud_overlay_service().show_quiz(topic=body.topic, questions=questions)


@router.post("/overlay/content")
async def post_content_overlay(body: ContentOverlayRequest) -> dict[str, Any]:
    """Project a structured document/code review card inside the cockpit."""
    return get_hud_overlay_service().show_content(
        title=body.title,
        body=body.body,
        subtitle=body.subtitle,
        findings=body.findings,
    )


@router.post("/overlay/quiz-submit")
async def post_quiz_submit(body: QuizSubmitRequest) -> dict[str, Any]:
    """Record the user's completed quiz score."""
    return get_hud_overlay_service().record_quiz_result(
        overlay_id=body.overlay_id,
        score=body.score,
        total=body.total,
    )
