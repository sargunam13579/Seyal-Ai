"""
Seyal AI 3D & Creative Studio Tools for Voice & Autonomous Agent Execution.
"""

from __future__ import annotations

import asyncio
from typing import Any

from seyal_ai.creative.engine import VALID_MESH_PRESETS, CreativeStudioEngine, get_creative_engine
from seyal_ai.tools.base import BaseTool, RiskLevel, TargetDevice, ToolResult


def _check_file_permission(accessor: str) -> str | None:
    from seyal_ai.core.config import get_settings
    from seyal_ai.security.permissions import PermissionScope, get_permission_engine

    perm_storage = get_settings().resolved_data_dir / "permissions.json"
    perm_engine = get_permission_engine(storage_path=perm_storage)
    status = perm_engine.get_scope_status(PermissionScope.FILE_ACCESS)
    if status is not None and (status.mode == "block" or not status.granted):
        return "File Access permission is blocked in Settings -> Permissions."
    perm_engine.record_access(PermissionScope.FILE_ACCESS, accessor=accessor)
    return None


class Generate3DModelTool(BaseTool):
    """Generate a procedural 3D model (.glb, .obj, .stl) saved locally."""

    def __init__(self, engine: CreativeStudioEngine | None = None) -> None:
        self._engine = engine

    def _get_engine(self) -> CreativeStudioEngine:
        return self._engine or get_creative_engine()

    @property
    def name(self) -> str:
        return "generate_3d_model"

    @property
    def description(self) -> str:
        return (
            "Generate a procedural 3D model (.glb, .obj, or .stl) such as an Arc Reactor, "
            "Cyber Drone, Hologram Crystal, Mech Cube, Geodesic Sphere, or Torus Knot."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "preset": {
                    "type": "string",
                    "enum": list(VALID_MESH_PRESETS),
                    "description": "3D preset geometry to generate.",
                },
                "format": {
                    "type": "string",
                    "enum": ["glb", "obj", "stl"],
                    "description": "Output 3D format (default: glb).",
                },
                "scale": {"type": "number", "description": "Scale multiplier (0.2 to 5.0)."},
            },
            "required": ["preset"],
        }

    @property
    def category(self) -> str:
        return "creative"

    @property
    def risk_level(self) -> RiskLevel:
        return RiskLevel.MEDIUM

    @property
    def target_device(self) -> TargetDevice:
        return TargetDevice.LAPTOP

    async def execute(
        self, preset: str = "arc_reactor", format: str = "glb", scale: float = 1.0, **kwargs: Any
    ) -> ToolResult:
        denied = _check_file_permission("Generate3DModelTool")
        if denied:
            return ToolResult.fail(denied)
        res = await asyncio.to_thread(
            self._get_engine().generate_3d_mesh, preset, output_format=format, scale=scale
        )
        if not res.success:
            return ToolResult.fail(res.error or "3D mesh generation failed.")
        return ToolResult.ok(
            f"{res.summary} Saved to {res.file_path}",
            filename=res.filename,
            file_path=res.file_path,
            vertices_count=res.vertices_count,
            faces_count=res.faces_count,
        )


class GenerateImageTool(BaseTool):
    """Generate an AI image using Gemini native image models."""

    def __init__(self, engine: CreativeStudioEngine | None = None) -> None:
        self._engine = engine

    def _get_engine(self) -> CreativeStudioEngine:
        return self._engine or get_creative_engine()

    @property
    def name(self) -> str:
        return "generate_ai_image"

    @property
    def description(self) -> str:
        return "Generate an AI image from a text prompt using Gemini native image generation."

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "prompt": {"type": "string", "description": "Description of the image to generate."},
                "style": {
                    "type": "string",
                    "enum": ["cyberpunk_hud", "photorealistic", "3d_render", "anime", "minimal_logo"],
                },
                "aspect_ratio": {"type": "string", "enum": ["1:1", "16:9", "9:16"]},
            },
            "required": ["prompt"],
        }

    @property
    def category(self) -> str:
        return "creative"

    @property
    def risk_level(self) -> RiskLevel:
        return RiskLevel.MEDIUM

    @property
    def target_device(self) -> TargetDevice:
        return TargetDevice.LAPTOP

    async def execute(
        self,
        prompt: str = "",
        style: str = "cyberpunk_hud",
        aspect_ratio: str = "1:1",
        **kwargs: Any,
    ) -> ToolResult:
        denied = _check_file_permission("GenerateImageTool")
        if denied:
            return ToolResult.fail(denied)
        res = await self._get_engine().generate_image(
            prompt, style=style, aspect_ratio=aspect_ratio
        )
        if not res.success:
            return ToolResult.fail(res.error or "Image generation failed.")
        return ToolResult.ok(
            f"Generated image '{res.filename}' ({res.width}x{res.height}) via {res.model_used}. Saved to {res.file_path}",
            filename=res.filename,
            file_path=res.file_path,
            model_used=res.model_used,
        )


class GenerateBlenderScriptTool(BaseTool):
    """Generate a runnable Blender Python (bpy) script."""

    def __init__(self, engine: CreativeStudioEngine | None = None) -> None:
        self._engine = engine

    def _get_engine(self) -> CreativeStudioEngine:
        return self._engine or get_creative_engine()

    @property
    def name(self) -> str:
        return "generate_blender_script"

    @property
    def description(self) -> str:
        return "Generate a syntax-validated Blender Python (bpy) script for 3D scene creation."

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "prompt": {"type": "string", "description": "Description of the Blender scene."},
                "preset": {"type": "string", "description": "Fallback preset name."},
            },
            "required": [],
        }

    @property
    def category(self) -> str:
        return "creative"

    @property
    def risk_level(self) -> RiskLevel:
        return RiskLevel.MEDIUM

    @property
    def target_device(self) -> TargetDevice:
        return TargetDevice.LAPTOP

    async def execute(
        self, prompt: str = "", preset: str = "arc_reactor", **kwargs: Any
    ) -> ToolResult:
        denied = _check_file_permission("GenerateBlenderScriptTool")
        if denied:
            return ToolResult.fail(denied)
        res = await self._get_engine().generate_blender_script(
            prompt, preset=preset, use_ai=False
        )
        if not res.success:
            return ToolResult.fail(res.error or "Blender script generation failed.")
        return ToolResult.ok(
            f"Saved Blender Python script '{res.filename}' to {res.file_path}",
            filename=res.filename,
            file_path=res.file_path,
        )


def get_creative_tools() -> list[BaseTool]:
    """Return all 3D & Creative Studio tools."""
    return [
        Generate3DModelTool(),
        GenerateImageTool(),
        GenerateBlenderScriptTool(),
    ]
