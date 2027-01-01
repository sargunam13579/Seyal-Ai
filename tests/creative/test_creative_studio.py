"""
End-to-end tests for Module 5 — 3D Arc Reactor HUD & Creative Studio.

Verifies:
- Real trimesh procedural 3D generation (GLB, OBJ, STL) & reload verification
- Real GLB -> STL mesh conversion & inspection
- Real Blender bpy Python script generation + syntax compile check
- Real PIL/NumPy image editing (2x upscale, cyber_cyan, webp)
- FastAPI /api/creative/* routes, asset download, path traversal block (400),
  and PermissionScope.FILE_ACCESS 403 block
- Tool registration: generate_3d_model, generate_ai_image, generate_blender_script
"""

from __future__ import annotations

import io
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import trimesh
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from seyal_ai.api.routes import creative as creative_routes
from seyal_ai.creative.engine import CreativeStudioEngine
from seyal_ai.security.permissions import PermissionScope, get_permission_engine
from seyal_ai.tools.system import get_laptop_tools


def test_real_3d_mesh_generation_and_conversion(tmp_path: Path) -> None:
    engine = CreativeStudioEngine(output_dir=tmp_path)

    for preset, fmt in (("arc_reactor", "glb"), ("cyber_drone", "obj"), ("hologram_crystal", "stl")):
        res = engine.generate_3d_mesh(preset, output_format=fmt, scale=1.2, detail=24)
        assert res.success is True, res.error
        out_file = Path(res.file_path)
        assert out_file.is_file() and out_file.stat().st_size > 200
        assert res.vertices_count > 20
        assert res.faces_count > 20

        reloaded = trimesh.load(str(out_file), force="mesh")
        assert len(reloaded.vertices) > 0

    # Convert GLB -> STL
    glb_files = list((tmp_path / "meshes").glob("*.glb"))
    assert glb_files
    conv = engine.inspect_or_convert_mesh(glb_files[0].read_bytes(), glb_files[0].name, "stl")
    assert conv.success is True and conv.format == "stl"
    assert Path(conv.file_path).is_file()


@pytest.mark.asyncio
async def test_blender_script_syntax_and_image_editor(tmp_path: Path) -> None:
    engine = CreativeStudioEngine(output_dir=tmp_path)

    bpy_res = await engine.generate_blender_script(
        "Create an Arc Reactor", preset="arc_reactor", use_ai=False, execute_in_blender=False
    )
    assert bpy_res.success is True
    assert "import bpy" in bpy_res.script_code
    compile(bpy_res.script_code, "<test_bpy>", "exec")
    assert Path(bpy_res.file_path).is_file()

    # PIL Image editor: 2x upscale & cyber_cyan
    buf = io.BytesIO()
    Image.new("RGB", (64, 48), (120, 140, 160)).save(buf, format="PNG")
    up_res = engine.edit_image(buf.getvalue(), "sample.png", filter_mode="upscale_2x", output_format="png")
    assert up_res.success is True
    assert up_res.width == 128 and up_res.height == 96

    cyan_res = engine.edit_image(buf.getvalue(), "sample.png", filter_mode="cyber_cyan", output_format="webp")
    assert cyan_res.success is True
    assert cyan_res.mime == "image/webp"
    assert Path(cyan_res.file_path).is_file()


def test_creative_api_routes_traversal_and_permissions(tmp_path: Path) -> None:
    engine = CreativeStudioEngine(output_dir=tmp_path / "assets")
    app = FastAPI()
    settings = MagicMock()
    settings.resolved_data_dir = tmp_path
    app.state.settings = settings
    app.include_router(creative_routes.router, prefix="/api")

    perm_engine = get_permission_engine(storage_path=tmp_path / "permissions.json")
    perm_engine.set_mode(PermissionScope.FILE_ACCESS, "allow")

    with patch.object(creative_routes, "get_creative_engine", return_value=engine), TestClient(app) as client:
        st = client.get("/api/creative/status")
        assert st.status_code == 200
        assert st.json()["trimesh_available"] is True

        gen = client.post(
            "/api/creative/mesh/generate",
            json={"preset": "arc_reactor", "format": "glb", "scale": 1.0, "detail": 20},
        )
        assert gen.status_code == 200
        fname = gen.json()["filename"]

        dl = client.get(f"/api/creative/assets/meshes/{fname}")
        assert dl.status_code == 200
        assert len(dl.content) > 500

        # Invalid category & traversal blocked
        bad_cat = client.get("/api/creative/assets/secret/file.txt")
        assert bad_cat.status_code == 400
        bad_trav = client.get("/api/creative/assets/meshes/..%5Cpermissions.json")
        assert bad_trav.status_code in (400, 404)

        # Block FILE_ACCESS -> 403
        perm_engine.set_mode(PermissionScope.FILE_ACCESS, "block")
        blocked = client.post(
            "/api/creative/mesh/generate",
            json={"preset": "arc_reactor", "format": "stl"},
        )
        assert blocked.status_code == 403


def test_creative_tools_registered_in_laptop_tools() -> None:
    names = {t.name for t in get_laptop_tools()}
    assert {"generate_3d_model", "generate_ai_image", "generate_blender_script"}.issubset(names)
