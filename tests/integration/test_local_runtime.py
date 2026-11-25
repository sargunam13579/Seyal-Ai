"""Integration tests against the real local Seyal AI application stack."""

from __future__ import annotations

from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from seyal_ai.api.app import create_app
from seyal_ai.core.config import (
    APISettings,
    LLMOllamaSettings,
    LLMSettings,
    SeyalAiSettings,
)
from seyal_ai.database.engine import get_session
from seyal_ai.platform.database.models import User


@pytest.mark.integration
@pytest.mark.asyncio
async def test_local_app_startup_api_and_sqlite_persistence(tmp_path: Path) -> None:
    """Run the actual app lifecycle, call its API, and persist data in isolated SQLite."""
    settings = SeyalAiSettings(
        data_dir=str(tmp_path / "seyal-ai-data"),
        environment="test",
        log_level="ERROR",
        database_url="",
        gemini_api_key="",
        openai_api_key="",
        anthropic_api_key="",
        api=APISettings(host="127.0.0.1"),
        llm=LLMSettings(
            ollama=LLMOllamaSettings(base_url="http://127.0.0.1:1"),
        ),
    )
    app = create_app(settings)

    async with app.router.lifespan_context(app):
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            health = await client.get("/api/health")
            assert health.status_code == 200
            assert health.json()["status"] == "ok"

        async with get_session() as session:
            user = User(name="Integration Test User")
            session.add(user)
            await session.flush()
            user_id = user.id

        async with get_session() as session:
            persisted_user = await session.get(User, user_id)
            assert persisted_user is not None
            assert persisted_user.name == "Integration Test User"
