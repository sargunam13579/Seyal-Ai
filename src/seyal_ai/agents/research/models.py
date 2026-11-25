"""
Seyal AI — Autonomous Research Agent: Pydantic V2 Research Contracts.

Immutable, typed data structures for the full research pipeline:
- ResearchQuery: A single research question with filters
- ResearchPlan: Decomposed topic with sub-questions and search queries
- SourceItem: Scraped source with metadata and relevance score
- ResearchReport: Synthesized report with citations and references
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ResearchQuery(BaseModel):
    """
    A single research question with optional filters (date, domain bias, etc.).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    question: str = Field(..., description="The research question or sub-topic")
    query: str = Field(..., description="The actual search query string")
    date_filter: str | None = Field(
        None, description="ISO date range filter e.g. '2023-01-01/2024-12-31'"
    )
    domain_bias: frozenset[str] | None = Field(
        None, description="Allowed/preferred domains (e.g. {'arxiv.org', 'wikipedia.org'})"
    )
    max_results: int = Field(5, ge=1, le=50, description="Maximum results to fetch")
    concurrency_weight: float = Field(1.0, ge=0.1, le=2.0, description="Priority weight for parallel scheduling")

    @field_validator("question")
    @classmethod
    def _question_not_empty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("Research question must not be empty")
        return v.strip()

    @field_validator("query")
    @classmethod
    def _query_not_empty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("Search query must not be empty")
        return v.strip()


class ResearchPlan(BaseModel):
    """
    Decomposed research topic with generated sub-questions and search queries.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    title: str = Field(..., description="Concise research title")
    topic: str = Field(..., description="Original research topic")
    queries: list[ResearchQuery] = Field(
        ..., description="3-7 distinct, targeted search queries with filters"
    )
    key_aspects: list[str] = Field(
        ..., description="3-4 orthogonal sub-questions to investigate"
    )
    generated_at: datetime = Field(
        default_factory=datetime.utcnow, description="When the plan was generated"
    )

    @field_validator("queries")
    @classmethod
    def _queries_min_max(cls, v: list[ResearchQuery]) -> list[ResearchQuery]:
        if len(v) < 3 or len(v) > 7:
            raise ValueError("ResearchPlan must have 3-7 queries")
        return v

    @field_validator("key_aspects")
    @classmethod
    def _aspects_min_max(cls, v: list[str]) -> list[str]:
        if len(v) < 3 or len(v) > 4:
            raise ValueError("ResearchPlan must have 3-4 key aspects")
        return v


class SourceItem(BaseModel):
    """
    A scraped source with metadata, extracted content, and relevance ranking.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    url: str = Field(..., description="Canonical URL of the source")
    title: str = Field(..., description="Article or document title")
    snippet: str = Field(..., description="Short excerpt relevant to the query")
    content: str = Field("", description="Full extracted text (trimmed to token budget)")
    relevance_score: float = Field(
        0.0, ge=0.0, le=1.0, description="Semantic similarity to the sub-question"
    )
    source_index: int = Field(
        ..., ge=1, le=100, description="Immutable index [n] for citations"
    )
    fetched_at: datetime = Field(
        default_factory=datetime.utcnow, description="When the source was fetched"
    )
    content_type: str = Field(
        "web", description="Type: 'web', 'pdf', 'arxiv', 'html'"
    )
    error: str | None = Field(None, description="Error message if fetch failed")

    @field_validator("url")
    @classmethod
    def _url_valid(cls, v: str) -> str:
        if not v.startswith(("http://", "https://")):
            raise ValueError("URL must start with http:// or https://")
        return v

    @field_validator("relevance_score")
    @classmethod
    def _relevance_range(cls, v: float) -> float:
        return max(0.0, min(1.0, v))


class ResearchReport(BaseModel):
    """
    Final synthesized research report with citations and structured sections.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    topic: str = Field(..., description="Original research topic")
    title: str = Field(..., description="Report title")
    report_markdown: str = Field(..., description="Complete Markdown report with citations")
    sources_count: int = Field(ge=0, description="Number of unique sources used")
    sources: frozenset[SourceItem] = Field(
        ..., description="Immutable set of SourceItem objects"
    )
    generated_at: datetime = Field(
        default_factory=datetime.utcnow, description="When the report was generated"
    )
    total_tokens_estimate: int = Field(
        0, ge=0, description="Estimated prompt tokens used for generation"
    )
    generation_time_seconds: float = Field(
        0.0, ge=0.0, description="Wall-clock time for report generation"
    )

    @property
    def citation_map(self) -> dict[int, str]:
        """Map from citation index [n] -> source URL."""
        return {s.source_index: s.url for s in self.sources}

    @property
    def reference_list(self) -> str:
        """Rendered References section as Markdown."""
        lines = [f"[{s.source_index}] {s.title}: {s.url}" for s in sorted(self.sources, key=lambda x: x.source_index)]
        return "\n".join(lines)