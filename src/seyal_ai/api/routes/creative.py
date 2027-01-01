"""
Seyal AI API — 3D Arc Reactor & Creative Studio Endpoints.

Provides REST endpoints for:
- Procedural 3D mesh generation & conversion (GLB/OBJ/STL)
- Blender Python (bpy) script studio
- Gemini native AI image generation & local quick editor
- Safe asset serving from Documents/Seyal_AI_Creative/
"""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from seyal_ai.creative.engine import MAX_UPLOAD_BYTES, get_creative_engine

router = APIRouter(prefix="/creative", tags=["3D & Creative Studio"])


class MeshGenerateRequest(BaseModel):
    preset: str = "arc_reactor"
    format: str = "glb"
    scale: float = Field(default=1.0, ge=0.2, le=5.0)
    detail: int = Field(default=32, ge=16, le=64)
    filename: str | None = None


class BlenderScriptRequest(BaseModel):
    prompt: str = ""
    preset: str = "arc_reactor"
    use_ai: bool = True
    execute_in_blender: bool = False
    filename: str | None = None


class ImageGenerateRequest(BaseModel):
    prompt: str
    style: str = "cyberpunk_hud"
    aspect_ratio: str = "1:1"
    filename: str | None = None


def _get_permission_engine(request: Request) -> Any:
    from seyal_ai.security.permissions import get_permission_engine

    settings = getattr(request.app.state, "settings", None)
    perm_storage = settings.resolved_data_dir / "permissions.json" if settings is not None else None
    return get_permission_engine(storage_path=perm_storage)


def _enforce_file_permission(request: Request, accessor: str = "Creative Studio") -> None:
    from seyal_ai.security.permissions import PermissionScope

    perm_engine = _get_permission_engine(request)
    status = perm_engine.get_scope_status(PermissionScope.FILE_ACCESS)
    if status is not None and (status.mode == "block" or not status.granted):
        raise HTTPException(
            status_code=403,
            detail="File Access permission is blocked in Settings -> Permissions.",
        )
    perm_engine.record_access(PermissionScope.FILE_ACCESS, accessor=accessor)


def _get_router(request: Request) -> Any | None:
    brain = getattr(request.app.state, "brain", None)
    return getattr(brain, "_router", None) if brain is not None else None


@router.get("/status")
async def get_creative_status(request: Request) -> dict[str, Any]:
    """Return 3D/Creative Studio library status, Blender availability, and recent assets."""
    from seyal_ai.security.permissions import PermissionScope

    info = await asyncio.to_thread(get_creative_engine().get_status)
    perm_engine = _get_permission_engine(request)
    perm_status = perm_engine.get_scope_status(PermissionScope.FILE_ACCESS)
    info["file_permission"] = {
        "mode": perm_status.mode if perm_status is not None else "allow",
        "granted": bool(perm_status.granted) if perm_status is not None else True,
    }
    return info


@router.post("/mesh/generate")
async def generate_mesh_endpoint(req: MeshGenerateRequest, request: Request) -> dict[str, Any]:
    """Generate a procedural 3D mesh (.glb/.obj/.stl) using trimesh."""
    _enforce_file_permission(request, accessor="Creative Studio 3D Mesh")
    res = await asyncio.to_thread(
        get_creative_engine().generate_3d_mesh,
        req.preset,
        output_format=req.format,
        scale=req.scale,
        detail=req.detail,
        filename=req.filename,
    )
    if not res.success:
        raise HTTPException(status_code=400, detail=res.error or "3D mesh generation failed.")
    payload = res.to_dict()
    payload["asset_url"] = f"/api/creative/assets/meshes/{res.filename}"
    return payload


@router.post("/mesh/convert")
async def convert_mesh_endpoint(
    request: Request,
    file: UploadFile = File(...),
    target_format: str = Form("glb"),
) -> dict[str, Any]:
    """Inspect and convert an uploaded 3D mesh (.glb/.obj/.stl)."""
    _enforce_file_permission(request, accessor="Creative Studio Mesh Convert")
    data = await file.read()
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=400, detail="Mesh file exceeds 25 MB limit.")
    res = await asyncio.to_thread(
        get_creative_engine().inspect_or_convert_mesh,
        data,
        file.filename or "mesh.glb",
        target_format,
    )
    if not res.success:
        raise HTTPException(status_code=400, detail=res.error or "Mesh conversion failed.")
    payload = res.to_dict()
    payload["asset_url"] = f"/api/creative/assets/meshes/{res.filename}"
    return payload


@router.post("/blender/script")
async def blender_script_endpoint(req: BlenderScriptRequest, request: Request) -> dict[str, Any]:
    """Generate a syntax-validated Blender Python (bpy) script and optionally run it."""
    _enforce_file_permission(request, accessor="Creative Studio Blender")
    res = await get_creative_engine().generate_blender_script(
        req.prompt,
        preset=req.preset,
        use_ai=req.use_ai,
        execute_in_blender=req.execute_in_blender,
        filename=req.filename,
        router=_get_router(request),
    )
    if not res.success:
        raise HTTPException(status_code=400, detail=res.error or "Blender script generation failed.")
    payload = res.to_dict()
    payload["asset_url"] = f"/api/creative/assets/blender/{res.filename}"
    return payload


@router.post("/image/generate")
async def generate_image_endpoint(req: ImageGenerateRequest, request: Request) -> dict[str, Any]:
    """Generate an AI image via Gemini native image models."""
    _enforce_file_permission(request, accessor="Creative Studio Image Gen")
    res = await get_creative_engine().generate_image(
        req.prompt,
        style=req.style,
        aspect_ratio=req.aspect_ratio,
        filename=req.filename,
    )
    if not res.success:
        raise HTTPException(status_code=502, detail=res.error or "AI image generation failed.")
    payload = res.to_dict()
    payload["asset_url"] = f"/api/creative/assets/images/{res.filename}"
    return payload


@router.post("/image/edit")
async def edit_image_endpoint(
    request: Request,
    file: UploadFile = File(...),
    filter_mode: str = Form("none"),
    output_format: str = Form("png"),
) -> dict[str, Any]:
    """Apply fast local edits (2x upscale, sharpen, cyber cyan, grayscale, format convert)."""
    _enforce_file_permission(request, accessor="Creative Studio Image Edit")
    data = await file.read()
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=400, detail="Image exceeds 25 MB limit.")
    res = await asyncio.to_thread(
        get_creative_engine().edit_image,
        data,
        file.filename or "image.png",
        filter_mode=filter_mode,
        output_format=output_format,
    )
    if not res.success:
        raise HTTPException(status_code=400, detail=res.error or "Image edit failed.")
    payload = res.to_dict()
    payload["asset_url"] = f"/api/creative/assets/images/{res.filename}"
    return payload


@router.get("/assets/{category}/{filename}")
async def download_creative_asset(category: str, filename: str, request: Request) -> FileResponse:
    """Safely serve a generated 3D mesh, image, or Blender script."""
    _enforce_file_permission(request, accessor="Creative Studio Asset Download")
    try:
        path = get_creative_engine().resolve_asset_path(category, filename)
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    except FileNotFoundError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    return FileResponse(path=str(path), filename=path.name)
