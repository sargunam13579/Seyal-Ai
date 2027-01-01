"""Tests for CORS hardening and sensitive API route authentication."""

from __future__ import annotations

import jwt
from fastapi.testclient import TestClient

from seyal_ai.api.app import create_app
from seyal_ai.core.config import SecuritySettings, SeyalAiSettings


class TestCorsAndRouteAuthHardening:
    """Verifies non-wildcard CORS defaults and auth enforcement on sensitive routes."""

    def test_default_cors_origins_do_not_include_wildcard(self):
        settings = SeyalAiSettings()
        assert "*" not in settings.api.cors_origins
        assert "http://localhost:5173" in settings.api.cors_origins
        assert "http://127.0.0.1:8000" in settings.api.cors_origins

    def test_sensitive_routes_reject_unauthenticated_requests_in_production(self):
        prod_settings = SeyalAiSettings(
            environment="production",
            supabase_jwt_secret="super-secret-prod-jwt-key-32bytes!",
            security=SecuritySettings(allow_dev_auth_bypass=False),
        )
        app = create_app(prod_settings)
        client = TestClient(app)

        assert client.get("/api/permissions").status_code == 401
        assert client.get("/api/safety").status_code == 401
        assert client.post("/api/life_os/schedule-check", json={"calendar_events": []}).status_code == 401
        assert client.get("/api/personal/memory/default").status_code == 401

        # Valid JWT token unlocks access
        token = jwt.encode(
            {"sub": "user-1", "aud": "authenticated", "exp": 2524608000},
            "super-secret-prod-jwt-key-32bytes!",
            algorithm="HS256",
        )
        headers = {"Authorization": f"Bearer {token}"}
        assert client.get("/api/permissions", headers=headers).status_code == 200
        assert client.get("/api/safety", headers=headers).status_code == 200
