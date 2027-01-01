"""
Seyal AI Visual Grounding & Set-of-Marks (SoM) Engine.

Translates visual cues, bounding boxes, UI trees, and coordinates
into actionable targets for the Multimodal LLM.
"""

from __future__ import annotations

import asyncio
import os
import re
import tempfile
import time
from typing import Any

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from seyal_ai.agents.computer_use.control_config import (
    get_active_computer_control_config,
)
from seyal_ai.agents.computer_use.masking import (
    REDACTED_SECRET_PLACEHOLDER,
    SensitiveUIMasker,
)
from seyal_ai.agents.computer_use.protocol import Coordinate, ScreenObservation
from seyal_ai.utils.logging import get_logger
from seyal_ai.vision.capture import ScreenCaptureController
from seyal_ai.vision.ocr import ScreenOCR
from seyal_ai.vision.privacy import DEFAULT_SENSITIVE_APP_PATTERNS
from seyal_ai.vision.ui_detector import UIElementDetector

log = get_logger("agents.computer_use.grounding")

_SENSITIVE_FIELD_RE = re.compile(
    r"(?i)\b(?:password|passcode|otp|one[- ]time|cvv|cvc|pin\b|secret|api[_ -]?key|token|credit\s*card|card\s*number|ssn|bank\s*account)\b"
)


