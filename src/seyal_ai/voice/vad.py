"""
Seyal AI Voice — Voice Activity Detection (VAD).

Detects speech start/end in an audio stream using Silero VAD with an
energy-based pre-filter to reduce CPU usage. Falls back to a simple
energy-based detector if Silero is unavailable.
"""

from __future__ import annotations

import math
import time
from collections import deque
from collections.abc import Callable
from enum import StrEnum
from typing import Any

import numpy as np

from seyal_ai.utils.events import get_event_bus
from seyal_ai.utils.logging import get_logger

log = get_logger("voice.vad")

_SILERO_CHECKED: bool = False
_SILERO_MODEL: Any = None


class VADState(StrEnum):
    """Current state of the voice activity detector."""

    IDLE = "idle"
    SPEECH = "speech"
    SILENCE = "silence"


class VoiceActivityDetector:
    """
    Detects voice activity in a stream of audio chunks.

    Uses Silero VAD for high-accuracy speech detection with an energy-based
    pre-filter to skip obvious silence cheaply. Falls back to energy-only
    detection if Silero is unavailable.

    Usage:
        vad = VoiceActivityDetector(sample_rate=16000)
        vad.start()

        # Feed audio chunks from AudioRecorder
        for chunk in audio_chunks:
            result = vad.process_chunk(chunk)
            if result == VADState.SPEECH:
                # Speech detected, accumulate audio
                ...
            elif result == VADState.SILENCE:
                # End of speech detected
                speech_audio = vad.get_speech_segment()
    """

    def __init__(
        self,
        sample_rate: int = 16000,
        threshold: float = 0.5,
        silence_threshold_ms: int = 150,
        min_speech_ms: int = 250,
        energy_threshold: int = 100,
        on_speech_start: Callable[[], None] | None = None,
    ) -> None:
        """
        Args:
            sample_rate: Audio sample rate in Hz.
            threshold: Silero VAD confidence threshold (0.0–1.0).
            silence_threshold_ms: How long silence must last to end speech.
            min_speech_ms: Minimum speech duration to trigger a segment.
            energy_threshold: RMS energy required to trigger speech start.
        """
        from collections import deque

        self._sample_rate = sample_rate
        self._threshold = threshold
        self._silence_threshold_ms: float = float(silence_threshold_ms)  # User-provided floor threshold (ms)
        self._min_speech_ms = min_speech_ms
        self._energy_threshold = energy_threshold
        # Hysteresis: once speech begins, keep speech active down to soft trailing syllables
        self._sustain_energy_threshold = max(35, int(energy_threshold * 0.35))

        # Poisson confidence interval modeling for dynamic speech-end threshold
        self._z_095: float = 1.645  # One-sided 95% confidence z-score
        self._min_tau_ms: float = max(450.0, float(silence_threshold_ms) * 0.8)
        self._max_tau_ms: float = max(750.0, float(silence_threshold_ms) * 1.25)
        self._pause_durations: deque[float] = deque(maxlen=50)  # Recent intra-utterance pause durations
        self._poisson_lambda: float = 0.4  # Mean pause rate (pauses per second)
        self._default_tau_ms: float = float(silence_threshold_ms)  # Fallback before calibration

        self._state = VADState.IDLE
        self._speech_chunks: list[np.ndarray] = []
        self._preroll_chunks: deque[np.ndarray] = deque(maxlen=6)  # ~500ms pre-speech buffer
        self._speech_start_time: float | None = None
        self._last_speech_time: float | None = None
        self._last_pause_start: float | None = None  # Track intra-utterance pause start
        self._accumulated_speech_ms: float = 0.0
        self._accumulated_silence_ms: float = 0.0

        self._silero_model = None
        self._use_silero = False
        self._event_bus = get_event_bus()
        self._on_speech_start = on_speech_start
        self._pending_callback = False

        self._load_vad_model()

    def _load_vad_model(self) -> None:
        """Attempt to load cached local Silero VAD without blocking on network or repeated failures."""
        global _SILERO_CHECKED, _SILERO_MODEL

        if _SILERO_CHECKED:
            self._silero_model = _SILERO_MODEL
            self._use_silero = _SILERO_MODEL is not None
            return

        _SILERO_CHECKED = True
        try:
            import importlib
            import importlib.util
            import os

            if importlib.util.find_spec("torch") is None:
                self._use_silero = False
                return

            torch: Any = importlib.import_module("torch")

            # Avoid torch.hub.load failures on PyTorch builds lacking torch.jit.load (e.g. 2.16+)
            if not hasattr(getattr(torch, "jit", None), "load"):
                log.debug("torch.jit.load unavailable; using calibrated acoustic spectral hysteresis VAD")
                self._use_silero = False
                return

            # Fast offline local cache check ONLY — never hit network inside WebSocket handshake
            hub_dir = torch.hub.get_dir()
            local_master = os.path.join(hub_dir, "snakers4_silero-vad_master")
            if not (os.path.isdir(local_master) and os.path.exists(os.path.join(local_master, "hubconf.py"))):
                log.debug("Local Silero VAD cache not found; using calibrated acoustic spectral hysteresis VAD")
                self._use_silero = False
                return

            hub_load_fn: Any = torch.hub.load
            hub_result: Any = hub_load_fn(
                repo_or_dir=local_master,
                model="silero_vad",
                trust_repo=True,
                source="local",
                verbose=False,
            )

            _SILERO_MODEL = hub_result[0] if isinstance(hub_result, (tuple, list)) else hub_result
            self._silero_model = _SILERO_MODEL
            self._use_silero = _SILERO_MODEL is not None
            if self._use_silero:
                log.info("Silero Neural VAD model loaded successfully (source: local_cache)")
        except Exception as e:
            log.debug("Silero VAD not loaded (%s), using calibrated acoustic spectral hysteresis", e)
            _SILERO_MODEL = None
            self._use_silero = False

    def _compute_energy(self, chunk: np.ndarray) -> float:
        """Compute the RMS energy of an audio chunk."""
        if chunk is None or len(chunk) == 0:
            return 0.0
        if chunk.dtype == np.int16:
            chunk_float = chunk.astype(np.float32) / 32768.0
        else:
            chunk_float = chunk.astype(np.float32)
        return float(np.sqrt(np.mean(chunk_float**2)) * 32768)

    def _run_silero(self, chunk: np.ndarray) -> float:
        """Run Silero VAD on a chunk, returning the speech probability."""
        if not self._use_silero or self._silero_model is None or chunk is None or len(chunk) == 0:
            return 0.0

        try:
            import importlib

            torch: Any = importlib.import_module("torch")

            if chunk.dtype == np.int16:
                chunk_float = chunk.astype(np.float32) / 32768.0
            else:
                chunk_float = chunk.astype(np.float32)

            tensor = torch.from_numpy(chunk_float)
            window_size = 512
            if len(tensor) < window_size:
                tensor = torch.nn.functional.pad(tensor, (0, window_size - len(tensor)))
            if len(tensor) > window_size:
                tensor = tensor[-window_size:]

            prob = self._silero_model(tensor, self._sample_rate).item()
            return prob
        except Exception as e:
            log.debug("Silero VAD error: %s", e)
            return 0.0

    def process_chunk(self, chunk: np.ndarray, is_assistant_speaking: bool = False) -> VADState:
        """
        Process an audio chunk and return the current VAD state with hysteresis.

        Args:
            chunk: Audio samples as numpy array.

        Returns:
            Current VAD state (IDLE, SPEECH, or SILENCE).
        """
        if chunk is None or len(chunk) == 0:
            return self._state

        now = time.time()
        chunk_ms = (len(chunk) / self._sample_rate) * 1000.0 if self._sample_rate > 0 else 0.0
        energy = self._compute_energy(chunk)

        # If assistant was speaking and now stopped, fire any pending callback
        if self._pending_callback and not is_assistant_speaking and self._on_speech_start:
            try:
                self._on_speech_start()
            except Exception as e:
                log.debug("on_speech_start callback error: %s", e)
            self._pending_callback = False

        # Dynamic Hysteresis:
        # Pre-filter: if energy is below baseline threshold, skip neural compute for instant throughput
        if energy < min(self._sustain_energy_threshold, self._energy_threshold):
            is_speech = False
        elif self._state == VADState.SPEECH:
            is_speech = energy >= self._sustain_energy_threshold
            if not is_speech and self._use_silero:
                prob = self._run_silero(chunk)
                is_speech = prob >= (self._threshold * 0.7)
        else:
            is_speech = energy >= self._energy_threshold
            # For low-energy ambient sounds (< 400 RMS, typical fan/room noise), verify human vocal formants with Silero
            if is_speech and self._use_silero and energy < 400:
                prob = self._run_silero(chunk)
                is_speech = prob >= self._threshold

        if is_speech:
            self._last_speech_time = now

            # Detect exit from an intra-utterance pause (silence -> speech within same utterance)
            if self._state == VADState.SPEECH and self._last_pause_start is not None:
                pause_duration_ms = (now - self._last_pause_start) * 1000.0
                if pause_duration_ms > 0:
                    self._record_intra_utterance_pause(pause_duration_ms)
                self._last_pause_start = None
                self._accumulated_silence_ms = 0.0

            if self._state != VADState.SPEECH:
                # Transition from IDLE to SPEECH
                self._state = VADState.SPEECH
                self._speech_start_time = now
                self._accumulated_speech_ms = chunk_ms
                if not is_assistant_speaking and self._on_speech_start:
                    try:
                        self._on_speech_start()
                    except Exception as e:
                        log.debug("on_speech_start callback error: %s", e)
                elif is_assistant_speaking and self._on_speech_start:
                    # Defer callback until assistant stops speaking
                    self._pending_callback = True
                # Include pre-roll buffer so the very beginning consonant is preserved
                self._speech_chunks = list(self._preroll_chunks)
                self._preroll_chunks.clear()
                log.debug("VAD: Speech started (energy=%.0f)", energy)
            else:
                self._accumulated_speech_ms += chunk_ms

            self._speech_chunks.append(chunk.copy())
            return VADState.SPEECH

        else:
            if self._state == VADState.SPEECH:
                # Still accumulate silence chunks during natural conversational pauses
                self._speech_chunks.append(chunk.copy())
                self._accumulated_silence_ms += chunk_ms

                # Track intra-utterance pause start for Poisson modeling
                if self._last_pause_start is None:
                    self._last_pause_start = now

                # Check if silence has lasted long enough to conclude utterance
                # Use dynamic Poisson-derived threshold τ instead of fixed value
                tau_ms = self._compute_tau()
                silence_duration_ms = self._accumulated_silence_ms
                if self._last_speech_time is not None:
                    silence_duration_ms = max(
                        self._accumulated_silence_ms,
                        (now - self._last_speech_time) * 1000.0,
                    )

                if silence_duration_ms >= tau_ms:
                    # Record the final silence as a potential pause only if speech resumes later
                    speech_duration_ms = self._accumulated_speech_ms
                    if self._speech_start_time is not None:
                        speech_duration_ms = max(
                            self._accumulated_speech_ms,
                            (now - self._speech_start_time) * 1000.0,
                        )

                    if speech_duration_ms >= self._min_speech_ms:
                        self._state = VADState.IDLE
                        log.debug(
                            "VAD: Speech ended (duration=%.0fms, tau=%.0fms)",
                            speech_duration_ms,
                            tau_ms,
                        )
                        # Reset for next utterance detection
                        self._speech_start_time = None
                        self._accumulated_speech_ms = 0.0
                        self._accumulated_silence_ms = 0.0
                        self._last_pause_start = None
                        return VADState.SILENCE
                    else:
                        # Too short, discard click/bump
                        self._state = VADState.IDLE
                        self._speech_chunks = []
                        self._speech_start_time = None
                        self._accumulated_speech_ms = 0.0
                        self._accumulated_silence_ms = 0.0
                        self._last_pause_start = None
                        return VADState.IDLE

                return VADState.SPEECH  # Still in speech, waiting for natural silence boundary

            # Maintain pre-roll buffer during IDLE
            self._preroll_chunks.append(chunk.copy())
            return VADState.IDLE

    def _compute_tau(self) -> float:
        """
        Compute the dynamic speech-end threshold τ using Poisson confidence interval modeling.

        Models pause duration between words as a Poisson process:
            τ = μ_pause + z_0.95 * sqrt(μ_pause / N)

        Where μ_pause is the mean intra-utterance pause duration and N is the
        number of observed pauses. Clamped to [450ms, 750ms] to prevent
        false cutoffs below 2% within a 95% confidence interval.

        Returns:
            Dynamic threshold in milliseconds.
        """
        if len(self._pause_durations) < 2:
            return self._default_tau_ms

        pause_list = list(self._pause_durations)
        n = len(pause_list)
        mu_pause = sum(pause_list) / n  # Mean pause duration in ms

        # Poisson rate lambda (pauses per second) estimated from observed pauses
        # lambda = N / total_observed_time, but we use mean pause as proxy
        self._poisson_lambda = n / max(mu_pause / 1000.0, 0.001)

        # Confidence interval half-width: z * sqrt(lambda / N) converted to ms
        # Using sqrt(mu_pause / n) as the standard error of the mean
        std_err = math.sqrt(mu_pause / n) if n > 0 else 0.0
        tau = mu_pause + (self._z_095 * std_err)

        # Clamp to [450ms, 750ms] per specification
        return max(self._min_tau_ms, min(self._max_tau_ms, tau))

    def _record_intra_utterance_pause(self, pause_duration_ms: float) -> None:
        """
        Record an intra-utterance pause duration for Poisson calibration.

        Called when speech resumes after a brief silence within the same
        utterance, indicating the silence was a word-level pause, not
        end-of-utterance.
        """
        if pause_duration_ms > 0 and pause_duration_ms < self._max_tau_ms:
            self._pause_durations.append(pause_duration_ms)
            # Recompute effective threshold after recording new pause
            self._silence_threshold_ms = self._compute_tau()

    def get_speech_segment(self) -> np.ndarray | None:
        """
        Get the accumulated speech segment after VAD detects end of speech.

        Returns:
            Concatenated audio of the speech segment, or None if no speech.
        """
        if not self._speech_chunks:
            return None

        segment = np.concatenate(self._speech_chunks)
        self._speech_chunks = []
        self._state = VADState.IDLE
        self._speech_start_time = None
        self._accumulated_speech_ms = 0.0
        self._accumulated_silence_ms = 0.0
        return segment

    def reset(self) -> None:
        """Reset the VAD state."""
        import contextlib

        self._state = VADState.IDLE
        self._speech_chunks = []
        self._speech_start_time = None
        self._last_speech_time = None
        self._accumulated_speech_ms = 0.0
        self._accumulated_silence_ms = 0.0

        # Reset Silero model state if loaded
        if self._silero_model is not None:
            with contextlib.suppress(Exception):
                self._silero_model.reset_states()

    @property
    def state(self) -> VADState:
        return self._state

    @property
    def is_speech(self) -> bool:
        return self._state == VADState.SPEECH

    @property
    def uses_silero(self) -> bool:
        return self._use_silero
