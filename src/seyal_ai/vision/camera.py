"""
Seyal AI Camera Vision Studio Engine.

Provides live camera & photo understanding combining:
- YOLOv11n / YOLOv8n object detection with ByteTrack persistent tracking IDs
  (with a built-in IoU tracker fallback if tracker extras are unavailable)
- OpenCV QR code & barcode decoding (no external native zbar DLL required)
- Isolated WinRT OCR text extraction (never leaks desktop UIA window text)
- Google-Lens style multimodal Q&A via ModelRouter (ModelTier.VISION)
"""

from __future__ import annotations

import asyncio
import base64
import importlib.util
import platform
import threading
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from seyal_ai.core.config import get_settings
from seyal_ai.utils.logging import get_logger
from seyal_ai.vision.ocr import ScreenOCR

log = get_logger("vision.camera")

MAX_BASE64_IMAGE_BYTES = 12 * 1024 * 1024  # 12 MB safety cap


@dataclass
class DetectedObject:
    """A single detected object with bounding box and optional persistent track ID."""

    label: str
    class_id: int
    confidence: float
    bbox: list[int]  # [x1, y1, x2, y2]
    track_id: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "label": self.label,
            "class_id": self.class_id,
            "confidence": round(float(self.confidence), 4),
            "bbox": [int(v) for v in self.bbox],
            "track_id": int(self.track_id) if self.track_id is not None else None,
        }


@dataclass
class DecodedCode:
    """A decoded QR code or 1D/2D barcode."""

    kind: str  # "qr" | "barcode"
    data: str
    code_type: str = ""
    polygon: list[list[int]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "data": self.data,
            "code_type": self.code_type,
            "polygon": [[int(pt[0]), int(pt[1])] for pt in self.polygon],
        }


@dataclass
class CameraAnalysisResult:
    """Full structured output of analyzing a single camera frame or image."""

    success: bool
    objects: list[DetectedObject] = field(default_factory=list)
    qr_codes: list[DecodedCode] = field(default_factory=list)
    barcodes: list[DecodedCode] = field(default_factory=list)
    ocr_text: str = ""
    ocr_blocks: list[dict[str, Any]] = field(default_factory=list)
    frame_width: int = 0
    frame_height: int = 0
    inference_ms: float = 0.0
    model_name: str = ""
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "success": self.success,
            "objects": [o.to_dict() for o in self.objects],
            "qr_codes": [c.to_dict() for c in self.qr_codes],
            "barcodes": [b.to_dict() for b in self.barcodes],
            "ocr_text": self.ocr_text,
            "ocr_blocks": self.ocr_blocks,
            "frame_width": self.frame_width,
            "frame_height": self.frame_height,
            "inference_ms": round(float(self.inference_ms), 2),
            "model_name": self.model_name,
            "error": self.error,
        }


def _compute_iou(box_a: list[int], box_b: list[int]) -> float:
    """Compute Intersection-over-Union between two [x1, y1, x2, y2] boxes."""
    xa = max(box_a[0], box_b[0])
    ya = max(box_a[1], box_b[1])
    xb = min(box_a[2], box_b[2])
    yb = min(box_a[3], box_b[3])

    inter_w = max(0, xb - xa)
    inter_h = max(0, yb - ya)
    inter_area = inter_w * inter_h
    if inter_area <= 0:
        return 0.0

    area_a = max(0, box_a[2] - box_a[0]) * max(0, box_a[3] - box_a[1])
    area_b = max(0, box_b[2] - box_b[0]) * max(0, box_b[3] - box_b[1])
    union = area_a + area_b - inter_area
    return inter_area / union if union > 0 else 0.0


class _SimpleIoUTracker:
    """Lightweight fallback IoU tracker when ByteTrack dependencies are unavailable."""

    def __init__(self, iou_threshold: float = 0.3, max_missed: int = 8) -> None:
        self._iou_threshold = iou_threshold
        self._max_missed = max_missed
        self._next_id = 1
        self._tracks: dict[int, tuple[str, list[int], int]] = {}  # id -> (label, bbox, missed)

    def reset(self) -> None:
        self._next_id = 1
        self._tracks.clear()

    def update(self, detections: list[DetectedObject]) -> list[DetectedObject]:
        matched_ids: set[int] = set()

        for det in detections:
            best_id: int | None = None
            best_iou = self._iou_threshold
            for tid, (t_label, t_bbox, _missed) in self._tracks.items():
                if tid in matched_ids or t_label != det.label:
                    continue
                iou = _compute_iou(det.bbox, t_bbox)
                if iou >= best_iou:
                    best_iou = iou
                    best_id = tid

            if best_id is None:
                best_id = self._next_id
                self._next_id += 1

            det.track_id = best_id
            matched_ids.add(best_id)
            self._tracks[best_id] = (det.label, det.bbox, 0)

        # Age and prune unmatched tracks
        stale: list[int] = []
        for tid, (t_label, t_bbox, missed) in list(self._tracks.items()):
            if tid not in matched_ids:
                new_missed = missed + 1
                if new_missed > self._max_missed:
                    stale.append(tid)
                else:
                    self._tracks[tid] = (t_label, t_bbox, new_missed)
        for tid in stale:
            self._tracks.pop(tid, None)

        return detections


