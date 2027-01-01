"""
Seyal AI Deep Web Research Tool for Voice & Autonomous Agent Execution.

Enables voice commands like "Search latest AI news and summarize" or
"Research best Python frameworks" using real multi-source web scraping.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from seyal_ai.tools.base import BaseTool, RiskLevel, TargetDevice, ToolResult

if TYPE_CHECKING:
    from seyal_ai.agents.research.searcher import ResearchSearcher


class DeepWebResearchTool(BaseTool):
    """Search the web and extract readable excerpts from multiple verified sources."""

    def __init__(self, searcher: ResearchSearcher | None = None) -> None:
        self._searcher = searcher

    @property
    def name(self) -> str:
        return "deep_web_research"

    @property
    def description(self) -> str:
        return (
            "Search the web across multiple sources, scrape readable excerpts, "
            "and return verified titles, URLs, and key snippets for any topic."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "topic": {
                    "type": "string",
                    "description": "Topic or question to research on the web.",
                },
                "max_results": {
                    "type": "integer",
                    "description": "Maximum number of results to gather (default: 4).",
                },
            },
            "required": ["topic"],
        }

    @property
    def category(self) -> str:
        return "browser"

    @property
    def risk_level(self) -> RiskLevel:
        return RiskLevel.LOW

    @property
    def target_device(self) -> TargetDevice:
        return TargetDevice.LAPTOP

    async def execute(self, topic: str = "", max_results: int = 4, **kwargs: Any) -> ToolResult:
        clean = topic.strip()
        if not clean:
            return ToolResult.fail("Parameter 'topic' is required.")

        searcher = self._searcher
        if searcher is None:
            from seyal_ai.agents.research.searcher import ResearchSearcher

            searcher = ResearchSearcher()
            self._searcher = searcher

        sources = await searcher.search_and_extract(
            [clean],
            max_results_per_query=max(1, min(int(max_results), 8)),
            max_total_excerpts=max(1, min(int(max_results), 6)),
        )
        if not sources:
            return ToolResult.fail(f"No web sources could be retrieved for '{clean}'.")

        lines = [f"Found {len(sources)} source(s) for '{clean}':"]
        for idx, s in enumerate(sources, start=1):
            desc = (s.get("snippet") or s.get("excerpt") or "").strip()[:220]
            lines.append(f"{idx}. {s.get('title', 'Source')} ({s.get('url', '')}): {desc}")

        return ToolResult.ok(
            "\n".join(lines),
            topic=clean,
            sources_count=len(sources),
            sources=sources,
        )
