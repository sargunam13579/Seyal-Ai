"""Artifact path resolver for bundled local ONNX models.

Supports:
  1. Explicit SEYAL_MODELS_DIR environment override
  2. PyInstaller frozen bundle (sys._MEIPASS / "models")
  3. Repository root (<repo>/models)
"""

from __future__ import annotations

import os
import sys
from pathlib import Path


def resolve_models_dir() -> Path:
    env_override = os.environ.get("SEYAL_MODELS_DIR")
    if env_override:
        return Path(env_override)
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        bundled = Path(meipass) / "models"
        if bundled.exists():
            return bundled
    return Path(__file__).resolve().parents[3] / "models"
