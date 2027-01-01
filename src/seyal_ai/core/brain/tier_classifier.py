"""Seyal AI — Brain Model Tier Classifier."""

from __future__ import annotations

from seyal_ai.llm.providers.base import ModelTier

COMPLEX_KEYWORDS = [
    "plan",
    "analyze",
    "explain",
    "compare",
    "summarize",
    "write",
    "create",
    "design",
    "debug",
    "help me",
    "step by step",
    "how to",
    "why",
]


def classify_model_tier(user_input: str) -> ModelTier:
    """Select model tier via local ONNX Intent Router with keyword fallback."""
    try:
        from seyal_ai.models import get_intent_router

        local_router = get_intent_router()
        if local_router is not None:
            pred = local_router.predict(user_input)
            tier_str = str(pred.get("complexity_tier", "")).upper()
            conf = float(pred.get("complexity_confidence", 0.0))
            if conf >= 0.70 and tier_str in ("SMART", "FAST"):
                return ModelTier.SMART if tier_str == "SMART" else ModelTier.FAST
    except Exception:
        pass

    input_lower = user_input.lower()
    if any(kw in input_lower for kw in COMPLEX_KEYWORDS):
        return ModelTier.SMART
    return ModelTier.FAST
