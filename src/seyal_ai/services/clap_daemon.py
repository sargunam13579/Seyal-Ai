"""
Seyal AI — Optional Clap-to-Launch Daemon (STRICTLY OPT-IN, OFF BY DEFAULT).

Uses pure NumPy transient impulse detection on live 16kHz microphone frames via
``sounddevice`` to detect a crisp double-clap (or triple-clap) and bring Seyal AI
to the foreground with a wake alert.

Safety guarantees:
- ``enabled`` is ALWAYS ``False`` on fresh process startup.
- NEVER creates Windows startup registry entries or background scheduled tasks.
- NEVER spawns new processes; only restores/focuses an existing Seyal AI window.
- Stops cleanly and releases the microphone stream on shutdown.
"""

from __future__ import annotations

import contextlib
import json
import threading
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np

from seyal_ai.utils.logging import get_logger

log = get_logger("services.clap_daemon")

SAMPLE_RATE = 16000
BLOCK_SIZE = 512

SENSITIVITY_PRESETS: dict[str, dict[str, float]] = {
    "low": {"min_peak": 0.38, "floor_mult": 6.5, "min_crest": 3.6, "min_zcr": 0.08},
    "medium": {"min_peak": 0.24, "floor_mult": 5.0, "min_crest": 3.2, "min_zcr": 0.06},
    "high": {"min_peak": 0.14, "floor_mult": 3.8, "min_crest": 2.8, "min_zcr": 0.05},
}


def _default_clap_config() -> dict[str, Any]:
    return {
        "enabled": False,  # STRICTLY OFF by default
        "sensitivity": "medium",
        "required_claps": 2,
        "min_gap_sec": 0.14,
        "max_gap_sec": 0.75,
        "cooldown_sec": 5.0,
        "action": "focus_window",
    }


def _clamp_int(value: Any, low: int, high: int, fallback: int) -> int:
    try:
        return max(low, min(high, int(value)))
    except Exception:
        return fallback


def _clamp_float(value: Any, low: float, high: float, fallback: float) -> float:
    try:
        return max(low, min(high, float(value)))
    except Exception:
        return fallback


class ClapSignalAnalyzer:
    """Pure NumPy transient impulse detector with echo debouncing and cooldown."""

    def __init__(
        self,
        sensitivity: str = "medium",
        required_claps: int = 2,
        min_gap_sec: float = 0.14,
        max_gap_sec: float = 0.75,
        cooldown_sec: float = 5.0,
    ) -> None:
        self.sensitivity = sensitivity if sensitivity in SENSITIVITY_PRESETS else "medium"
        self.required_claps = _clamp_int(required_claps, 2, 3, 2)
        self.min_gap_sec = _clamp_float(min_gap_sec, 0.08, 0.5, 0.14)
        self.max_gap_sec = _clamp_float(max_gap_sec, 0.3, 2.0, 0.75)
        self.cooldown_sec = _clamp_float(cooldown_sec, 1.0, 60.0, 5.0)
        self._noise_floor: float = 0.01
        self._clap_times: deque[float] = deque(maxlen=8)
        self._last_clap_ts: float = 0.0
        self._last_trigger_ts: float = 0.0

    def update_params(
        self,
        sensitivity: str | None = None,
        required_claps: int | None = None,
        cooldown_sec: float | None = None,
    ) -> None:
        if sensitivity in SENSITIVITY_PRESETS:
            self.sensitivity = sensitivity
        if required_claps is not None:
            self.required_claps = _clamp_int(required_claps, 2, 3, self.required_claps)
        if cooldown_sec is not None:
            self.cooldown_sec = _clamp_float(cooldown_sec, 1.0, 60.0, self.cooldown_sec)

    def reset(self) -> None:
        self._clap_times.clear()
        self._last_clap_ts = 0.0
        self._noise_floor = 0.01

    def process_frame(self, samples: np.ndarray, now_ts: float | None = None) -> bool:
        """Analyze one audio frame and return True when a clap sequence completes."""
        arr = np.asarray(samples, dtype=np.float32).reshape(-1)
        if arr.size == 0:
            return False

        now = float(now_ts if now_ts is not None else time.monotonic())
        preset = SENSITIVITY_PRESETS[self.sensitivity]

        peak = float(np.max(np.abs(arr)))
        rms = float(np.sqrt(np.mean(arr * arr)))
        crest = peak / (rms + 1e-6)
        zcr = float(np.mean(np.diff(np.signbit(arr)))) if arr.size > 1 else 0.0

        is_impulse = (
            peak >= preset["min_peak"]
            and peak >= self._noise_floor * preset["floor_mult"]
            and crest >= preset["min_crest"]
            and zcr >= preset["min_zcr"]
        )

        if not is_impulse:
            # Adapt rolling noise floor slowly on non-clap frames
            self._noise_floor = 0.95 * self._noise_floor + 0.05 * max(rms, 0.002)
            return False

        # Debounce acoustic echo from the same clap
        if self._last_clap_ts > 0.0 and (now - self._last_clap_ts) < self.min_gap_sec:
            return False

        self._last_clap_ts = now

        # Prune stale hits outside the gesture window
        while self._clap_times and (now - self._clap_times[0]) > self.max_gap_sec:
            self._clap_times.popleft()

        self._clap_times.append(now)

        if len(self._clap_times) >= self.required_claps and (
            self._last_trigger_ts == 0.0 or (now - self._last_trigger_ts) >= self.cooldown_sec
        ):
            self._clap_times.clear()
            self._last_trigger_ts = now
            return True

        return False


