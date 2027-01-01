"""
Seyal AI API — Android ADB Phone Control Endpoints.

All mutating and capture endpoints enforce PermissionScope.DEVICE_CONTROL.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from seyal_ai.devices.android_adb import get_android_adb_controller

router = APIRouter(prefix="/android", tags=["Android ADB Phone Control"])


class ConnectWifiRequest(BaseModel):
    host: str
    port: int = Field(default=5555, ge=1, le=65535)


class DisconnectRequest(BaseModel):
    target: str | None = None


class TcpipRequest(BaseModel):
    serial: str | None = None
    port: int = Field(default=5555, ge=1, le=65535)


class TapRequest(BaseModel):
    x: int = Field(ge=0, le=10000)
    y: int = Field(ge=0, le=10000)
    serial: str | None = None


class SwipeRequest(BaseModel):
    x1: int = Field(ge=0, le=10000)
    y1: int = Field(ge=0, le=10000)
    x2: int = Field(ge=0, le=10000)
    y2: int = Field(ge=0, le=10000)
    duration_ms: int = Field(default=300, ge=50, le=5000)
    serial: str | None = None


class TextInputRequest(BaseModel):
    text: str
    press_enter: bool = False
    serial: str | None = None


class KeyRequest(BaseModel):
    key: str
    serial: str | None = None


class LaunchAppRequest(BaseModel):
    app: str
    serial: str | None = None


class OpenUrlRequest(BaseModel):
    url: str
    serial: str | None = None


class PushFileRequest(BaseModel):
    local_path: str
    remote_dir: str = "/sdcard/Download/"
    serial: str | None = None


class PullFileRequest(BaseModel):
    remote_path: str
    serial: str | None = None


def _get_permission_engine(request: Request) -> Any:
    from seyal_ai.security.permissions import get_permission_engine

    settings = getattr(request.app.state, "settings", None)
    perm_storage = settings.resolved_data_dir / "permissions.json" if settings is not None else None
    return get_permission_engine(storage_path=perm_storage)


def _enforce_device_permission(request: Request, accessor: str = "Android ADB Control") -> None:
    from seyal_ai.security.permissions import PermissionScope

    perm_engine = _get_permission_engine(request)
    status = perm_engine.get_scope_status(PermissionScope.DEVICE_CONTROL)
    if status is not None and (status.mode == "block" or not status.granted):
        raise HTTPException(
            status_code=403,
            detail="Device Control permission is blocked in Settings -> Permissions.",
        )
    perm_engine.record_access(PermissionScope.DEVICE_CONTROL, accessor=accessor)


@router.get("/status")
async def get_android_status(request: Request) -> dict[str, Any]:
    """Return ADB installation status, connected devices, and device_control permission."""
    from seyal_ai.security.permissions import PermissionScope

    info = await get_android_adb_controller().get_status()
    perm_engine = _get_permission_engine(request)
    perm_status = perm_engine.get_scope_status(PermissionScope.DEVICE_CONTROL)
    info["device_permission"] = {
        "mode": perm_status.mode if perm_status is not None else "allow",
        "granted": bool(perm_status.granted) if perm_status is not None else True,
    }
    return info


@router.post("/connect")
async def connect_wifi(req: ConnectWifiRequest, request: Request) -> dict[str, Any]:
    _enforce_device_permission(request, accessor="Android Wi-Fi Connect")
    try:
        return await get_android_adb_controller().connect_wifi(req.host, req.port)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/disconnect")
async def disconnect_wifi(req: DisconnectRequest, request: Request) -> dict[str, Any]:
    _enforce_device_permission(request, accessor="Android Disconnect")
    try:
        return await get_android_adb_controller().disconnect_wifi(req.target)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/tcpip")
async def enable_tcpip(req: TcpipRequest, request: Request) -> dict[str, Any]:
    _enforce_device_permission(request, accessor="Android Enable TCP/IP")
    try:
        return await get_android_adb_controller().enable_tcpip(req.serial, req.port)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/telemetry")
async def get_telemetry(
    request: Request,
    serial: str | None = Query(default=None),
) -> dict[str, Any]:
    _enforce_device_permission(request, accessor="Android Telemetry")
    try:
        return await get_android_adb_controller().get_telemetry(serial)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/screenshot")
async def get_screenshot(
    request: Request,
    serial: str | None = Query(default=None),
) -> dict[str, Any]:
    _enforce_device_permission(request, accessor="Android Screenshot")
    try:
        return await get_android_adb_controller().capture_screen_base64(serial)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/apps")
async def list_apps(
    request: Request,
    serial: str | None = Query(default=None),
    third_party_only: bool = Query(default=True),
) -> dict[str, Any]:
    _enforce_device_permission(request, accessor="Android List Apps")
    try:
        pkgs = await get_android_adb_controller().list_packages(serial, third_party_only)
        return {"count": len(pkgs), "packages": pkgs}
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/tap")
async def tap_screen(req: TapRequest, request: Request) -> dict[str, Any]:
    _enforce_device_permission(request, accessor="Android Tap")
    try:
        return await get_android_adb_controller().tap(req.x, req.y, req.serial)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/swipe")
async def swipe_screen(req: SwipeRequest, request: Request) -> dict[str, Any]:
    _enforce_device_permission(request, accessor="Android Swipe")
    try:
        return await get_android_adb_controller().swipe(
            req.x1, req.y1, req.x2, req.y2, req.duration_ms, req.serial
        )
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/text")
async def input_text(req: TextInputRequest, request: Request) -> dict[str, Any]:
    _enforce_device_permission(request, accessor="Android Text")
    try:
        return await get_android_adb_controller().input_text(req.text, req.press_enter, req.serial)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/key")
async def press_key(req: KeyRequest, request: Request) -> dict[str, Any]:
    _enforce_device_permission(request, accessor="Android Key")
    try:
        return await get_android_adb_controller().press_key(req.key, req.serial)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/app/launch")
async def launch_app(req: LaunchAppRequest, request: Request) -> dict[str, Any]:
    _enforce_device_permission(request, accessor="Android Launch App")
    try:
        return await get_android_adb_controller().launch_app(req.app, req.serial)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/open-url")
async def open_url(req: OpenUrlRequest, request: Request) -> dict[str, Any]:
    _enforce_device_permission(request, accessor="Android Open URL")
    try:
        return await get_android_adb_controller().open_url(req.url, req.serial)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/push")
async def push_file(req: PushFileRequest, request: Request) -> dict[str, Any]:
    _enforce_device_permission(request, accessor="Android Push File")
    try:
        return await get_android_adb_controller().push_file(
            req.local_path, req.remote_dir, req.serial
        )
    except (ValueError, FileNotFoundError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/pull")
async def pull_file(req: PullFileRequest, request: Request) -> dict[str, Any]:
    _enforce_device_permission(request, accessor="Android Pull File")
    try:
        return await get_android_adb_controller().pull_file(req.remote_path, req.serial)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
