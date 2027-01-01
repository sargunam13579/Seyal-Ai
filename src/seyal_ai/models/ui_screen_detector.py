"""Zero-PyTorch, Zero-OpenCV local ONNX wrapper for Seyal UI Screen Detector.

Dynamically adapts to either the bundled 320x512 SeyalTinyUIDetector ONNX or a
Colab-trained 640x640 YOLOv8n ONNX drop-in replacement.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import onnxruntime as ort
from PIL import Image


def _xywh_to_xyxy(boxes: np.ndarray) -> np.ndarray:
    out = np.empty_like(boxes, dtype=np.float32)
    hw = boxes[:, 2] * 0.5
    hh = boxes[:, 3] * 0.5
    out[:, 0] = boxes[:, 0] - hw
    out[:, 1] = boxes[:, 1] - hh
    out[:, 2] = boxes[:, 0] + hw
    out[:, 3] = boxes[:, 1] + hh
    return out


def _iou_matrix(boxes_a: np.ndarray, boxes_b: np.ndarray) -> np.ndarray:
    x1 = np.maximum(boxes_a[:, None, 0], boxes_b[None, :, 0])
    y1 = np.maximum(boxes_a[:, None, 1], boxes_b[None, :, 1])
    x2 = np.minimum(boxes_a[:, None, 2], boxes_b[None, :, 2])
    y2 = np.minimum(boxes_a[:, None, 3], boxes_b[None, :, 3])
    inter = np.maximum(0.0, x2 - x1) * np.maximum(0.0, y2 - y1)
    area_a = np.maximum(0.0, boxes_a[:, 2] - boxes_a[:, 0]) * np.maximum(0.0, boxes_a[:, 3] - boxes_a[:, 1])
    area_b = np.maximum(0.0, boxes_b[:, 2] - boxes_b[:, 0]) * np.maximum(0.0, boxes_b[:, 3] - boxes_b[:, 1])
    union = area_a[:, None] + area_b[None, :] - inter
    return inter / np.maximum(union, 1.0e-6)


def _nms_single_class(boxes: np.ndarray, scores: np.ndarray, iou_threshold: float) -> np.ndarray:
    if boxes.shape[0] == 0:
        return np.empty(0, dtype=np.int64)
    order = np.argsort(scores)[::-1]
    keep: list[int] = []
    while order.size > 0:
        i = int(order[0])
        keep.append(i)
        if order.size == 1:
            break
        rest = order[1:]
        ious = _iou_matrix(boxes[i : i + 1], boxes[rest])[0]
        order = rest[ious <= iou_threshold]
    return np.array(keep, dtype=np.int64)


def _decode_yolov8(
    output: np.ndarray,
    conf_threshold: float,
    iou_threshold: float,
    max_det: int = 100,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    if output.ndim == 3:
        output = output[0]
    preds = output.T
    boxes_xywh = preds[:, :4]
    cls_scores = preds[:, 4:]
    cls_ids = np.argmax(cls_scores, axis=1)
    max_scores = cls_scores[np.arange(cls_scores.shape[0]), cls_ids]
    mask = max_scores >= conf_threshold
    if not np.any(mask):
        return (
            np.zeros((0, 4), dtype=np.float32),
            np.zeros((0,), dtype=np.float32),
            np.zeros((0,), dtype=np.int64),
        )
    boxes_xyxy = _xywh_to_xyxy(boxes_xywh[mask])
    max_scores = max_scores[mask].astype(np.float32)
    cls_ids = cls_ids[mask].astype(np.int64)
    kept_b, kept_s, kept_c = [], [], []
    for c in np.unique(cls_ids):
        cm = cls_ids == c
        cb, cs = boxes_xyxy[cm], max_scores[cm]
        idx = _nms_single_class(cb, cs, iou_threshold)
        kept_b.append(cb[idx])
        kept_s.append(cs[idx])
        kept_c.append(np.full(idx.size, c, dtype=np.int64))
    out_b = np.concatenate(kept_b, axis=0)
    out_s = np.concatenate(kept_s, axis=0)
    out_c = np.concatenate(kept_c, axis=0)
    if out_s.size > max_det:
        top = np.argsort(out_s)[::-1][:max_det]
        out_b, out_s, out_c = out_b[top], out_s[top], out_c[top]
    return out_b, out_s, out_c


def _letterbox(img: Image.Image, target_w: int, target_h: int) -> tuple[np.ndarray, float, float, float]:
    ow, oh = img.size
    scale = min(target_w / float(ow), target_h / float(oh))
    nw = max(1, int(round(ow * scale)))
    nh = max(1, int(round(oh * scale)))
    resized = img.resize((nw, nh), Image.Resampling.BILINEAR)
    pad_x = int(round((target_w - nw) * 0.5))
    pad_y = int(round((target_h - nh) * 0.5))
    canvas = np.full((target_h, target_w, 3), 114, dtype=np.uint8)
    canvas[pad_y : pad_y + nh, pad_x : pad_x + nw, :] = np.asarray(resized, dtype=np.uint8)
    tensor = (canvas.transpose(2, 0, 1).astype(np.float32) / 255.0)[np.newaxis, :, :, :]
    return tensor, scale, float(pad_x), float(pad_y)


def _relative_position(cx: int, cy: int, screen_w: int, screen_h: int) -> str:
    horiz = "left" if cx < screen_w / 3.0 else ("right" if cx > screen_w * 2.0 / 3.0 else "center")
    vert = "top" if cy < screen_h / 3.0 else ("bottom" if cy > screen_h * 2.0 / 3.0 else "middle")
    if horiz == "center" and vert == "middle":
        return "center of the screen"
    return f"{vert}-{horiz}"


class SeyalUIScreenDetector:
    """Offline ONNX UI element detector returning pixel bounds & center click targets."""

    def __init__(
        self,
        artifacts_dir: str | Path,
        conf_threshold: float | None = None,
        iou_threshold: float | None = None,
        intra_op_num_threads: int = 4,
    ) -> None:
        base = Path(artifacts_dir)
        meta = json.loads((base / "model_meta.json").read_text(encoding="utf-8"))
        self.classes: list[str] = meta["classes"]
        self.conf_threshold = float(conf_threshold if conf_threshold is not None else meta.get("conf_threshold", 0.35))
        self.iou_threshold = float(iou_threshold if iou_threshold is not None else meta.get("iou_threshold", 0.45))

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = intra_op_num_threads
        opts.inter_op_num_threads = 1
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        self.session = ort.InferenceSession(
            str(base / "seyal_ui_screen_detector.onnx"),
            sess_options=opts,
            providers=["CPUExecutionProvider"],
        )
        inp = self.session.get_inputs()[0]
        self.input_name = inp.name
        shape = inp.shape
        self.input_height = int(shape[2]) if len(shape) >= 4 and isinstance(shape[2], int) else int(meta["input_height"])
        self.input_width = int(shape[3]) if len(shape) >= 4 and isinstance(shape[3], int) else int(meta["input_width"])

    def detect(self, image_or_path: str | Path | Image.Image | np.ndarray) -> list[dict[str, Any]]:
        if isinstance(image_or_path, (str, Path)):
            img = Image.open(image_or_path).convert("RGB")
        elif isinstance(image_or_path, np.ndarray):
            img = Image.fromarray(image_or_path).convert("RGB")
        else:
            img = image_or_path.convert("RGB")
        orig_w, orig_h = img.size
        tensor, scale, pad_x, pad_y = _letterbox(img, self.input_width, self.input_height)
        raw_out = self.session.run(None, {self.input_name: tensor})[0]
        boxes, scores, cls_ids = _decode_yolov8(raw_out, self.conf_threshold, self.iou_threshold)

        results: list[dict[str, Any]] = []
        for idx, (box, score, cid) in enumerate(zip(boxes, scores, cls_ids, strict=False), start=1):
            x1 = int(round(max(0.0, min(float(orig_w), (float(box[0]) - pad_x) / scale))))
            y1 = int(round(max(0.0, min(float(orig_h), (float(box[1]) - pad_y) / scale))))
            x2 = int(round(max(0.0, min(float(orig_w), (float(box[2]) - pad_x) / scale))))
            y2 = int(round(max(0.0, min(float(orig_h), (float(box[3]) - pad_y) / scale))))
            w, h = x2 - x1, y2 - y1
            if w <= 2 or h <= 2:
                continue
            cx, cy = x1 + w // 2, y1 + h // 2
            results.append(
                {
                    "element_id": f"vis-{idx}",
                    "element_type": self.classes[int(cid)],
                    "x": x1,
                    "y": y1,
                    "width": w,
                    "height": h,
                    "center": (cx, cy),
                    "relative_position": _relative_position(cx, cy, orig_w, orig_h),
                    "confidence": round(float(score), 4),
                }
            )
        results.sort(key=lambda d: d["confidence"], reverse=True)
        return results