class ClapToLaunchDaemon:
    """Opt-in background microphone listener for double-clap wake/focus."""

    def __init__(
        self,
        data_dir: Path | None = None,
        stream_factory: Callable[..., Any] | None = None,
        on_trigger: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self._data_dir = Path(data_dir) if data_dir is not None else None
        self._stream_factory = stream_factory
        self._on_trigger = on_trigger
        self._lock = threading.Lock()

        self._config: dict[str, Any] = _default_clap_config()
        self._load_config()
        # Hard safety rule: ALWAYS start OFF on fresh process boot
        self._config["enabled"] = False

        self._analyzer = ClapSignalAnalyzer(
            sensitivity=self._config["sensitivity"],
            required_claps=self._config["required_claps"],
            min_gap_sec=self._config["min_gap_sec"],
            max_gap_sec=self._config["max_gap_sec"],
            cooldown_sec=self._config["cooldown_sec"],
        )

        self._stream: Any | None = None
        self._running = False
        self._trigger_count = 0
        self._last_trigger_ts: float | None = None
        self._last_error: str | None = None

    def _config_path(self) -> Path | None:
        if self._data_dir is None:
            return None
        return self._data_dir / "clap_config.json"

    def _load_config(self) -> None:
        path = self._config_path()
        if path is None or not path.exists():
            return
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return
            if raw.get("sensitivity") in SENSITIVITY_PRESETS:
                self._config["sensitivity"] = raw["sensitivity"]
            if raw.get("required_claps") is not None:
                self._config["required_claps"] = _clamp_int(raw["required_claps"], 2, 3, 2)
            if raw.get("cooldown_sec") is not None:
                self._config["cooldown_sec"] = _clamp_float(raw["cooldown_sec"], 1.0, 60.0, 5.0)
            if raw.get("action") in ("focus_window", "wake_alert_only"):
                self._config["action"] = raw["action"]
        except Exception as exc:
            log.debug("Could not load clap config: %s", exc)

    def _save_config(self) -> None:
        path = self._config_path()
        if path is None:
            return
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            payload = {**self._config, "enabled": False}  # never persist auto-start on boot
            tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            tmp.replace(path)
        except Exception as exc:
            log.debug("Could not save clap config: %s", exc)

    def _audio_callback(
        self,
        indata: np.ndarray,
        frames: int,
        time_info: Any,
        status: Any,
    ) -> None:
        if not self._running:
            return
        try:
            if self._analyzer.process_frame(indata):
                self._fire_trigger(source="microphone")
        except Exception as exc:
            log.debug("Clap audio callback notice: %s", exc)

    def start(self) -> dict[str, Any]:
        """Explicitly start the opt-in clap listener on the default microphone."""
        with self._lock:
            if self._running:
                return self.get_status()
            self._analyzer.reset()
            try:
                if self._stream_factory is not None:
                    stream = self._stream_factory(
                        samplerate=SAMPLE_RATE,
                        channels=1,
                        blocksize=BLOCK_SIZE,
                        dtype="float32",
                        callback=self._audio_callback,
                    )
                else:
                    import sounddevice as sd

                    stream = sd.InputStream(
                        samplerate=SAMPLE_RATE,
                        channels=1,
                        blocksize=BLOCK_SIZE,
                        dtype="float32",
                        callback=self._audio_callback,
                    )
                stream.start()
                self._stream = stream
                self._running = True
                self._config["enabled"] = True
                self._last_error = None
                log.info("ClapToLaunchDaemon started (opt-in, sensitivity=%s)", self._config["sensitivity"])
            except Exception as exc:
                self._stream = None
                self._running = False
                self._config["enabled"] = False
                self._last_error = str(exc)
                log.warning("ClapToLaunchDaemon could not open microphone: %s", exc)
            return self.get_status()

    def stop(self) -> dict[str, Any]:
        """Stop the clap listener and release the microphone cleanly."""
        with self._lock:
            stream = self._stream
            self._stream = None
            self._running = False
            self._config["enabled"] = False
        if stream is not None:
            with contextlib.suppress(Exception):
                stream.stop()
            with contextlib.suppress(Exception):
                stream.close()
        self._save_config()
        return self.get_status()

    @staticmethod
    def _focus_seyal_window() -> bool:
        """Best-effort focus of an already-running Seyal AI window (never spawns processes)."""
        try:
            import win32gui

            matches: list[int] = []

            def _enum_cb(hwnd: int, _: Any) -> None:
                try:
                    if not win32gui.IsWindowVisible(hwnd):
                        return
                    title = (win32gui.GetWindowText(hwnd) or "").strip().lower()
                    if "seyal ai" in title:
                        matches.append(hwnd)
                except Exception:
                    pass

            win32gui.EnumWindows(_enum_cb, None)
            if not matches:
                return False
            hwnd = matches[0]
            win32gui.ShowWindow(hwnd, 9)  # SW_RESTORE
            win32gui.SetForegroundWindow(hwnd)
            return True
        except Exception:
            return False

    def _fire_trigger(self, source: str = "microphone") -> dict[str, Any]:
        now = time.time()
        self._trigger_count += 1
        self._last_trigger_ts = now
        focused = False
        if self._config.get("action") == "focus_window":
            focused = self._focus_seyal_window()

        payload = {
            "source": source,
            "timestamp": now,
            "trigger_count": self._trigger_count,
            "window_focused": focused,
            "action": self._config.get("action", "focus_window"),
        }

        with contextlib.suppress(Exception):
            from seyal_ai.services.proactive_daemon import get_proactive_daemon

            get_proactive_daemon().push_alert(
                title="Clap Detected",
                message="Sago, double-clap ketten! Ready ah irukken, sollunga.",
                category="clap_wake",
                priority="high",
                metadata=payload,
            )

        if self._on_trigger is not None:
            with contextlib.suppress(Exception):
                self._on_trigger(payload)
        return payload

    def simulate_trigger(self) -> dict[str, Any]:
        """Trigger a safe dry-run clap wake event for testing."""
        event = self._fire_trigger(source="test")
        return {"triggered": True, "event": event, "status": self.get_status()}

    def update_config(
        self,
        sensitivity: str | None = None,
        required_claps: int | None = None,
        cooldown_sec: float | None = None,
        action: str | None = None,
    ) -> dict[str, Any]:
        if sensitivity in SENSITIVITY_PRESETS:
            self._config["sensitivity"] = sensitivity
        if required_claps is not None:
            self._config["required_claps"] = _clamp_int(
                required_claps, 2, 3, self._config["required_claps"]
            )
        if cooldown_sec is not None:
            self._config["cooldown_sec"] = _clamp_float(
                cooldown_sec, 1.0, 60.0, self._config["cooldown_sec"]
            )
        if action in ("focus_window", "wake_alert_only"):
            self._config["action"] = action

        self._analyzer.update_params(
            sensitivity=self._config["sensitivity"],
            required_claps=self._config["required_claps"],
            cooldown_sec=self._config["cooldown_sec"],
        )
        self._save_config()
        return self.get_status()

    def get_status(self) -> dict[str, Any]:
        return {
            "running": self._running,
            "enabled": bool(self._config["enabled"]),
            "auto_start_disabled": True,
            "sensitivity": self._config["sensitivity"],
            "required_claps": self._config["required_claps"],
            "cooldown_sec": self._config["cooldown_sec"],
            "action": self._config["action"],
            "trigger_count": self._trigger_count,
            "last_trigger_ts": self._last_trigger_ts,
            "last_error": self._last_error,
            "sample_rate": SAMPLE_RATE,
        }


_clap_daemon_lock = threading.Lock()
_clap_daemon_instance: ClapToLaunchDaemon | None = None


def get_clap_daemon(data_dir: Path | None = None) -> ClapToLaunchDaemon:
    """Return the global ClapToLaunchDaemon singleton (never auto-starts it)."""
    global _clap_daemon_instance
    with _clap_daemon_lock:
        if _clap_daemon_instance is None:
            _clap_daemon_instance = ClapToLaunchDaemon(data_dir=data_dir)
        elif data_dir is not None and _clap_daemon_instance._data_dir != Path(data_dir):
            _clap_daemon_instance._data_dir = Path(data_dir)
            _clap_daemon_instance._load_config()
            _clap_daemon_instance._config["enabled"] = _clap_daemon_instance._running
        return _clap_daemon_instance


def reset_clap_daemon(data_dir: Path | None = None) -> ClapToLaunchDaemon:
    """Replace and return a fresh ClapToLaunchDaemon singleton (useful for tests)."""
    global _clap_daemon_instance
    with _clap_daemon_lock:
        if _clap_daemon_instance is not None:
            with contextlib.suppress(Exception):
                _clap_daemon_instance.stop()
        _clap_daemon_instance = ClapToLaunchDaemon(data_dir=data_dir)
        return _clap_daemon_instance
