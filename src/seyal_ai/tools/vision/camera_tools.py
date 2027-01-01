"""
Seyal AI Camera Vision Tool for Voice & Autonomous Agent Execution.

Allows voice commands like "Camera-la enna irukku?", "Scan this QR code",
or "Read the text in front of the camera" to inspect the laptop webcam.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from seyal_ai.tools.base import BaseTool, RiskLevel, TargetDevice, ToolResult
from seyal_ai.utils.logging import get_logger
from seyal_ai.vision.camera import CameraVisionEngine, get_camera_vision_engine

log = get_logger("tools.vision.camera")


class InspectCameraTool(BaseTool):
    """Capture a frame from the laptop webcam to detect objects, scan QR/barcodes, or read text."""

    def __init__(self, engine: CameraVisionEngine | None = None) -> None:
        self._engine = engine

    def _get_engine(self) -> CameraVisionEngine:
        return self._engine or get_camera_vision_engine()

    @property
    def name(self) -> str:
        return "inspect_camera"

    @property
    def description(self) -> str:
        return (
            "Capture a live image from the laptop webcam to detect objects, "
            "scan QR codes or barcodes, read visible text via OCR, or answer "
            "questions about what is in front of the camera (Google Lens style)."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "question": {
                    "type": "string",
                    "description": "Optional question about what is in front of the camera.",
                },
                "scan_codes": {
                    "type": "boolean",
                    "description": "Whether to scan QR codes and barcodes (default: true).",
                },
                "extract_ocr": {
                    "type": "boolean",
                    "description": "Whether to extract visible text via OCR (default: true).",
                },
                "camera_index": {
                    "type": "integer",
                    "description": "Local webcam device index (default: 0).",
                },
            },
            "required": [],
        }

    @property
    def category(self) -> str:
        return "vision"

    @property
    def risk_level(self) -> RiskLevel:
        return RiskLevel.MEDIUM

    @property
    def target_device(self) -> TargetDevice:
        return TargetDevice.LAPTOP

    async def execute(
        self,
        question: str = "",
        scan_codes: bool = True,
        extract_ocr: bool = True,
        camera_index: int = 0,
        **kwargs: Any,
    ) -> ToolResult:
        from seyal_ai.core.config import get_settings
        from seyal_ai.security.permissions import PermissionScope, get_permission_engine

        perm_storage = get_settings().resolved_data_dir / "permissions.json"
        perm_engine = get_permission_engine(storage_path=perm_storage)
        cam_status = perm_engine.get_scope_status(PermissionScope.CAMERA)
        if cam_status is not None and (cam_status.mode == "block" or not cam_status.granted):
            return ToolResult.fail("Camera permission is blocked in Settings -> Permissions.")

        perm_engine.record_access(PermissionScope.CAMERA, accessor="InspectCameraTool")

        result = await self._get_engine().analyze_frame(
            capture_local=True,
            camera_index=camera_index,
            detect_objects=True,
            track_objects=False,
            scan_codes=scan_codes,
            extract_ocr=extract_ocr,
        )
        if not result.success:
            return ToolResult.fail(result.error or "Camera capture failed.")

        parts: list[str] = []
        if result.objects:
            counts = Counter(obj.label for obj in result.objects)
            obj_desc = ", ".join(
                f"{cnt} {label}" if cnt > 1 else label for label, cnt in counts.most_common(10)
            )
            parts.append(f"Objects detected: {obj_desc}.")
        else:
            parts.append("No objects clearly detected.")

        if result.qr_codes:
            parts.append(f"QR codes: {', '.join(c.data for c in result.qr_codes[:5])}.")
        if result.barcodes:
            parts.append(
                f"Barcodes: {', '.join(f'{b.code_type}: {b.data}' for b in result.barcodes[:5])}."
            )
        if result.ocr_text:
            snippet = " ".join(result.ocr_text.split())[:250]
            parts.append(f'Visible text: "{snippet}"')

        if question.strip():
            parts.append(f'Question asked: "{question.strip()}"')

        return ToolResult.ok(
            " ".join(parts),
            objects=[o.to_dict() for o in result.objects],
            qr_codes=[c.to_dict() for c in result.qr_codes],
            barcodes=[b.to_dict() for b in result.barcodes],
            ocr_text=result.ocr_text,
            inference_ms=result.inference_ms,
        )
