"""
Seyal AI — Native Python Direct Audio Bridge (16kHz Mic In / 24kHz Speaker Out).

Bypasses Chromium/Electron WebRTC/AudioContext autoplay restrictions on Windows
by opening the system microphone and speaker directly via ``sounddevice``.

Features:
- 16kHz mono int16 PCM mic capture -> ``asyncio.Queue`` for Gemini Live.
- 24kHz mono int16 PCM speaker playback on a dedicated writer thread (50ms slices
  for instant ``<50ms`` barge-in flush).
- Half-duplex EchoGuard when ``interrupt_enabled`` is False (with 350ms room-decay tail).
- Real-time NumPy FFT formant viseme estimation (``level``, ``openness``, ``width``)
  for 3D Holographic Face lip-sync.
"""

from __future__ import annotations

import asyncio
import contextlib
import queue
import threading
import time
from collections.abc import Callable
from typing import Any

import numpy as np

from seyal_ai.utils.logging import get_logger

log = get_logger("voice.native_audio")

MIC_SAMPLE_RATE = 16000
SPEAKER_SAMPLE_RATE = 24000
MIC_BLOCK_SIZE = 1024
SPEAKER_SLICE_BYTES = 2400  # 50ms at 24kHz mono int16 (1200 samples * 2 bytes)
ECHO_TAIL_SEC = 0.35
TELEMETRY_INTERVAL_SEC = 0.04  # ~25Hz HUD updates

_LEVEL_FLOOR = 60.0
_LEVEL_FULL = 2600.0
_FFT_WIN = 1024


def list_audio_devices() -> dict[str, Any]:
    """Return available system microphone and speaker devices via sounddevice."""
    try:
        import sounddevice as sd

        devs = sd.query_devices()
        defaults = sd.default.device
        def_in = int(defaults[0]) if isinstance(defaults, (list, tuple)) and defaults[0] is not None else None
        def_out = int(defaults[1]) if isinstance(defaults, (list, tuple)) and len(defaults) > 1 and defaults[1] is not None else None

        inputs: list[dict[str, Any]] = []
        outputs: list[dict[str, Any]] = []
        for idx, d in enumerate(devs):
            name = str(d.get("name") or f"Device {idx}")
            sr = float(d.get("default_samplerate") or 44100.0)
            if int(d.get("max_input_channels") or 0) > 0:
                inputs.append({"index": idx, "name": name, "default_samplerate": sr})
            if int(d.get("max_output_channels") or 0) > 0:
                outputs.append({"index": idx, "name": name, "default_samplerate": sr})

        return {
            "inputs": inputs,
            "outputs": outputs,
            "default_input": def_in,
            "default_output": def_out,
        }
    except Exception as exc:
        log.debug("Could not enumerate native audio devices: %s", exc)
        return {"inputs": [], "outputs": [], "default_input": None, "default_output": None}


def pcm16_level(samples: np.ndarray) -> float:
    """Map int16 PCM samples to a normalized 0.0..1.0 loudness level."""
    try:
        arr = np.asarray(samples, dtype=np.float32).reshape(-1)
        if arr.size == 0:
            return 0.0
        rms = float(np.sqrt(np.mean(arr * arr)))
    except Exception:
        return 0.0
    if rms <= _LEVEL_FLOOR:
        return 0.0
    return min(1.0, (rms - _LEVEL_FLOOR) / (_LEVEL_FULL - _LEVEL_FLOOR))


def extract_viseme_frame(samples: np.ndarray, sr: int = SPEAKER_SAMPLE_RATE) -> dict[str, float]:
    """Estimate mouth openness & lip width from one 24kHz int16 PCM slice via FFT bands."""
    level = pcm16_level(samples)
    if level <= 0.0:
        return {"level": 0.0, "openness": 0.0, "width": 0.5}
    try:
        arr = np.asarray(samples, dtype=np.float32).reshape(-1)
        if arr.size < _FFT_WIN:
            arr = np.concatenate([arr, np.zeros(_FFT_WIN - arr.size, dtype=np.float32)])
        else:
            arr = arr[:_FFT_WIN]
        win = np.hanning(_FFT_WIN).astype(np.float32)
        centered = (arr - float(np.mean(arr))) * win
        mag = np.abs(np.fft.rfft(centered))
        freqs = np.fft.rfftfreq(_FFT_WIN, 1.0 / sr)

        f1_low = float(mag[(freqs >= 150) & (freqs < 450)].sum())
        f1_high = float(mag[(freqs >= 450) & (freqs < 1100)].sum())
        f2_back = float(mag[(freqs >= 600) & (freqs < 1300)].sum())
        f2_front = float(mag[(freqs >= 1700) & (freqs < 3200)].sum())
        hiss = float(mag[(freqs >= 3800) & (freqs < 8000)].sum())

        openness = f1_high / (f1_low + f1_high + 1e-6)
        raw_width = (f2_front - f2_back) / (f2_front + f2_back + 1e-6)
        raw_width *= (1.0 - openness) ** 0.8
        fric_ratio = hiss / (f1_low + f1_high + f2_back + f2_front + hiss + 1e-6)
        openness *= 1.0 - 0.65 * min(1.0, fric_ratio * 2.5)
        width_01 = 0.5 + 0.5 * float(max(-1.0, min(1.0, raw_width)))
        return {
            "level": round(float(max(0.0, min(1.0, level))), 3),
            "openness": round(float(max(0.0, min(1.0, openness))), 3),
            "width": round(width_01, 3),
        }
    except Exception:
        return {"level": round(level, 3), "openness": round(level, 3), "width": 0.5}


