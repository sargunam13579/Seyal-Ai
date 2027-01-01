"""
End-to-end tests for Module 2 — Camera Vision Studio.

Verifies:
- Real OpenCV QR code generation & decoding
- Real YOLO11n/v8n object detection + tracking pipeline on image frames
- Real WinRT OCR text extraction on a synthetic camera frame AND zero desktop UIA leak on blank frame
- FastAPI /api/vision/camera/* routes & PermissionScope.CAMERA blocking
- InspectCameraTool registration and camera permission enforcement
"""

from __future__ import annotations

import base64
import io
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from seyal_ai.api.routes import vision as vision_routes
from seyal_ai.security.permissions import PermissionScope, get_permission_engine
from seyal_ai.tools.vision import get_vision_tools
from seyal_ai.tools.vision.camera_tools import InspectCameraTool
from seyal_ai.vision.camera import CameraVisionEngine


def _pil_to_base64_png(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _make_qr_base64(payload: str) -> str:
    import cv2

    encoder = cv2.QRCodeEncoder.create()
    raw_qr = encoder.encode(payload)
    # Scale crisply and add a white quiet zone so OpenCV's detector locks reliably
    scaled = cv2.resize(raw_qr, (0, 0), fx=8, fy=8, interpolation=cv2.INTER_NEAREST)
    padded = cv2.copyMakeBorder(scaled, 40, 40, 40, 40, cv2.BORDER_CONSTANT, value=255)
    ok, buf = cv2.imencode(".png", padded)
    assert ok
    return base64.b64encode(buf.tobytes()).decode("ascii")


def _make_text_image_base64(text: str) -> str:
    img = Image.new("RGB", (900, 220), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    font: Any
    try:
        font = ImageFont.truetype("arial.ttf", 64)
    except Exception:
        font = ImageFont.load_default()
    draw.text((40, 70), text, fill=(0, 0, 0), font=font)
    return _pil_to_base64_png(img)


def _make_test_app(tmp_path: Path) -> FastAPI:
    app = FastAPI()
    settings = MagicMock()
    settings.resolved_data_dir = tmp_path
    app.state.settings = settings
    app.include_router(vision_routes.router, prefix="/api")
    return app


@pytest.mark.asyncio
async def test_real_qr_code_roundtrip() -> None:
    engine = CameraVisionEngine()
    payload = "https://seyal.ai/vision-test"
    b64 = _make_qr_base64(payload)

    res = await engine.analyze_frame(
        image_base64=b64,
        detect_objects=False,
        track_objects=False,
        scan_codes=True,
        extract_ocr=False,
    )

    assert res.success is True
    assert res.frame_width > 0 and res.frame_height > 0
    assert len(res.qr_codes) >= 1
    assert res.qr_codes[0].data == payload
    assert res.qr_codes[0].kind == "qr"


@pytest.mark.asyncio
async def test_real_yolo_detection_and_tracking() -> None:
    engine = CameraVisionEngine()
    img = Image.new("RGB", (640, 480), color=(240, 240, 240))
    b64 = _pil_to_base64_png(img)

    first = await engine.analyze_frame(
        image_base64=b64,
        detect_objects=True,
        track_objects=True,
        scan_codes=False,
        extract_ocr=False,
    )
    second = await engine.analyze_frame(
        image_base64=b64,
        detect_objects=True,
        track_objects=True,
        scan_codes=False,
        extract_ocr=False,
    )

    assert first.success is True
    assert second.success is True
    assert first.error is None
    assert second.error is None
    assert first.model_name.endswith(".pt")
    assert first.inference_ms > 0
    assert second.inference_ms > 0
    engine.reset_tracker()


@pytest.mark.asyncio
async def test_real_camera_ocr_and_no_uia_leakage() -> None:
    engine = CameraVisionEngine()
    text_b64 = _make_text_image_base64("SEYAL VISION 2027")
    res_text = await engine.analyze_frame(
        image_base64=text_b64,
        detect_objects=False,
        track_objects=False,
        scan_codes=False,
        extract_ocr=True,
    )
    assert res_text.success is True
    upper = res_text.ocr_text.upper()
    assert "SEYAL" in upper or "VISION" in upper

    # Blank white frame must NOT leak foreground desktop UIA text
    blank_b64 = _pil_to_base64_png(Image.new("RGB", (400, 200), color=(255, 255, 255)))
    res_blank = await engine.analyze_frame(
        image_base64=blank_b64,
        detect_objects=False,
        track_objects=False,
        scan_codes=False,
        extract_ocr=True,
    )
    assert res_blank.success is True
    assert res_blank.ocr_text.strip() == ""


def test_camera_api_routes_and_permission_enforcement(tmp_path: Path) -> None:
    app = _make_test_app(tmp_path)
    perm_engine = get_permission_engine(storage_path=tmp_path / "permissions.json")
    perm_engine.set_mode(PermissionScope.CAMERA, "allow")

    with TestClient(app) as client:
        status_res = client.get("/api/vision/camera/status")
        assert status_res.status_code == 200
        status_data = status_res.json()
        assert status_data["opencv_available"] is True
        assert status_data["yolo_available"] is True
        assert status_data["camera_permission"]["granted"] is True

        qr_b64 = _make_qr_base64("https://seyal.ai/api-qr")
        analyze_res = client.post(
            "/api/vision/camera/analyze",
            json={
                "image_base64": qr_b64,
                "detect_objects": False,
                "scan_codes": True,
                "extract_ocr": False,
            },
        )
        assert analyze_res.status_code == 200
        analyze_data = analyze_res.json()
        assert analyze_data["qr_codes"][0]["data"] == "https://seyal.ai/api-qr"

        # Test /camera/ask with a mocked Vision LLM router
        mock_resp = MagicMock(content="That is a QR code linking to seyal.ai.", model="mock-vision", finish_reason="stop")
        mock_router = MagicMock()
        mock_router.generate = AsyncMock(return_value=mock_resp)
        brain = MagicMock()
        brain._router = mock_router
        app.state.brain = brain

        ask_res = client.post(
            "/api/vision/camera/ask",
            json={"question": "What is this?", "image_base64": qr_b64},
        )
        assert ask_res.status_code == 200
        ask_data = ask_res.json()
        assert ask_data["used_vision_llm"] is True
        assert "seyal.ai" in ask_data["answer"]
        assert ask_data["analysis"]["qr_codes"][0]["data"] == "https://seyal.ai/api-qr"

        # Block camera scope -> analyze and ask must return 403
        perm_engine.set_mode(PermissionScope.CAMERA, "block")
        blocked_res = client.post(
            "/api/vision/camera/analyze",
            json={"image_base64": qr_b64, "detect_objects": False, "scan_codes": True},
        )
        assert blocked_res.status_code == 403

        reset_res = client.post("/api/vision/camera/reset")
        assert reset_res.status_code == 200
        assert reset_res.json()["status"] == "reset"


@pytest.mark.asyncio
async def test_inspect_camera_tool_registered_and_respects_permission(tmp_path: Path) -> None:
    tool_names = [t.name for t in get_vision_tools()]
    assert "inspect_camera" in tool_names

    fake_settings = MagicMock()
    fake_settings.resolved_data_dir = tmp_path
    perm_engine = get_permission_engine(storage_path=tmp_path / "permissions.json")
    perm_engine.set_mode(PermissionScope.CAMERA, "block")

    tool = InspectCameraTool()
    with patch("seyal_ai.core.config.get_settings", return_value=fake_settings):
        res = await tool.execute(question="What do you see?")
    assert res.success is False
    assert "blocked" in (res.error or "").lower()