class CameraVisionEngine:
    """
    Lazy-loaded camera vision engine supporting live webcam frames,
    uploaded photos, YOLOv11/v8 detection + ByteTrack tracking, QR/Barcode
    decoding, isolated WinRT OCR, and Google-Lens style multimodal Q&A.
    """

    def __init__(
        self,
        model_name: str = "yolo11n.pt",
        ocr_engine: ScreenOCR | None = None,
    ) -> None:
        self._model_name = model_name
        self._model_dir = get_settings().resolved_data_dir / "models" / "vision"
        self._ocr = ocr_engine or ScreenOCR()
        self._lock = threading.Lock()
        self._model: Any = None
        self._model_load_error: str | None = None
        self._tracker_available: bool = True
        self._fallback_tracker = _SimpleIoUTracker()
        self._active_tracks_count: int = 0
        self._cv_caps: tuple[bool, bool] | None = None

    @property
    def model_path(self) -> Path:
        return self._model_dir / self._model_name

    def _has_package(self, name: str) -> bool:
        try:
            return importlib.util.find_spec(name) is not None
        except Exception:
            return False

    def get_status(self) -> dict[str, Any]:
        """Report installed CV capabilities and model readiness without loading heavy weights."""
        opencv_available = self._has_package("cv2")
        yolo_available = self._has_package("ultralytics")
        qr_available = False
        barcode_available = False
        if opencv_available:
            if self._cv_caps is None:
                try:
                    import cv2

                    self._cv_caps = (
                        hasattr(cv2, "QRCodeDetector"),
                        hasattr(cv2, "barcode") and hasattr(cv2.barcode, "BarcodeDetector"),
                    )
                except Exception:
                    self._cv_caps = (False, False)
            qr_available, barcode_available = self._cv_caps

        return {
            "opencv_available": opencv_available,
            "yolo_available": yolo_available,
            "model_loaded": self._model is not None,
            "model_name": self._model_name,
            "model_path": str(self.model_path),
            "model_downloaded": self.model_path.exists(),
            "model_load_error": self._model_load_error,
            "qr_available": qr_available,
            "barcode_available": barcode_available,
            "ocr_available": platform.system() == "Windows",
            "active_tracks_count": self._active_tracks_count,
        }

    def _ensure_model(self) -> Any:
        """Lazy-load YOLO weights from ~/.seyal_ai/models/vision/ with CPU thread cap."""
        if self._model is not None:
            return self._model

        try:
            import torch

            torch.set_num_threads(4)
        except Exception:
            pass

        from ultralytics import YOLO

        self._model_dir.mkdir(parents=True, exist_ok=True)
        target_path = self.model_path
        log.info("Loading YOLO camera vision model from %s", target_path)
        try:
            model = YOLO(str(target_path))
            self._model = model
            self._model_load_error = None
            return self._model
        except Exception as exc:
            self._model_load_error = str(exc)
            log.warning("Failed to load %s (%s); trying yolov8n.pt fallback", target_path, exc)
            fallback_path = self._model_dir / "yolov8n.pt"
            model = YOLO(str(fallback_path))
            self._model_name = "yolov8n.pt"
            self._model = model
            self._model_load_error = None
            return self._model

    def decode_base64_frame(self, image_base64: str) -> np.ndarray:
        """Decode a base64-encoded image (with or without data URL prefix) to a BGR frame."""
        import cv2

        if not image_base64 or not image_base64.strip():
            raise ValueError("Empty image payload.")

        payload = image_base64.strip()
        if payload.startswith("data:") and "," in payload:
            payload = payload.split(",", 1)[1]

        try:
            raw = base64.b64decode(payload, validate=False)
        except Exception as exc:
            raise ValueError(f"Invalid base64 image data: {exc}") from exc

        if not raw:
            raise ValueError("Decoded image payload is empty.")
        if len(raw) > MAX_BASE64_IMAGE_BYTES:
            raise ValueError("Image payload exceeds the 12 MB safety limit.")

        arr = np.frombuffer(raw, dtype=np.uint8)
        frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if frame is None:
            raise ValueError("Could not decode image bytes into a valid video frame.")
        return frame

    def encode_frame_jpeg_base64(
        self, frame: np.ndarray, max_dim: int = 960, quality: int = 82
    ) -> str:
        """Resize if oversized and encode BGR frame to JPEG base64 string."""
        import cv2

        h, w = frame.shape[:2]
        resized = frame
        if max(h, w) > max_dim:
            scale = max_dim / float(max(h, w))
            resized = cv2.resize(
                frame,
                (max(1, int(w * scale)), max(1, int(h * scale))),
                interpolation=cv2.INTER_AREA,
            )

        ok, buf = cv2.imencode(".jpg", resized, [int(cv2.IMWRITE_JPEG_QUALITY), int(quality)])
        if not ok:
            raise RuntimeError("Failed to encode frame as JPEG.")
        return base64.b64encode(buf.tobytes()).decode("ascii")

    def capture_local_webcam(self, camera_index: int = 0) -> np.ndarray | None:
        """Capture a single frame from the local physical webcam and always release it."""
        import cv2

        cap = None
        try:
            if platform.system() == "Windows":
                cap = cv2.VideoCapture(camera_index, cv2.CAP_DSHOW)
                if not cap.isOpened():
                    cap.release()
                    cap = cv2.VideoCapture(camera_index)
            else:
                cap = cv2.VideoCapture(camera_index)

            if not cap.isOpened():
                log.warning("Could not open local webcam index %d", camera_index)
                return None

            last_frame = None
            for _ in range(3):
                ok, frame = cap.read()
                if ok and frame is not None and frame.size > 0:
                    last_frame = frame
            return last_frame
        except Exception as exc:
            log.warning("Local webcam capture error: %s", exc)
            return None
        finally:
            if cap is not None:
                try:
                    cap.release()
                except Exception:
                    pass

    def _extract_detections(
        self, results: Any, max_detections: int = 25
    ) -> list[DetectedObject]:
        """Convert Ultralytics Results list into DetectedObject instances."""
        detections: list[DetectedObject] = []
        if not results:
            return detections

        res = results[0]
        boxes = getattr(res, "boxes", None)
        names = getattr(res, "names", {}) or {}
        if boxes is None or len(boxes) == 0:
            return detections

        xyxy_list = boxes.xyxy.cpu().tolist()
        conf_list = boxes.conf.cpu().tolist()
        cls_list = boxes.cls.cpu().tolist()
        ids_tensor = getattr(boxes, "id", None)
        id_list = ids_tensor.cpu().tolist() if ids_tensor is not None else [None] * len(xyxy_list)

        for xyxy, conf, cls_val, raw_id in zip(
            xyxy_list, conf_list, cls_list, id_list, strict=False
        ):
            class_id = int(cls_val)
            label = str(names.get(class_id, f"class_{class_id}"))
            x1, y1, x2, y2 = (int(round(v)) for v in xyxy)
            track_id = int(raw_id) if raw_id is not None else None
            detections.append(
                DetectedObject(
                    label=label,
                    class_id=class_id,
                    confidence=float(conf),
                    bbox=[x1, y1, x2, y2],
                    track_id=track_id,
                )
            )

        detections.sort(key=lambda d: d.confidence, reverse=True)
        return detections[:max_detections]

    def detect_objects_sync(
        self,
        frame: np.ndarray,
        *,
        track: bool = True,
        confidence: float = 0.35,
        max_detections: int = 25,
    ) -> list[DetectedObject]:
        """Run YOLO object detection (with ByteTrack or IoU fallback) on a BGR frame."""
        model = self._ensure_model()

        used_fallback = False
        if track and self._tracker_available:
            try:
                results = model.track(
                    frame,
                    persist=True,
                    conf=confidence,
                    tracker="bytetrack.yaml",
                    verbose=False,
                )
            except Exception as exc:
                log.warning(
                    "ByteTrack unavailable (%s); falling back to YOLO predict + IoU tracker",
                    exc,
                )
                self._tracker_available = False
                used_fallback = True
                results = model.predict(frame, conf=confidence, verbose=False)
        else:
            used_fallback = track
            results = model.predict(frame, conf=confidence, verbose=False)

        detections = self._extract_detections(results, max_detections=max_detections)
        if used_fallback and detections:
            detections = self._fallback_tracker.update(detections)

        tracked_ids = {d.track_id for d in detections if d.track_id is not None}
        self._active_tracks_count = len(tracked_ids)
        return detections

    def _points_to_polygon(self, pts: Any) -> list[list[int]]:
        """Safely convert OpenCV corner array to list of [x, y] ints."""
        if pts is None:
            return []
        try:
            arr = np.asarray(pts).reshape(-1, 2)
            return [[int(round(x)), int(round(y))] for x, y in arr]
        except Exception:
            return []

    def scan_codes_sync(self, frame: np.ndarray) -> tuple[list[DecodedCode], list[DecodedCode]]:
        """Scan QR codes and barcodes using native OpenCV detectors."""
        import cv2

        qr_codes: list[DecodedCode] = []
        barcodes: list[DecodedCode] = []
        seen_qr: set[str] = set()
        seen_bar: set[str] = set()

        # 1. QR Code Detection (multi first, single fallback)
        try:
            qr_detector = cv2.QRCodeDetector()
            ok, decoded_info, points, _ = qr_detector.detectAndDecodeMulti(frame)
            if ok and decoded_info:
                for idx, text in enumerate(decoded_info):
                    clean = (text or "").strip()
                    if not clean or clean in seen_qr:
                        continue
                    seen_qr.add(clean)
                    poly = (
                        self._points_to_polygon(points[idx])
                        if points is not None and idx < len(points)
                        else []
                    )
                    qr_codes.append(
                        DecodedCode(kind="qr", data=clean, code_type="QR_CODE", polygon=poly)
                    )
            if not qr_codes:
                text, points, _ = qr_detector.detectAndDecode(frame)
                clean = (text or "").strip()
                if clean and clean not in seen_qr:
                    seen_qr.add(clean)
                    qr_codes.append(
                        DecodedCode(
                            kind="qr",
                            data=clean,
                            code_type="QR_CODE",
                            polygon=self._points_to_polygon(points),
                        )
                    )
        except Exception as exc:
            log.debug("QR code scan notice: %s", exc)

        # 2. Barcode Detection (guarded for OpenCV builds with/without barcode module)
        if hasattr(cv2, "barcode") and hasattr(cv2.barcode, "BarcodeDetector"):
            try:
                bar_detector = cv2.barcode.BarcodeDetector()
                decoded_vals: list[str] = []
                decoded_types: list[str] = []
                points = None
                if hasattr(bar_detector, "detectAndDecodeWithType"):
                    res = bar_detector.detectAndDecodeWithType(frame)
                    # OpenCV returns (ok, decoded_info, decoded_type, points)
                    if len(res) == 4:
                        ok, decoded_vals, decoded_types, points = res
                    elif len(res) == 3:
                        decoded_vals, decoded_types, points = res
                        ok = bool(decoded_vals)
                    else:
                        ok = False
                else:
                    ok, decoded_vals, points = bar_detector.detectAndDecode(frame)
                    decoded_types = ["BARCODE"] * len(decoded_vals or [])

                if ok and decoded_vals:
                    for idx, text in enumerate(decoded_vals):
                        clean = (text or "").strip()
                        if not clean or clean in seen_bar:
                            continue
                        seen_bar.add(clean)
                        b_type = (
                            str(decoded_types[idx])
                            if decoded_types and idx < len(decoded_types)
                            else "BARCODE"
                        )
                        poly = (
                            self._points_to_polygon(points[idx])
                            if points is not None and idx < len(points)
                            else []
                        )
                        barcodes.append(
                            DecodedCode(
                                kind="barcode",
                                data=clean,
                                code_type=b_type,
                                polygon=poly,
                            )
                        )
            except Exception as exc:
                log.debug("Barcode scan notice: %s", exc)

        return qr_codes, barcodes

    async def analyze_frame(
        self,
        image_base64: str | None = None,
        *,
        capture_local: bool = False,
        camera_index: int = 0,
        detect_objects: bool = True,
        track_objects: bool = True,
        scan_codes: bool = True,
        extract_ocr: bool = False,
        confidence: float = 0.35,
    ) -> CameraAnalysisResult:
        """Analyze a base64 image or capture directly from the local laptop webcam."""
        start_time = time.perf_counter()

        try:
            if image_base64:
                frame = await asyncio.to_thread(self.decode_base64_frame, image_base64)
            elif capture_local:
                frame = await asyncio.to_thread(self.capture_local_webcam, camera_index)
                if frame is None:
                    return CameraAnalysisResult(
                        success=False,
                        model_name=self._model_name,
                        error=f"Could not capture a frame from webcam index {camera_index}.",
                    )
            else:
                return CameraAnalysisResult(
                    success=False,
                    model_name=self._model_name,
                    error="Provide either 'image_base64' or set 'capture_local=true'.",
                )
        except ValueError as val_err:
            return CameraAnalysisResult(
                success=False,
                model_name=self._model_name,
                error=str(val_err),
            )
        except Exception as exc:
            return CameraAnalysisResult(
                success=False,
                model_name=self._model_name,
                error=f"Camera frame error: {exc}",
            )

        frame_h, frame_w = frame.shape[:2]
        objects: list[DetectedObject] = []
        qr_codes: list[DecodedCode] = []
        barcodes: list[DecodedCode] = []
        ocr_text = ""
        ocr_blocks: list[dict[str, Any]] = []
        errors: list[str] = []

        def _run_cv_pipeline() -> tuple[list[DetectedObject], list[DecodedCode], list[DecodedCode]]:
            with self._lock:
                det_out: list[DetectedObject] = []
                qr_out: list[DecodedCode] = []
                bar_out: list[DecodedCode] = []

                if detect_objects:
                    try:
                        det_out = self.detect_objects_sync(
                            frame,
                            track=track_objects,
                            confidence=confidence,
                        )
                    except Exception as exc:
                        log.warning("YOLO detection error: %s", exc)
                        errors.append(f"object_detection: {exc}")

                if scan_codes:
                    try:
                        qr_out, bar_out = self.scan_codes_sync(frame)
                    except Exception as exc:
                        log.warning("Code scanning error: %s", exc)
                        errors.append(f"code_scan: {exc}")

                return det_out, qr_out, bar_out

        objects, qr_codes, barcodes = await asyncio.to_thread(_run_cv_pipeline)

        if extract_ocr:
            try:
                import cv2

                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                pil_img = Image.fromarray(rgb)
                ocr_res = await self._ocr.recognize(pil_img, allow_uia_fallback=False)
                ocr_text = ocr_res.full_text.strip()
                ocr_blocks = [
                    {
                        "text": b.text,
                        "x": b.x,
                        "y": b.y,
                        "width": b.width,
                        "height": b.height,
                        "line": b.line_number,
                    }
                    for b in ocr_res.blocks
                ]
            except Exception as exc:
                log.warning("Camera OCR error: %s", exc)
                errors.append(f"ocr: {exc}")

        inference_ms = (time.perf_counter() - start_time) * 1000.0
        return CameraAnalysisResult(
            success=True,
            objects=objects,
            qr_codes=qr_codes,
            barcodes=barcodes,
            ocr_text=ocr_text,
            ocr_blocks=ocr_blocks,
            frame_width=int(frame_w),
            frame_height=int(frame_h),
            inference_ms=inference_ms,
            model_name=self._model_name,
            error="; ".join(errors) if errors else None,
        )

    def _build_scene_context(self, result: CameraAnalysisResult) -> str:
        """Build a concise grounded text summary from YOLO, QR/barcode, and OCR output."""
        parts: list[str] = []
        if result.objects:
            counts = Counter(obj.label for obj in result.objects)
            obj_summary = ", ".join(
                f"{cnt} {label}" if cnt > 1 else label for label, cnt in counts.most_common(12)
            )
            parts.append(f"Detected objects: {obj_summary}.")
        else:
            parts.append("Detected objects: none.")

        if result.qr_codes:
            qr_vals = ", ".join(c.data for c in result.qr_codes[:5])
            parts.append(f"QR codes: {qr_vals}.")
        if result.barcodes:
            bar_vals = ", ".join(f"{b.code_type}: {b.data}" for b in result.barcodes[:5])
            parts.append(f"Barcodes: {bar_vals}.")
        if result.ocr_text:
            snippet = " ".join(result.ocr_text.split())[:400]
            parts.append(f"Visible text (OCR): {snippet}")

        return "\n".join(parts)

    def _build_offline_answer(self, result: CameraAnalysisResult) -> str:
        """Fallback grounded response when cloud Vision LLM is unavailable."""
        sentences: list[str] = []
        if result.objects:
            counts = Counter(obj.label for obj in result.objects)
            labels = ", ".join(
                f"{cnt} {label}" if cnt > 1 else label for label, cnt in counts.most_common(6)
            )
            sentences.append(f"I can see {labels}.")
        if result.qr_codes:
            sentences.append(f"I scanned a QR code containing: {result.qr_codes[0].data}.")
        if result.barcodes:
            sentences.append(f"I detected a barcode: {result.barcodes[0].data}.")
        if result.ocr_text:
            snippet = " ".join(result.ocr_text.split())[:180]
            sentences.append(f"The visible text reads: {snippet}")
        if not sentences:
            return "I couldn't clearly identify any objects, codes, or text in this frame."
        return " ".join(sentences)

    async def ask_about_frame(
        self,
        question: str,
        image_base64: str | None = None,
        *,
        capture_local: bool = False,
        camera_index: int = 0,
        router: Any | None = None,
    ) -> dict[str, Any]:
        """Google-Lens style multimodal Q&A combining local CV detections with Vision LLM."""
        q_clean = (question or "").strip() or "What do you see in front of the camera?"

        if image_base64:
            frame = await asyncio.to_thread(self.decode_base64_frame, image_base64)
            reencoded_b64 = await asyncio.to_thread(self.encode_frame_jpeg_base64, frame)
            analysis = await self.analyze_frame(
                image_base64=image_base64,
                detect_objects=True,
                track_objects=False,
                scan_codes=True,
                extract_ocr=True,
            )
        elif capture_local:
            frame = await asyncio.to_thread(self.capture_local_webcam, camera_index)
            if frame is None:
                return {
                    "success": False,
                    "answer": "",
                    "error": f"Could not capture a frame from webcam index {camera_index}.",
                    "used_vision_llm": False,
                    "analysis": None,
                }
            reencoded_b64 = await asyncio.to_thread(self.encode_frame_jpeg_base64, frame)
            analysis = await self.analyze_frame(
                image_base64=reencoded_b64,
                detect_objects=True,
                track_objects=False,
                scan_codes=True,
                extract_ocr=True,
            )
        else:
            return {
                "success": False,
                "answer": "",
                "error": "Provide either 'image_base64' or set 'capture_local=true'.",
                "used_vision_llm": False,
                "analysis": None,
            }

        context_block = self._build_scene_context(analysis)
        used_llm = False
        model_used = self._model_name
        answer = ""

        if router is not None:
            try:
                from seyal_ai.platform.llm.providers.base import LLMMessage, ModelTier

                messages = [
                    LLMMessage(
                        role="system",
                        content=(
                            "You are Seyal AI's live Camera Vision assistant (Google Lens style). "
                            "Answer the user's question about the camera frame clearly and concisely "
                            "in 1-3 natural voice-friendly sentences without markdown bullets. "
                            "Match the user's language (Tamil, Tanglish, or English). "
                            "If QR codes, barcodes, or text are visible, mention exact values when relevant."
                        ),
                    ),
                    LLMMessage(
                        role="user",
                        content=f"User question: {q_clean}\n\nLocal detector context:\n{context_block}",
                        images=[reencoded_b64],
                    ),
                ]
                resp = await router.generate(
                    messages=messages,
                    tier=ModelTier.VISION,
                    temperature=0.3,
                    max_tokens=300,
                )
                if resp and resp.content and resp.finish_reason != "error":
                    answer = resp.content.strip()
                    used_llm = True
                    model_used = resp.model or model_used
            except Exception as exc:
                log.warning("Vision LLM camera Q&A failed (%s); using offline summary", exc)

        if not answer:
            answer = self._build_offline_answer(analysis)

        return {
            "success": True,
            "question": q_clean,
            "answer": answer,
            "used_vision_llm": used_llm,
            "model_used": model_used,
            "analysis": analysis.to_dict(),
        }

    def reset_tracker(self) -> None:
        """Reset ByteTrack and fallback IoU tracker state."""
        with self._lock:
            self._fallback_tracker.reset()
            self._active_tracks_count = 0
            if self._model is not None:
                predictor = getattr(self._model, "predictor", None)
                trackers = getattr(predictor, "trackers", None) if predictor is not None else None
                if trackers:
                    for tracker in trackers:
                        try:
                            tracker.reset()
                        except Exception:
                            pass


_camera_engine: CameraVisionEngine | None = None
_camera_engine_lock = threading.Lock()


def get_camera_vision_engine() -> CameraVisionEngine:
    """Return the process-wide shared CameraVisionEngine instance."""
    global _camera_engine
    if _camera_engine is None:
        with _camera_engine_lock:
            if _camera_engine is None:
                _camera_engine = CameraVisionEngine()
    return _camera_engine