def _silent_viseme() -> dict[str, float]:
    return {"level": 0.0, "openness": 0.0, "width": 0.5}


class NativeAudioBridge:
    """Manages full-duplex local microphone input and speaker output for Gemini Live."""

    def __init__(
        self,
        loop: asyncio.AbstractEventLoop,
        input_device: int | None = None,
        output_device: int | None = None,
        interrupt_enabled: bool = False,
        on_telemetry: Callable[[dict[str, Any]], None] | None = None,
        input_stream_factory: Callable[..., Any] | None = None,
        output_stream_factory: Callable[..., Any] | None = None,
    ) -> None:
        self._loop = loop
        self._input_device = input_device
        self._output_device = output_device
        self._interrupt_enabled = bool(interrupt_enabled)
        self._on_telemetry = on_telemetry
        self._input_stream_factory = input_stream_factory
        self._output_stream_factory = output_stream_factory

        self.pcm_in_queue: asyncio.Queue[bytes] = asyncio.Queue(maxsize=48)
        self._out_queue: queue.Queue[bytes | None] = queue.Queue(maxsize=256)

        self._in_stream: Any | None = None
        self._out_stream: Any | None = None
        self._play_thread: threading.Thread | None = None

        self._running = False
        self._muted = False
        self._is_speaking = False
        self._last_speak_end: float = 0.0
        self._last_telemetry_ts: float = 0.0

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def is_speaking(self) -> bool:
        return self._is_speaking

    @property
    def is_muted(self) -> bool:
        return self._muted

    def set_muted(self, muted: bool) -> None:
        self._muted = bool(muted)
        if self._muted:
            self._emit_telemetry(mic=0.0, speaking=self._is_speaking, viseme=_silent_viseme(), force=True)

    def set_interrupt_enabled(self, enabled: bool) -> None:
        self._interrupt_enabled = bool(enabled)

    def _emit_telemetry(
        self,
        mic: float,
        speaking: bool,
        viseme: dict[str, float],
        force: bool = False,
    ) -> None:
        if self._on_telemetry is None:
            return
        now = time.monotonic()
        if not force and (now - self._last_telemetry_ts) < TELEMETRY_INTERVAL_SEC:
            return
        self._last_telemetry_ts = now
        with contextlib.suppress(Exception):
            self._on_telemetry({"mic": round(float(mic), 3), "speaking": bool(speaking), "viseme": viseme})

    def _enqueue_pcm_in(self, payload: bytes) -> None:
        try:
            self.pcm_in_queue.put_nowait(payload)
        except asyncio.QueueFull:
            with contextlib.suppress(asyncio.QueueEmpty):
                self.pcm_in_queue.get_nowait()
            with contextlib.suppress(asyncio.QueueFull):
                self.pcm_in_queue.put_nowait(payload)

    def _mic_callback(
        self,
        indata: np.ndarray,
        frames: int,
        time_info: Any,
        status: Any,
    ) -> None:
        if not self._running:
            return
        in_echo_tail = (not self._interrupt_enabled) and (
            self._is_speaking or (time.monotonic() - self._last_speak_end) < ECHO_TAIL_SEC
        )
        if self._muted or in_echo_tail:
            if self._muted:
                self._emit_telemetry(mic=0.0, speaking=self._is_speaking, viseme=_silent_viseme())
            return

        lvl = pcm16_level(indata)
        raw_bytes = bytes(np.asarray(indata, dtype=np.int16).tobytes())
        with contextlib.suppress(RuntimeError):
            self._loop.call_soon_threadsafe(self._enqueue_pcm_in, raw_bytes)
        self._emit_telemetry(mic=lvl, speaking=False, viseme=_silent_viseme())

    def _playback_loop(self) -> None:
        was_speaking = False
        while self._running:
            try:
                item = self._out_queue.get(timeout=0.12)
            except queue.Empty:
                if was_speaking:
                    was_speaking = False
                    self._is_speaking = False
                    self._last_speak_end = time.monotonic()
                    self._emit_telemetry(mic=0.0, speaking=False, viseme=_silent_viseme(), force=True)
                continue

            if item is None:
                break

            arr = np.frombuffer(item, dtype=np.int16)
            if arr.size == 0:
                continue

            was_speaking = True
            self._is_speaking = True
            vis = extract_viseme_frame(arr, sr=SPEAKER_SAMPLE_RATE)
            self._emit_telemetry(mic=0.0, speaking=True, viseme=vis, force=True)

            stream = self._out_stream
            if stream is not None:
                try:
                    stream.write(arr.reshape(-1, 1))
                except Exception as exc:
                    log.debug("Native speaker write notice: %s", exc)

        self._is_speaking = False
        self._last_speak_end = time.monotonic()

    def start(self) -> None:
        """Open microphone input and speaker output streams."""
        if self._running:
            return
        in_stream = None
        out_stream = None
        try:
            if self._input_stream_factory is not None:
                in_stream = self._input_stream_factory(
                    samplerate=MIC_SAMPLE_RATE,
                    channels=1,
                    dtype="int16",
                    blocksize=MIC_BLOCK_SIZE,
                    device=self._input_device,
                    callback=self._mic_callback,
                )
            else:
                import sounddevice as sd

                in_stream = sd.InputStream(
                    samplerate=MIC_SAMPLE_RATE,
                    channels=1,
                    dtype="int16",
                    blocksize=MIC_BLOCK_SIZE,
                    device=self._input_device,
                    callback=self._mic_callback,
                )

            if self._output_stream_factory is not None:
                out_stream = self._output_stream_factory(
                    samplerate=SPEAKER_SAMPLE_RATE,
                    channels=1,
                    dtype="int16",
                    device=self._output_device,
                )
            else:
                import sounddevice as sd

                out_stream = sd.OutputStream(
                    samplerate=SPEAKER_SAMPLE_RATE,
                    channels=1,
                    dtype="int16",
                    device=self._output_device,
                )

            self._in_stream = in_stream
            self._out_stream = out_stream
            self._running = True

            out_stream.start()
            in_stream.start()

            self._play_thread = threading.Thread(
                target=self._playback_loop,
                name="seyal-native-audio-out",
                daemon=True,
            )
            self._play_thread.start()
            log.info(
                "NativeAudioBridge started (in_dev=%s out_dev=%s interrupt=%s)",
                self._input_device,
                self._output_device,
                self._interrupt_enabled,
            )
        except Exception as exc:
            self._running = False
            self._in_stream = None
            self._out_stream = None
            for s in (in_stream, out_stream):
                if s is not None:
                    with contextlib.suppress(Exception):
                        s.stop()
                    with contextlib.suppress(Exception):
                        s.close()
            raise RuntimeError(f"Could not open native audio streams: {exc}") from exc

    def enqueue_output_pcm24k(self, data: bytes) -> None:
        """Split 24kHz int16 PCM into 50ms slices for responsive barge-in playback."""
        if not self._running or not data:
            return
        for offset in range(0, len(data), SPEAKER_SLICE_BYTES):
            chunk = data[offset : offset + SPEAKER_SLICE_BYTES]
            if not chunk:
                continue
            try:
                self._out_queue.put_nowait(chunk)
            except queue.Full:
                with contextlib.suppress(queue.Empty):
                    self._out_queue.get_nowait()
                with contextlib.suppress(queue.Full):
                    self._out_queue.put_nowait(chunk)

    def flush_output(self) -> int:
        """Drain queued playback slices immediately (<50ms interrupt)."""
        drained = 0
        while True:
            try:
                self._out_queue.get_nowait()
                drained += 1
            except queue.Empty:
                break
        self._is_speaking = False
        self._last_speak_end = time.monotonic()
        self._emit_telemetry(mic=0.0, speaking=False, viseme=_silent_viseme(), force=True)
        return drained

    def stop(self) -> None:
        """Stop microphone & speaker streams cleanly and release hardware handles."""
        if not self._running and self._in_stream is None and self._out_stream is None:
            return
        self._running = False
        in_stream = self._in_stream
        out_stream = self._out_stream
        self._in_stream = None
        self._out_stream = None

        if in_stream is not None:
            with contextlib.suppress(Exception):
                in_stream.stop()
            with contextlib.suppress(Exception):
                in_stream.close()

        self.flush_output()
        with contextlib.suppress(queue.Full):
            self._out_queue.put_nowait(None)

        if self._play_thread is not None and self._play_thread.is_alive():
            self._play_thread.join(timeout=1.5)
        self._play_thread = None

        if out_stream is not None:
            with contextlib.suppress(Exception):
                out_stream.stop()
            with contextlib.suppress(Exception):
                out_stream.close()

        log.info("NativeAudioBridge stopped")
