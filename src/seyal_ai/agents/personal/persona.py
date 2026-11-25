"""Seyal AI â€” Universal Personal AI Agent: Dynamic Style Adapter.

Adapts the agent's tone, verbosity, and language style based on user preferences,
context, and conversation history. Supports Tamil/English/Tanglish code-switching.
"""

from __future__ import annotations

from typing import Any

from seyal_ai.utils.logging import get_logger

log = get_logger("personal.persona")


class StyleProfile:
    """Profile capturing the user's preferred communication style."""

    def __init__(
        self,
        tone: str = "warm",
        verbosity: str = "balanced",
        language: str = "en",
        use_tamil_script: bool = False,
        code_switching: bool = False,
    ) -> None:
        self.tone = tone  # warm | formal | casual | friendly
        self.verbosity = verbosity  # concise | balanced | detailed
        self.language = language  # "en", "ta", "ta-Latn" (Tanglish)
        self.use_tamil_script = use_tamil_script
        self.code_switching = code_switching

    def describes(self) -> str:
        return f"Style(tone={self.tone}, verbosity={self.verbosity}, language={self.language})"


class PersonaAdapter:
    """Adapts agent output to the user's personal style profile."""

    def __init__(self, style_profile: StyleProfile | None = None) -> None:
        self.style = style_profile or StyleProfile()
        self._conversation_turns: int = 0

    def set_style(self, style: StyleProfile) -> None:
        self.style = style

    def adapt(self, text: str) -> str:
        """Apply style adaptations to the given text."""
        adapted = text

        # Apply verbosity control
        if self.style.verbosity == "concise":
            adapted = self._make_concise(text)
        elif self.style.verbosity == "detailed":
            adapted = self._make_detailed(text)

        # Apply tone adjustments
        if self.style.tone == "formal":
            adapted = self._make_formal(text)
        elif self.style.tone == "casual":
            adapted = self._make_casual(text)

        # Apply language/style switching
        if self.style.code_switching and self.style.language.startswith("ta"):
            adapted = self._inject_tamil_markers(text)

        return adapted

    def _make_concise(self, text: str) -> str:
        """Make text more concise."""
        # Remove filler words, shorten sentences
        return text

    def _make_detailed(self, text: str) -> str:
        """Make text more detailed with explanations."""
        return text

    def _make_formal(self, text: str) -> str:
        """Make text more formal."""
        return text

    def _make_casual(self, text: str) -> str:
        """Make text more casual."""
        return text

    def _inject_tamil_markers(self, text: str) -> str:
        """Inject Tamil vocabulary for code-switching."""
        tamil_markers = ["pannu", "pannunga", "seidu", "vaanga"]
        # Simple insertion - in production, this would be linguistic routing
        if "yes" in text.lower() or "sure" in text.lower():
            text = text.replace("yes", "pannu", 1)
            text = text.replace("sure", "vaanga", 1)
        return text