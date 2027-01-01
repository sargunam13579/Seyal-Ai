"""Lazy, thread-safe registry for Seyal AI's 5 bundled local ONNX models.

All models run 100% offline on CPU with zero PyTorch dependency (~12.34 MB total).
If onnxruntime or a model artifact is missing, getters log once and return None gracefully.
"""

from __future__ import annotations

import threading
from typing import Any

from seyal_ai.utils.logging import get_logger

from .paths import resolve_models_dir

log = get_logger("models")

_LOCK = threading.Lock()
_CACHE: dict[str, Any] = {}
_FAILED: set[str] = set()


def _load_singleton(key: str, subdir: str, factory: Any) -> Any | None:
    if key in _CACHE:
        return _CACHE[key]
    if key in _FAILED:
        return None
    with _LOCK:
        if key in _CACHE:
            return _CACHE[key]
        if key in _FAILED:
            return None
        model_dir = resolve_models_dir() / subdir
        if not model_dir.is_dir():
            log.warning("Local ONNX model directory missing for '%s': %s", key, model_dir)
            _FAILED.add(key)
            return None
        try:
            instance = factory(model_dir)
            _CACHE[key] = instance
            log.info("Loaded local ONNX model '%s' from %s", key, model_dir)
            return instance
        except Exception as err:
            log.warning("Failed to load local ONNX model '%s': %s", key, err)
            _FAILED.add(key)
            return None


def get_intent_router() -> Any | None:
    def _factory(d: Any) -> Any:
        from .intent_router import SeyalIntentRouter

        return SeyalIntentRouter(d)

    return _load_singleton("intent_router", "intent_router", _factory)


def get_task_splitter() -> Any | None:
    def _factory(d: Any) -> Any:
        from .task_splitter import SeyalTaskSplitterShortcut

        return SeyalTaskSplitterShortcut(d)

    return _load_singleton("task_splitter_shortcut", "task_splitter_shortcut", _factory)


def get_safety_guard() -> Any | None:
    def _factory(d: Any) -> Any:
        from .safety_guard import SeyalCommandSafetyGuard

        return SeyalCommandSafetyGuard(d)

    return _load_singleton("command_safety_guard", "command_safety_guard", _factory)


def get_wake_word_spotter() -> Any | None:
    def _factory(d: Any) -> Any:
        from .wake_word_spotter import SeyalWakeWordSpotter

        return SeyalWakeWordSpotter(d)

    return _load_singleton("wake_word_spotter", "wake_word_spotter", _factory)


def get_ui_screen_detector() -> Any | None:
    def _factory(d: Any) -> Any:
        from .ui_screen_detector import SeyalUIScreenDetector

        return SeyalUIScreenDetector(d)

    return _load_singleton("ui_screen_detector", "ui_screen_detector", _factory)


def get_local_models_status() -> dict[str, bool]:
    """Ensure all 5 local ONNX models are loaded and report availability."""
    return {
        "intent_router": get_intent_router() is not None,
        "task_splitter_shortcut": get_task_splitter() is not None,
        "command_safety_guard": get_safety_guard() is not None,
        "wake_word_spotter": get_wake_word_spotter() is not None,
        "ui_screen_detector": get_ui_screen_detector() is not None,
    }


__all__ = [
    "get_intent_router",
    "get_local_models_status",
    "get_safety_guard",
    "get_task_splitter",
    "get_ui_screen_detector",
    "get_wake_word_spotter",
    "resolve_models_dir",
]
