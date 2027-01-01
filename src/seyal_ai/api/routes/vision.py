"""
Seyal AI API — Vision & Screen Understanding Endpoints.

Provides REST endpoints for:
- Screen scene description
- UI element location
- Click & UI automation
- Privacy settings and capture audit logs
"""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from seyal_ai.vision.analyzer import ScreenAnalyzer
from seyal_ai.vision.camera import get_camera_vision_engine
from seyal_ai.vision.privacy import ScreenPermissionMode

router = APIRouter(prefix="/vision", tags=["Vision & Screen"])

# Global shared vision analyzer instance
_analyzer = ScreenAnalyzer()


class LocateRequest(BaseModel):
    element_name: str
    element_type: str | None = None


class ClickRequest(BaseModel):
    element_name: str | None = None
    x: int | None = None
    y: int | None = None
    double_click: bool = False


class PrivacyUpdateRequest(BaseModel):
    mode: str | None = None
    add_sensitive_pattern: str | None = None
    remove_sensitive_pattern: str | None = None


class CameraAnalyzeRequest(BaseModel):
    image_base64: str | None = None
    capture_local: bool = False
    camera_index: int = Field(default=0, ge=0, le=10)
    detect_objects: bool = True
    track_objects: bool = True
    scan_codes: bool = True
    extract_ocr: bool = False
    confidence: float = Field(default=0.35, ge=0.05, le=0.95)


class CameraAskRequest(BaseModel):
    question: str = "What do you see in front of the camera?"
    image_base64: str | None = None
    capture_local: bool = False
    camera_index: int = Field(default=0, ge=0, le=10)


def _get_permission_engine(request: Request) -> Any:
    from seyal_ai.security.permissions import get_permission_engine

    settings = getattr(request.app.state, "settings", None)
    perm_storage = settings.resolved_data_dir / "permissions.json" if settings is not None else None
    return get_permission_engine(storage_path=perm_storage)


def _enforce_camera_permission(request: Request, accessor: str = "Camera Vision Studio") -> None:
    from seyal_ai.security.permissions import PermissionScope

    perm_engine = _get_permission_engine(request)
    status = perm_engine.get_scope_status(PermissionScope.CAMERA)
    if status is not None and (status.mode == "block" or not status.granted):
        raise HTTPException(
            status_code=403,
            detail="Camera permission is blocked in Settings -> Permissions.",
        )
    perm_engine.record_access(PermissionScope.CAMERA, accessor=accessor)


@router.get("/screen/describe")
async def describe_screen(crop_to_active_window: bool = Query(default=False)) -> dict[str, Any]:
    """Capture and return comprehensive natural language description of screen."""
    report = await _analyzer.analyze_screen(
        crop_to_active_window=crop_to_active_window, source="api"
    )
    return {
        "description": report.description,
        "app_name": report.app_name,
        "window_title": report.window_title,
        "buttons": report.buttons,
        "input_fields": report.input_fields,
        "menus": report.menus,
        "ocr_text_preview": report.ocr_text_preview,
        "elements_count": len(report.elements),
        "timestamp": report.timestamp,
    }


@router.post("/screen/locate")
async def locate_element(req: LocateRequest) -> dict[str, Any]:
    """Locate a UI element on screen by name/label."""
    element, explanation = _analyzer.locate_element(req.element_name, element_type=req.element_type)
    if not element:
        raise HTTPException(status_code=404, detail=explanation)

    cx, cy = element.center
    return {
        "found": True,
        "explanation": explanation,
        "name": element.name,
        "type": element.element_type.value,
        "x": element.x,
        "y": element.y,
        "cx": cx,
        "cy": cy,
        "width": element.width,
        "height": element.height,
        "relative_position": element.relative_position,
    }


@router.post("/screen/click")
async def click_element(req: ClickRequest) -> dict[str, Any]:
    """Click on a UI element or screen coordinates."""
    from seyal_ai.tools.vision.screen_tools import ClickElementTool

    tool = ClickElementTool(analyzer=_analyzer)

    res = await tool.execute(
        element_name=req.element_name,
        x=req.x,
        y=req.y,
        double_click=req.double_click,
    )
    if not res.success:
        raise HTTPException(status_code=400, detail=res.error or res.output)

    return {
        "success": True,
        "output": res.output,
        "data": res.data,
    }


