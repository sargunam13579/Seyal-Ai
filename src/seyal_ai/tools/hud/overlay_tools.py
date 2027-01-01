"""
Seyal AI In-Cockpit Overlay Voice Tools.

Projects live News, YouTube/Video, Interactive Quiz, and Document/Content Reviews
directly into the center of the tactical HUD from voice commands.
"""

from __future__ import annotations

import urllib.parse
from typing import Any

from seyal_ai.services.hud_overlay import (
    extract_youtube_id,
    fetch_live_news,
    generate_quiz_questions,
    get_hud_overlay_service,
    search_youtube_video_id,
)
from seyal_ai.tools.base import BaseTool, RiskLevel, TargetDevice, ToolResult


class ShowNewsOverlayTool(BaseTool):
    """Fetch live news headlines and display them inside the Seyal AI cockpit center."""

    @property
    def name(self) -> str:
        return "show_news_overlay"

    @property
    def description(self) -> str:
        return "Fetch latest live news headlines for any topic and display them inside the Seyal AI HUD overlay."

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "topic": {"type": "string", "description": "News topic (e.g., 'top world news', 'AI news', 'India tech')."},
                "max_items": {"type": "integer", "description": "Number of headlines (default: 6)."},
            },
            "required": [],
        }

    @property
    def category(self) -> str:
        return "hud"

    @property
    def risk_level(self) -> RiskLevel:
        return RiskLevel.LOW

    @property
    def target_device(self) -> TargetDevice:
        return TargetDevice.LAPTOP

    async def execute(self, topic: str = "top world news", max_items: int = 6, **kwargs: Any) -> ToolResult:
        items = await fetch_live_news(topic=topic, max_items=max_items)
        get_hud_overlay_service().show_news(topic=topic, items=items)
        if not items:
            return ToolResult.ok(f"Opened news panel for '{topic}', though no live headlines loaded right now.")
        top = items[0]["headline"]
        return ToolResult.ok(f"Showing {len(items)} live headlines for {topic}. Top story: {top}", items=items)


class PlayVideoOverlayTool(BaseTool):
    """Search or open a YouTube/direct video inside the Seyal AI cockpit center."""

    @property
    def name(self) -> str:
        return "play_video_overlay"

    @property
    def description(self) -> str:
        return "Play a YouTube video/song or direct video URL right inside the Seyal AI cockpit overlay."

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "query_or_url": {"type": "string", "description": "YouTube URL, video ID, or search query."},
                "title": {"type": "string", "description": "Optional display title."},
            },
            "required": ["query_or_url"],
        }

    @property
    def category(self) -> str:
        return "hud"

    @property
    def risk_level(self) -> RiskLevel:
        return RiskLevel.LOW

    @property
    def target_device(self) -> TargetDevice:
        return TargetDevice.LAPTOP

    async def execute(self, query_or_url: str = "", title: str = "", **kwargs: Any) -> ToolResult:
        raw = query_or_url.strip()
        if not raw:
            return ToolResult.fail("Parameter 'query_or_url' is required.")
        yt_id = extract_youtube_id(raw)
        disp_title = title.strip()
        video_url = raw
        if not yt_id and not raw.lower().endswith((".mp4", ".webm", ".ogg")):
            yt_id, found_title = await search_youtube_video_id(raw)
            if not disp_title:
                disp_title = found_title or raw
            if not yt_id:
                video_url = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(raw)}"
        if not disp_title:
            disp_title = raw
        get_hud_overlay_service().show_video(title=disp_title, video_url=video_url, youtube_id=yt_id, query=raw)
        if yt_id:
            return ToolResult.ok(f"Playing '{disp_title}' inside the cockpit.", youtube_id=yt_id)
        return ToolResult.ok(f"Opened video search link for '{disp_title}' inside the cockpit.")


class StartQuizOverlayTool(BaseTool):
    """Generate and project an interactive multiple-choice quiz inside the cockpit."""

    @property
    def name(self) -> str:
        return "start_quiz_overlay"

    @property
    def description(self) -> str:
        return "Start an interactive quiz on any topic inside the Seyal AI cockpit center overlay."

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "topic": {"type": "string", "description": "Quiz topic (e.g., 'Python', 'AI basics')."},
                "num_questions": {"type": "integer", "description": "Number of questions (1-6, default: 4)."},
            },
            "required": ["topic"],
        }

    @property
    def category(self) -> str:
        return "hud"

    @property
    def risk_level(self) -> RiskLevel:
        return RiskLevel.LOW

    @property
    def target_device(self) -> TargetDevice:
        return TargetDevice.LAPTOP

    async def execute(self, topic: str = "", num_questions: int = 4, **kwargs: Any) -> ToolResult:
        cleaned = topic.strip() or "General Knowledge"
        qs = await generate_quiz_questions(topic=cleaned, num_questions=num_questions)
        get_hud_overlay_service().show_quiz(topic=cleaned, questions=qs)
        return ToolResult.ok(f"Started a {len(qs)}-question quiz on {cleaned} inside the cockpit.", questions=qs)


class ShowContentOverlayTool(BaseTool):
    """Display a structured text summary, report, or review card inside the cockpit."""

    @property
    def name(self) -> str:
        return "show_content_overlay"

    @property
    def description(self) -> str:
        return "Display a structured summary, note, or document/code review panel inside the Seyal AI cockpit overlay."

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Panel heading."},
                "body": {"type": "string", "description": "Main review/summary text."},
                "subtitle": {"type": "string", "description": "Optional subtitle."},
            },
            "required": ["title", "body"],
        }

    @property
    def category(self) -> str:
        return "hud"

    @property
    def risk_level(self) -> RiskLevel:
        return RiskLevel.LOW

    @property
    def target_device(self) -> TargetDevice:
        return TargetDevice.LAPTOP

    async def execute(self, title: str = "", body: str = "", subtitle: str = "", **kwargs: Any) -> ToolResult:
        if not title.strip():
            return ToolResult.fail("Parameter 'title' is required.")
        get_hud_overlay_service().show_content(title=title, body=body, subtitle=subtitle)
        return ToolResult.ok(f"Displayed '{title.strip()}' in the cockpit overlay.")


def get_hud_overlay_tools() -> list[BaseTool]:
    """Return all in-cockpit overlay voice tools."""
    return [
        ShowNewsOverlayTool(),
        PlayVideoOverlayTool(),
        StartQuizOverlayTool(),
        ShowContentOverlayTool(),
    ]
