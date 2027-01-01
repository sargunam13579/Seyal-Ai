"""
Integration tests for Seyal AI Phone Remote Control Web Dashboard & QR Pairing.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from seyal_ai.api.routes import remote as remote_routes
from seyal_ai.services.phone_remote import (
    PhoneRemoteServer,
    detect_lan_ip,
    generate_qr_data_uri,
)


def test_detect_lan_ip_and_qr_generation() -> None:
    ip = detect_lan_ip()
    assert isinstance(ip, str) and len(ip.split(".")) == 4

    uri = generate_qr_data_uri("http://192.168.1.10:8765/?k=demo123")
    assert uri.startswith("data:image/svg+xml;base64,")
    assert len(uri) > 400


def test_phone_remote_auth_pin_command_and_rotate() -> None:
    srv = PhoneRemoteServer()
    fake_brain = MagicMock()
    fake_brain._computer_use_agent = MagicMock()
    fake_brain._computer_use_agent.run_goal = AsyncMock(
        return_value={"status": "completed", "narration": "Chrome opened on laptop."}
    )
    srv._brain = fake_brain

    app = srv.create_remote_app()
    client = TestClient(app)

    # 1. Unauthenticated access rejected
    assert client.get("/remote/status").status_code == 401

    # 2. Wrong PIN rejected
    assert client.post("/remote/auth", json={"pin": "000000" if srv.pin != "000000" else "999999"}).status_code == 401

    # 3. Login page renders Seyal AI branding cleanly
    login_html = client.get("/").text
    assert "Seyal AI" in login_html

    # 4. Valid PIN sets HttpOnly cookie and grants access
    auth_resp = client.post("/remote/auth", json={"pin": srv.pin})
    assert auth_resp.status_code == 200
    assert auth_resp.json()["success"] is True

    dash_html = client.get("/").text
    assert "Phone Remote Control" in dash_html
    assert "Seyal AI" in dash_html

    st = client.get("/remote/status")
    assert st.status_code == 200
    body = st.json()
    assert "cpu_percent" in body and "ram_percent" in body and "disk_percent" in body

    # 5. Remote command delegates to brain._computer_use_agent.run_goal
    cmd_resp = client.post("/remote/command", json={"command": "Open Chrome"})
    assert cmd_resp.status_code == 200
    assert cmd_resp.json()["success"] is True
    assert "Chrome opened" in cmd_resp.json()["reply"]
    fake_brain._computer_use_agent.run_goal.assert_awaited_once_with("Open Chrome")

    # 6. Key rotation immediately invalidates old key/cookie
    old_key = srv.access_key
    srv.rotate_key()
    assert srv.access_key != old_key
    assert client.get("/remote/status", headers={"X-Seyal-Remote-Key": old_key}).status_code == 401
    assert client.get("/remote/status", headers={"X-Seyal-Remote-Key": srv.access_key}).status_code == 200


def test_remote_management_routes() -> None:
    app = FastAPI()
    app.include_router(remote_routes.router, prefix="/api")
    client = TestClient(app)

    r1 = client.get("/api/remote/status")
    assert r1.status_code == 200
    old_pin = r1.json()["pin"]
    assert len(old_pin) == 6

    r2 = client.post("/api/remote/rotate-key")
    assert r2.status_code == 200
    assert len(r2.json()["pin"]) == 6