@router.get("/screen/privacy")
async def get_privacy_settings() -> dict[str, Any]:
    """Get current screen privacy settings and sensitive application filter."""
    return {
        "mode": _analyzer.privacy.mode.value,
        "sensitive_patterns": _analyzer.privacy.sensitive_patterns,
    }


@router.post("/screen/privacy")
async def update_privacy_settings(req: PrivacyUpdateRequest) -> dict[str, Any]:
    """Update screen privacy settings."""
    if req.mode:
        try:
            _analyzer.privacy.mode = ScreenPermissionMode(req.mode)
        except ValueError as err:
            raise HTTPException(status_code=400, detail=f"Invalid mode: {req.mode}") from err

    if req.add_sensitive_pattern:
        _analyzer.privacy.add_sensitive_pattern(req.add_sensitive_pattern)

    if req.remove_sensitive_pattern:
        _analyzer.privacy.remove_sensitive_pattern(req.remove_sensitive_pattern)

    return {
        "status": "updated",
        "mode": _analyzer.privacy.mode.value,
        "sensitive_patterns": _analyzer.privacy.sensitive_patterns,
    }


@router.get("/screen/logs")
async def get_screen_logs(limit: int = Query(default=50, ge=1, le=200)) -> list[dict[str, Any]]:
    """Retrieve audit logs of screen capture and analysis events."""
    logs = _analyzer.privacy.get_audit_logs(limit=limit)
    return [
        {
            "log_id": item.log_id,
            "timestamp": item.timestamp,
            "request_source": item.request_source,
            "window_title": item.window_title,
            "is_sensitive": item.is_sensitive,
            "allowed": item.allowed,
            "reason": item.reason,
            "image_hash": item.image_hash,
            "elements_detected": item.elements_detected,
            "duration_ms": item.duration_ms,
        }
        for item in logs
    ]


# ---------------------------------------------------------------------------
# Camera Vision Studio (Seyal AI Live Camera)
# ---------------------------------------------------------------------------


@router.get("/camera/status")
async def get_camera_status(request: Request) -> dict[str, Any]:
    """Return Camera Vision Studio capability status and camera permission state."""
    from seyal_ai.security.permissions import PermissionScope

    engine = get_camera_vision_engine()
    info = await asyncio.to_thread(engine.get_status)

    perm_engine = _get_permission_engine(request)
    cam_status = perm_engine.get_scope_status(PermissionScope.CAMERA)
    info["camera_permission"] = {
        "mode": cam_status.mode if cam_status is not None else "allow",
        "granted": bool(cam_status.granted) if cam_status is not None else True,
    }
    return info


@router.post("/camera/analyze")
async def analyze_camera_frame(req: CameraAnalyzeRequest, request: Request) -> dict[str, Any]:
    """Detect & track objects, scan QR/barcodes, and optionally run OCR on a camera frame."""
    _enforce_camera_permission(request, accessor="Camera Vision Studio")
    engine = get_camera_vision_engine()
    result = await engine.analyze_frame(
        image_base64=req.image_base64,
        capture_local=req.capture_local,
        camera_index=req.camera_index,
        detect_objects=req.detect_objects,
        track_objects=req.track_objects,
        scan_codes=req.scan_codes,
        extract_ocr=req.extract_ocr,
        confidence=req.confidence,
    )
    if not result.success:
        raise HTTPException(status_code=400, detail=result.error or "Camera analysis failed.")
    return result.to_dict()


@router.post("/camera/ask")
async def ask_camera_vision(req: CameraAskRequest, request: Request) -> dict[str, Any]:
    """Google-Lens style multimodal question answering over the current camera frame."""
    _enforce_camera_permission(request, accessor="Camera Vision Studio")
    engine = get_camera_vision_engine()
    brain = getattr(request.app.state, "brain", None)
    router_obj = getattr(brain, "_router", None) if brain is not None else None
    result = await engine.ask_about_frame(
        question=req.question,
        image_base64=req.image_base64,
        capture_local=req.capture_local,
        camera_index=req.camera_index,
        router=router_obj,
    )
    if not result.get("success"):
        raise HTTPException(status_code=400, detail=result.get("error") or "Camera Q&A failed.")
    return result


@router.post("/camera/reset")
async def reset_camera_tracker() -> dict[str, Any]:
    """Reset active ByteTrack / IoU object tracking state."""
    get_camera_vision_engine().reset_tracker()
    return {"status": "reset"}