class VisualGroundingEngine:
    """Provides visual grounding, element tagging, and coordinate translation."""

    def __init__(
        self,
        capture: ScreenCaptureController | None = None,
        detector: UIElementDetector | None = None,
        ocr: ScreenOCR | None = None,
    ) -> None:
        self._capture = capture or ScreenCaptureController()
        self._detector = detector or UIElementDetector()
        self._ocr = ocr or ScreenOCR()
        self._masker = SensitiveUIMasker()

    def _sync_privacy_blacklist(self, blacklisted_apps: list[str] | None = None) -> None:
        """Keep ScreenPrivacyManager sensitive patterns aligned with user's blacklistedApps."""
        privacy = getattr(self._capture, "privacy", None)
        if privacy is None or not hasattr(privacy, "sensitive_patterns"):
            return
        apps = blacklisted_apps if blacklisted_apps is not None else get_active_computer_control_config().get("blacklistedApps", [])
        combined: list[str] = []
        seen: set[str] = set()
        for pat in [*DEFAULT_SENSITIVE_APP_PATTERNS, *(apps or [])]:
            clean = str(pat or "").strip().lower()
            if clean and clean not in seen:
                seen.add(clean)
                combined.append(clean)
        privacy.sensitive_patterns = combined

    def apply_control_config(self, config: dict[str, Any]) -> None:
        """Sync runtime computer_control settings into grounding/privacy controller."""
        self._sync_privacy_blacklist(config.get("blacklistedApps", []))

    def _is_sensitive_element(self, item: dict[str, Any]) -> bool:
        name = str(item.get("name") or "")
        el_type = str(item.get("type") or "")
        if self._masker.is_sensitive_control(el_type, name):
            return True
        return bool(_SENSITIVE_FIELD_RE.search(name) or _SENSITIVE_FIELD_RE.search(el_type))

    async def _blur_sensitive_regions(
        self,
        image_path: str,
        boxes: list[tuple[int, int, int, int]],
        blur_entire_frame: bool = False,
    ) -> str:
        """Apply Gaussian blur to sensitive UI boxes (or entire frame for sensitive windows)."""
        def _apply_blur() -> str:
            with Image.open(image_path) as img:
                sanitized = img.convert("RGB")
                if blur_entire_frame:
                    sanitized = sanitized.filter(ImageFilter.GaussianBlur(radius=22))
                else:
                    for x, y, w, h in boxes:
                        if w <= 0 or h <= 0:
                            continue
                        left = max(0, int(x))
                        top = max(0, int(y))
                        right = min(sanitized.width, int(x + w))
                        bottom = min(sanitized.height, int(y + h))
                        if right > left and bottom > top:
                            region = sanitized.crop((left, top, right, bottom))
                            blurred = region.filter(ImageFilter.GaussianBlur(radius=16))
                            sanitized.paste(blurred, (left, top, right, bottom))
                tmp_dir = tempfile.gettempdir()
                masked_path = os.path.join(tmp_dir, f"seyal_masked_{int(time.time() * 1000)}.jpg")
                sanitized.save(masked_path, format="JPEG", quality=82)
                return masked_path

        return await asyncio.to_thread(_apply_blur)

    async def observe_screen(
        self,
        tag_elements: bool | None = None,
        mask_sensitive: bool | None = None,
    ) -> ScreenObservation:
        """Capture screen and detect UI elements with optional Set-of-Marks and sensitive-field masking."""
        timestamp = time.time()
        obs = ScreenObservation(timestamp=timestamp)

        ctrl_cfg = get_active_computer_control_config()
        effective_tag = bool(ctrl_cfg.get("somGroundingTags", True)) if tag_elements is None else bool(tag_elements)
        effective_mask = bool(ctrl_cfg.get("maskSensitiveInputFields", True)) if mask_sensitive is None else bool(mask_sensitive)
        self._sync_privacy_blacklist(ctrl_cfg.get("blacklistedApps", []))

        # 1. Screen Capture
        shot = await self._capture.capture()
        if shot.active_window:
            obs.active_window = shot.active_window.title
        if not shot.success:
            obs.blocked = True
            obs.error = shot.error or "Screen capture blocked by privacy guardrail."
            obs.screen_width = 0
            obs.screen_height = 0
            return obs

        obs.screenshot_path = shot.image_path
        obs.screen_width = shot.width
        obs.screen_height = shot.height

        # 2. Extract UI controls and OCR text blocks conditionally (Fast Path)
        elements: list[Any] = []
        try:
            elements = await asyncio.to_thread(
                self._detector.detect_elements,
                obs.active_window,
                None,
                None,
                False,
            )
        except TypeError:
            # Backward compatibility for mocked/custom detectors with zero-arg detect_elements()
            try:
                elements = await asyncio.to_thread(self._detector.detect_elements)
            except Exception as e:
                log.debug("UI element detection notice: %s", e)
        except Exception as e:
            log.debug("UI element detection notice: %s", e)

        ocr_res = None
        # Selective OCR: If UI automation found sufficient interactive controls, skip heavy full-screen OCR
        if len(elements) < 15 and obs.screenshot_path and os.path.exists(obs.screenshot_path):
            try:
                ocr_res = await self._ocr.recognize(obs.screenshot_path)
            except Exception as e:
                log.debug("Selective OCR recognition notice: %s", e)

        # Visual ONNX UI detector fallback when UIA returned empty (Electron/Chrome canvas/custom apps)
        vis_source = (
            shot.image
            if getattr(shot, "image", None) is not None
            else (
                obs.screenshot_path
                if obs.screenshot_path and os.path.exists(obs.screenshot_path)
                else None
            )
        )
        if not elements and vis_source is not None:
            try:
                elements = await asyncio.to_thread(
                    self._detector.detect_from_image,
                    vis_source,
                    obs.active_window,
                    getattr(ocr_res, "blocks", None),
                )
            except Exception as vis_err:
                log.debug("Visual ONNX UI detector fallback notice: %s", vis_err)

        detected: list[dict[str, Any]] = []
        for el in elements[:30]:
            detected.append(
                {
                    "id": el.element_id,
                    "name": el.name,
                    "type": str(el.element_type),
                    "x": el.x,
                    "y": el.y,
                    "width": el.width,
                    "height": el.height,
                    "center": el.center,
                }
            )

        try:
            if ocr_res and hasattr(ocr_res, "blocks"):
                text_blocks = []
                for b in ocr_res.blocks[:40]:
                    txt = b.text.strip()
                    if txt and len(txt) > 1:
                        text_blocks.append(b)
                        detected.append(
                            {
                                "id": f"txt-{len(detected)+1}",
                                "name": txt,
                                "type": "label",
                                "x": b.x,
                                "y": b.y,
                                "width": b.width,
                                "height": b.height,
                                "center": b.center,
                            }
                        )
        except Exception as ocr_err:
            log.debug("OCR visual grounding notice: %s", ocr_err)

        for idx, item in enumerate(detected[:70]):
            item["index"] = idx + 1
        obs.detected_elements = detected[:70]

        # 2.5 Mask Sensitive Passwords / OTPs / Credential Fields before SoM or LLM transmission
        if effective_mask and obs.screenshot_path and os.path.exists(obs.screenshot_path):
            sensitive_boxes: list[tuple[int, int, int, int]] = []
            for item in obs.detected_elements:
                if self._is_sensitive_element(item):
                    sensitive_boxes.append(
                        (int(item.get("x", 0)), int(item.get("y", 0)), int(item.get("width", 0)), int(item.get("height", 0)))
                    )
                    item["name"] = REDACTED_SECRET_PLACEHOLDER
                    item["masked"] = True
            blur_full = self._masker.is_sensitive_active_window(obs.active_window)
            if blur_full or sensitive_boxes:
                try:
                    masked_path = await self._blur_sensitive_regions(
                        obs.screenshot_path,
                        sensitive_boxes,
                        blur_entire_frame=blur_full,
                    )
                    obs.screenshot_path = masked_path
                    obs.masked_regions_count = max(1 if blur_full else 0, len(sensitive_boxes))
                except Exception as mask_err:
                    log.warning("Sensitive region masking failed: %s", mask_err)

        # 3. Create Set-of-Marks Overlay Image
        if effective_tag and obs.screenshot_path and os.path.exists(obs.screenshot_path) and obs.detected_elements:
            try:
                som_path = await self._generate_som_image(obs.screenshot_path, obs.detected_elements)
                obs.som_screenshot_path = som_path
            except Exception as e:
                log.warning("Could not generate SoM overlay: %s", e)
                obs.som_screenshot_path = obs.screenshot_path
        else:
            obs.som_screenshot_path = obs.screenshot_path

        # 4. Single-pass base64 encoding (downscale untagged frames > 1280px to JPEG)
        target_path = obs.som_screenshot_path or obs.screenshot_path
        if target_path and os.path.exists(target_path):
            try:
                import base64
                import io

                if not effective_tag:
                    with Image.open(target_path) as raw_im:
                        rgb_im = raw_im.convert("RGB")
                        if rgb_im.width > 1280:
                            scale = 1280.0 / rgb_im.width
                            rgb_im = rgb_im.resize(
                                (1280, int(rgb_im.height * scale)),
                                Image.Resampling.BILINEAR,
                            )
                        buf = io.BytesIO()
                        rgb_im.save(buf, format="JPEG", quality=75)
                        raw_bytes = buf.getvalue()
                        obs.image_mime = "image/jpeg"
                else:
                    obs.image_mime = "image/jpeg" if target_path.lower().endswith((".jpg", ".jpeg")) else "image/png"
                    with open(target_path, "rb") as f:
                        raw_bytes = f.read()

                encoded = base64.b64encode(raw_bytes).decode("utf-8")
                obs.som_base64_image = encoded
                obs.base64_image = encoded
            except Exception as e:
                log.debug("Screenshot base64 conversion notice: %s", e)

        return obs

    async def _generate_som_image(
        self, original_path: str, elements: list[dict[str, Any]]
    ) -> str:
        """Render numerical tag badges and bounding boxes onto a copy of the screenshot."""
        def _draw() -> str:
            with Image.open(original_path) as img:
                annotated = img.convert("RGBA")
                overlay = Image.new("RGBA", annotated.size, (255, 255, 255, 0))
                draw = ImageDraw.Draw(overlay)

                # Try loading basic font or default
                try:
                    font = ImageFont.load_default()
                except Exception:
                    font = None

                for el in elements:
                    idx = el.get("index", 1)
                    x, y, w, h = el["x"], el["y"], el["width"], el["height"]

                    if w <= 0 or h <= 0:
                        continue

                    # Draw high-visibility bounding box
                    draw.rectangle(
                        [x, y, x + w, y + h],
                        outline=(0, 240, 255, 220),
                        width=2,
                    )

                    # Draw badge label in top-left corner
                    badge_w, badge_h = max(24, len(str(idx)) * 10 + 10), 18
                    badge_y = max(0, y - badge_h)
                    draw.rectangle(
                        [x, badge_y, x + badge_w, badge_y + badge_h],
                        fill=(10, 15, 30, 230),
                        outline=(0, 240, 255, 255),
                        width=1,
                    )
                    draw.text(
                        (x + 4, badge_y + 2),
                        f"#{idx}",
                        fill=(0, 240, 255, 255),
                        font=font,
                    )

                combined = Image.alpha_composite(annotated, overlay).convert("RGB")
                # Fast Cloud Upload Optimization: Downscale to max width 1280 (saving 95%+ bandwidth)
                if combined.width > 1280:
                    scale = 1280.0 / combined.width
                    new_size = (1280, int(combined.height * scale))
                    combined = combined.resize(new_size, Image.Resampling.LANCZOS)

                tmp_dir = tempfile.gettempdir()
                som_path = os.path.join(tmp_dir, f"seyal_som_{int(time.time() * 1000)}.jpg")
                combined.save(som_path, format="JPEG", quality=75, optimize=True)
                return som_path

        return await asyncio.to_thread(_draw)

    def find_element(
        self, elements: list[dict[str, Any]], query: str | int
    ) -> dict[str, Any] | None:
        """Find detected element by numeric badge index or text name."""
        if isinstance(query, int) or (isinstance(query, str) and query.isdigit()):
            target_idx = int(query)
            for el in elements:
                if el.get("index") == target_idx:
                    return el

        if isinstance(query, str):
            q_lower = query.lower().strip()
            # Exact name match first
            for el in elements:
                if (el.get("name") or "").lower().strip() == q_lower:
                    return el
            # Substring match
            for el in elements:
                if q_lower in (el.get("name") or "").lower():
                    return el

        return None

    def normalize_coordinates(
        self, norm_x: float, norm_y: float, screen_width: int, screen_height: int
    ) -> Coordinate:
        """Convert relative [0, 1000] coordinates to absolute screen pixels."""
        px = int((norm_x / 1000.0) * screen_width)
        py = int((norm_y / 1000.0) * screen_height)
        return Coordinate(x=px, y=py)

    def denormalize_coordinates(
        self, px: int, py: int, screen_width: int, screen_height: int
    ) -> tuple[int, int]:
        """Convert absolute screen pixels to normalized [0, 1000] coordinates."""
        norm_x = int((px / max(1, screen_width)) * 1000)
        norm_y = int((py / max(1, screen_height)) * 1000)
        return (norm_x, norm_y)
