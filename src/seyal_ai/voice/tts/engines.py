"""Seyal AI Voice — TTS Providers and Engine Implementation."""

from __future__ import annotations

import asyncio
import atexit
import io
import json
import re
import subprocess
import sys
import tempfile
import threading
import wave
from abc import ABC, abstractmethod
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as xml_escape

from seyal_ai.utils.logging import get_logger

from .prosody import detect_speech_emotion, resolve_winrt_voice_name
from .sentence import (
    _split_sentences,
    concat_wav_segments,
    resolve_multilingual_voice,
    split_bilingual_fragments,
)

log = get_logger("voice.tts.engines")


class BaseTTSProvider(ABC):
    """Abstract base class for Text-to-Speech providers."""

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Human-readable provider name."""
        ...

    @abstractmethod
    async def synthesize(
        self,
        text: str,
        voice: str = "",
        speed: float = 1.0,
    ) -> bytes:
        """Synthesize text to audio bytes."""
        ...

    @abstractmethod
    async def check_availability(self) -> bool:
        """Check if the provider is available."""
        ...

    @abstractmethod
    async def list_voices(self) -> list[dict[str, str]]:
        """List available voices."""
        ...


class TTSError(Exception):
    """Raised when text-to-speech synthesis fails."""

    pass


# In-memory synthesis cache: (paced_text, resolved_voice, speed_str) -> audio_bytes
_edge_tts_cache: dict[tuple[str, str, str], bytes] = {}
_edge_cooldown_until: float = 0.0
_EDGE_COOLDOWN_SECONDS: float = 300.0


class EdgeTTSProvider(BaseTTSProvider):
    """High-quality TTS using Microsoft Edge's free speech API.

    Provides natural-sounding voices in many languages with automatic
    multilingual dialect matching.
    """

    @property
    def provider_name(self) -> str:
        return "Edge TTS"

    async def synthesize(
        self,
        text: str,
        voice: str = "auto",
        speed: float = 1.0,
        emotion_enabled: bool = True,
    ) -> bytes:
        global _edge_cooldown_until
        import time

        try:
            import edge_tts
        except ImportError as err:
            raise TTSError(
                "edge-tts library not installed. Install with: pip install seyal-ai[voice]"
            ) from err

        # Dynamically resolve voice according to language/script of text
        resolved_voice = resolve_multilingual_voice(text, voice)
        vl = resolved_voice.lower()
        if vl in ("breeze", "default", "en-us-avaneural"):
            resolved_voice = "en-US-AvaMultilingualNeural"
        elif vl in ("andrew", "en-us-andrewneural"):
            resolved_voice = "en-US-AndrewMultilingualNeural"
        elif vl in ("emma", "en-us-emmaneural"):
            resolved_voice = "en-US-EmmaMultilingualNeural"
        elif vl in ("brian", "en-us-brianneural"):
            resolved_voice = "en-US-BrianMultilingualNeural"

        # Natural conversational pacing: convert line/paragraph breaks into natural human breath pauses
        paced_text = re.sub(r"\n{2,}", ". ", text.strip())
        paced_text = re.sub(r"\n", ", ", paced_text)
        paced_text = re.sub(r"\s+", " ", paced_text).strip()

        # Apply emotion-aware rate & pitch prosody
        emotion_style = detect_speech_emotion(paced_text or text) if emotion_enabled else None
        speed_pct = round((speed - 1.0) * 100) + (emotion_style.rate_delta_pct if emotion_style else 0)
        speed_pct = max(-50, min(80, speed_pct))
        speed_str = f"+{speed_pct}%" if speed_pct >= 0 else f"{speed_pct}%"
        pitch_hz = emotion_style.pitch_delta_hz if emotion_style else 0
        pitch_str = f"+{pitch_hz}Hz" if pitch_hz >= 0 else f"{pitch_hz}Hz"

        # Check in-memory cache for instant 0ms synthesis
        cache_key = (paced_text or text, resolved_voice, f"{speed_str}:{pitch_str}")
        if cache_key in _edge_tts_cache:
            return _edge_tts_cache[cache_key]

        if time.monotonic() < _edge_cooldown_until:
            raise TTSError("Edge TTS in temporary cooldown after upstream 403 rejection")

        for attempt in range(2):
            try:
                communicate = edge_tts.Communicate(
                    paced_text or text,
                    resolved_voice,
                    rate=speed_str,
                    pitch=pitch_str,
                )

                async def _collect_edge_audio(comm: Any) -> list[bytes]:
                    chunks: list[bytes] = []
                    async for chunk in comm.stream():
                        if isinstance(chunk, dict) and chunk.get("type") == "audio":
                            chunk_data = chunk.get("data")
                            if isinstance(chunk_data, (bytes, bytearray)):
                                chunks.append(chunk_data if isinstance(chunk_data, bytes) else bytes(chunk_data))
                    return chunks

                audio_chunks = await asyncio.wait_for(_collect_edge_audio(communicate), timeout=2.5)

                if not audio_chunks:
                    raise TTSError("Edge TTS returned no audio data")

                audio_bytes = b"".join(audio_chunks)
                log.debug(
                    "Edge TTS synthesized %d bytes for: '%s...'",
                    len(audio_bytes),
                    text[:50],
                )
                if len(_edge_tts_cache) > 256:
                    try:
                        _edge_tts_cache.pop(next(iter(_edge_tts_cache)))
                    except Exception:
                        pass
                _edge_tts_cache[cache_key] = audio_bytes
                return audio_bytes

            except TimeoutError as e:
                _edge_cooldown_until = time.monotonic() + _EDGE_COOLDOWN_SECONDS
                raise TTSError("Edge TTS synthesis timed out — switching to offline fallback") from e
            except TTSError:
                if attempt == 0:
                    await asyncio.sleep(0.3)
                    continue
                raise
            except Exception as e:
                err_str = str(e) or type(e).__name__
                if any(tok in err_str for tok in ("403", "Invalid response status", "Cannot connect", "ClientConnectorError")):
                    _edge_cooldown_until = time.monotonic() + _EDGE_COOLDOWN_SECONDS
                    raise TTSError(f"Edge TTS synthesis failed: {err_str}") from e
                if attempt == 0:
                    await asyncio.sleep(0.3)
                    continue
                raise TTSError(f"Edge TTS synthesis failed: {err_str}") from e

        raise TTSError("Edge TTS synthesis failed after retry")

    async def check_availability(self) -> bool:
        import importlib.util

        return importlib.util.find_spec("edge_tts") is not None

    async def list_voices(self) -> list[dict[str, str]]:
        try:
            import edge_tts

            voices = await edge_tts.list_voices()
            return [
                {
                    "id": v["ShortName"],
                    "name": v["FriendlyName"],
                    "language": v["Locale"],
                    "gender": v["Gender"],
                }
                for v in voices
            ]
        except Exception as e:
            log.error("Failed to list Edge TTS voices: %s", e)
            return []


_SAPI_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="seyal_tts_sapi")
_sapi_wav_cache: dict[tuple[str, str, float], bytes] = {}
_SAPI_CACHE_MAX = 128


def _synthesize_sapi5_win32(text: str, voice: str = "", speed: float = 1.0) -> bytes:
    """Synthesize speech directly via Windows SAPI5 on the dedicated STA thread (55–90ms, zero deadlock)."""
    import pythoncom
    import win32com.client

    pythoncom.CoInitialize()
    sp_voice = win32com.client.Dispatch("SAPI.SpVoice")
    sp_stream = win32com.client.Dispatch("SAPI.SpFileStream")

    # Map speed multiplier (0.5..2.0) to SAPI5 Rate (-6..+6)
    try:
        sp_voice.Rate = max(-6, min(6, round((float(speed) - 1.0) * 6.0)))
    except Exception:
        pass

    clean_voice = (voice or "").strip()
    if clean_voice and clean_voice.lower() not in ("auto", "default"):
        needle = clean_voice.lower()
        try:
            voices = sp_voice.GetVoices()
            for i in range(voices.Count):
                token = voices.Item(i)
                desc = str(token.GetDescription() or "").lower()
                tok_id = str(getattr(token, "Id", "") or "").lower()
                if needle in desc or needle in tok_id:
                    sp_voice.Voice = token
                    break
        except Exception:
            pass

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        tmp_path = tmp.name

    try:
        sp_stream.Open(tmp_path, 3, False)  # SSFMCreateForWrite = 3
        try:
            sp_voice.AudioOutputStream = sp_stream
            sp_voice.Speak(text)
        finally:
            sp_stream.Close()
        audio_bytes = Path(tmp_path).read_bytes()
        log.debug("SAPI5 synthesized %d bytes for: '%s...'", len(audio_bytes), text[:50])
        return audio_bytes
    finally:
        Path(tmp_path).unlink(missing_ok=True)


class Pyttsx3TTSProvider(BaseTTSProvider):
    """Offline TTS using Windows SAPI5 on a dedicated STA thread (pyttsx3 fallback elsewhere).

    Avoids the pyttsx3 COM STA multi-thread deadlock on repeated calls and keeps
    FastAPI's default ThreadPoolExecutor completely unblocked.
    """

    def __init__(self) -> None:
        self._engine = None
        self._lock = threading.Lock()

    def _ensure_engine(self) -> None:
        """Initialize the pyttsx3 engine if needed."""
        if self._engine is not None:
            return
        try:
            import pyttsx3

            self._engine = pyttsx3.init()
            log.info("pyttsx3 TTS engine initialized")
        except Exception as e:
            raise TTSError(f"Failed to initialize pyttsx3: {e}") from e

    @property
    def provider_name(self) -> str:
        return "pyttsx3 (Offline)"

    async def synthesize(
        self,
        text: str,
        voice: str = "",
        speed: float = 1.0,
    ) -> bytes:
        import contextlib

        cache_key = (text, (voice or "").strip().lower(), round(float(speed), 2))
        cached = _sapi_wav_cache.get(cache_key)
        if cached:
            return cached

        loop = asyncio.get_running_loop()

        def _do_synthesize() -> bytes:
            with self._lock:
                # On Windows, use direct SAPI5 on the dedicated STA thread unless a test injected _engine
                if sys.platform == "win32" and self._engine is None:
                    try:
                        return _synthesize_sapi5_win32(text, voice, speed)
                    except ImportError:
                        log.debug("win32com/pythoncom unavailable; falling back to pyttsx3")
                    except Exception as sapi_err:
                        log.warning("Direct SAPI5 synthesis notice (%s); trying pyttsx3 fallback", sapi_err)

                self._ensure_engine()

                engine = self._engine
                if engine is None:
                    raise TTSError("pyttsx3 engine could not be initialized")

                # Set voice if specified
                if voice:
                    with contextlib.suppress(Exception):
                        engine.setProperty("voice", voice)

                # Set speed (pyttsx3 uses words-per-minute, default ~200)
                base_rate = 200
                engine.setProperty("rate", int(base_rate * speed))

                # Save to a temporary WAV file
                with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                    tmp_path = tmp.name

                try:
                    engine.save_to_file(text, tmp_path)
                    engine.runAndWait()

                    audio_bytes = Path(tmp_path).read_bytes()
                    log.debug(
                        "pyttsx3 synthesized %d bytes for: '%s...'",
                        len(audio_bytes),
                        text[:50],
                    )
                    return audio_bytes
                finally:
                    with contextlib.suppress(Exception):
                        Path(tmp_path).unlink(missing_ok=True)

        audio_bytes = await asyncio.wait_for(
            loop.run_in_executor(_SAPI_EXECUTOR, _do_synthesize),
            timeout=5.0,
        )
        if audio_bytes:
            if len(_sapi_wav_cache) >= _SAPI_CACHE_MAX:
                with contextlib.suppress(Exception):
                    _sapi_wav_cache.pop(next(iter(_sapi_wav_cache)))
            _sapi_wav_cache[cache_key] = audio_bytes
        return audio_bytes

    async def check_availability(self) -> bool:
        import importlib.util

        return importlib.util.find_spec("pyttsx3") is not None

    async def list_voices(self) -> list[dict[str, str]]:
        try:
            self._ensure_engine()
            engine = self._engine
            if engine is None:
                return []
            voices: Any = engine.getProperty("voices")
            if not isinstance(voices, (list, tuple)):
                return []
            return [
                {
                    "id": getattr(v, "id", str(v)),
                    "name": getattr(v, "name", str(v)),
                    "language": ",".join(getattr(v, "languages", []))
                    if getattr(v, "languages", None)
                    else "unknown",
                    "gender": "unknown",
                }
                for v in voices
            ]
        except Exception as e:
            log.error("Failed to list pyttsx3 voices: %s", e)
            return []


class KokoroTTSProvider(BaseTTSProvider):
    """
    High-fidelity neural Text-to-Speech powered by Kokoro-82M.
    Supports fast local inference (<100ms latency) and ONNX runtime.
    """

    def __init__(
        self,
        voice: str = "af_heart",
        speed: float = 1.0,
        model_path: str | None = None,
    ) -> None:
        self._voice = voice or "af_heart"
        self._speed = speed
        self._model_path = model_path
        self._pipeline: Any = None

    @property
    def provider_name(self) -> str:
        return "Kokoro (Neural TTS)"

    def _ensure_pipeline(self) -> Any:
        if self._pipeline is not None:
            return self._pipeline

        try:
            from kokoro import KPipeline  # type: ignore[import-not-found]

            lang_code = "a" if not self._voice.startswith("b") else "b"
            self._pipeline = KPipeline(lang_code=lang_code)
            log.info("Kokoro KPipeline initialized for voice '%s'", self._voice)
            return self._pipeline
        except ImportError:
            try:
                from kokoro_onnx import Kokoro  # type: ignore[import-not-found]

                self._pipeline = Kokoro(
                    model_path=self._model_path or "kokoro-v0_19.onnx",
                    voices_path="voices.json",
                )
                log.info("Kokoro ONNX initialized successfully")
                return self._pipeline
            except ImportError as e:
                raise TTSError(f"Neither 'kokoro' nor 'kokoro_onnx' library is installed: {e}") from e

    async def synthesize(
        self,
        text: str,
        voice: str = "auto",
        speed: float = 1.0,
        emotion_enabled: bool = True,
    ) -> bytes:
        if not text or not text.strip():
            return b""

        active_voice = self._voice if voice in ("auto", "", None) else voice
        active_speed = speed or self._speed or 1.0

        def _do_synthesize() -> bytes:
            pipe = self._ensure_pipeline()
            import io
            import wave

            import numpy as np

            if hasattr(pipe, "create") and getattr(type(pipe), "__name__", "") == "Kokoro":
                samples, sr = pipe.create(text, voice=active_voice, speed=active_speed)
            else:
                generator = pipe(text, voice=active_voice, speed=active_speed, split_pattern=r"\n+")
                audio_chunks: list[np.ndarray] = []
                sr = 24000
                for item in generator:
                    if isinstance(item, (tuple, list)):
                        audio = item[2] if len(item) == 3 else item[0]
                    else:
                        audio = item
                    if audio is not None and len(audio) > 0:
                        audio_chunks.append(audio)
                if not audio_chunks:
                    raise TTSError("Kokoro synthesis yielded no audio chunks")
                samples = np.concatenate(audio_chunks)

            if samples.dtype != np.int16:
                samples_clamped = np.clip(samples, -1.0, 1.0)
                int_audio = (samples_clamped * 32767).astype(np.int16)
            else:
                int_audio = samples

            buf = io.BytesIO()
            with wave.open(buf, "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(sr)
                wf.writeframes(int_audio.tobytes())
            return buf.getvalue()

        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, _do_synthesize)

    async def synthesize_streaming(
        self,
        text: str,
        voice: str = "auto",
        speed: float = 1.0,
    ):
        """
        Streaming synthesis that yields 24kHz PCM audio chunks as they are generated.

        Yields:
            bytes: PCM WAV audio chunks for immediate playback.
        """
        if not text or not text.strip():
            return

        active_voice = self._voice if voice in ("auto", "", None) else voice
        active_speed = speed or self._speed or 1.0

        def _do_synthesize():
            pipe = self._ensure_pipeline()
            import io
            import wave

            import numpy as np

            if hasattr(pipe, "create") and getattr(type(pipe), "__name__", "") == "Kokoro":
                samples, sr = pipe.create(text, voice=active_voice, speed=active_speed)
                if samples.dtype != np.int16:
                    samples_clamped = np.clip(samples, -1.0, 1.0)
                    int_audio = (samples_clamped * 32767).astype(np.int16)
                else:
                    int_audio = samples
                # Yield in ~100ms chunks for streaming playback
                chunk_samples = int(sr * 0.1)
                for i in range(0, len(int_audio), chunk_samples):
                    chunk = int_audio[i : i + chunk_samples]
                    buf = io.BytesIO()
                    with wave.open(buf, "wb") as wf:
                        wf.setnchannels(1)
                        wf.setsampwidth(2)
                        wf.setframerate(sr)
                        wf.writeframes(chunk.tobytes())
                    yield buf.getvalue()
            else:
                generator = pipe(
                    text,
                    voice=active_voice,
                    speed=active_speed,
                    split_pattern=r"\n+",
                )
                sr = 24000
                for item in generator:
                    if isinstance(item, (tuple, list)):
                        audio = item[2] if len(item) == 3 else item[0]
                    else:
                        audio = item
                    if audio is None or len(audio) == 0:
                        continue
                    if audio.dtype != np.int16:
                        samples_clamped = np.clip(audio, -1.0, 1.0)
                        int_audio = (samples_clamped * 32767).astype(np.int16)
                    else:
                        int_audio = audio
                    chunk_samples = int(sr * 0.1)
                    for i in range(0, len(int_audio), chunk_samples):
                        chunk = int_audio[i : i + chunk_samples]
                        buf = io.BytesIO()
                        with wave.open(buf, "wb") as wf:
                            wf.setnchannels(1)
                            wf.setsampwidth(2)
                            wf.setframerate(sr)
                            wf.writeframes(chunk.tobytes())
                        yield buf.getvalue()

        loop = asyncio.get_running_loop()
        # Run the synchronous generator in an executor and yield results
        gen = _do_synthesize()
        while True:
            try:
                chunk = await loop.run_in_executor(None, next, gen)
                yield chunk
            except StopIteration:
                break

    async def check_availability(self) -> bool:
        import importlib.util

        return (
            importlib.util.find_spec("kokoro") is not None
            or importlib.util.find_spec("kokoro_onnx") is not None
        )

    async def list_voices(self) -> list[dict[str, str]]:
        return [
            {"id": "af_heart", "name": "Heart (US Female)", "language": "en-US", "gender": "female"},
            {"id": "af_bella", "name": "Bella (US Female)", "language": "en-US", "gender": "female"},
            {"id": "am_michael", "name": "Michael (US Male)", "language": "en-US", "gender": "male"},
            {"id": "bf_emma", "name": "Emma (UK Female)", "language": "en-GB", "gender": "female"},
            {"id": "bm_george", "name": "George (UK Male)", "language": "en-GB", "gender": "male"},
        ]


_WINRT_TTS_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="seyal_tts_winrt")
_winrt_wav_cache: dict[tuple[str, str, float, bool], bytes] = {}
_WINRT_CACHE_MAX = 128

_WINRT_PS_WORKER_SCRIPT = (
    "[Console]::InputEncoding = [System.Text.Encoding]::UTF8\n"
    "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8\n"
    "Add-Type -AssemblyName System.Runtime.WindowsRuntime\n"
    "[Windows.Media.SpeechSynthesis.SpeechSynthesizer, Windows.Media.SpeechSynthesis, ContentType = WindowsRuntime] | Out-Null\n"
    "[Windows.Storage.Streams.DataReader, Windows.Storage.Streams, ContentType = WindowsRuntime] | Out-Null\n"
    "$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { "
    "$_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and "
    "$_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]\n"
    "function Await($WinRtTask, $ResultType) {\n"
    "    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)\n"
    "    $netTask = $asTask.Invoke($null, @($WinRtTask))\n"
    "    $netTask.Wait(-1) | Out-Null\n"
    "    return $netTask.Result\n"
    "}\n"
    "$synth = New-Object Windows.Media.SpeechSynthesis.SpeechSynthesizer\n"
    "$allVoices = [Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices\n"
    'Write-Output "READY"\n'
    "while ($line = [Console]::ReadLine()) {\n"
    '    if ($line -eq "QUIT") { break }\n'
    "    try {\n"
    "        $req = $line | ConvertFrom-Json\n"
    "        if ($req.op -eq 'list') {\n"
    "            $list = @($allVoices | ForEach-Object { @{ id = $_.Id; name = $_.DisplayName; language = $_.Language; gender = $_.Gender.ToString().ToLower() } })\n"
    "            Write-Output ($list | ConvertTo-Json -Compress)\n"
    "            continue\n"
    "        }\n"
    "        $target = [string]$req.voice\n"
    "        if ($target) {\n"
    "            $chosen = $allVoices | Where-Object { $_.DisplayName -like \"*$target*\" -or $_.Id -like \"*$target*\" } | Select-Object -First 1\n"
    "            if ($chosen) { $synth.Voice = $chosen }\n"
    "        }\n"
    "        $stream = $null\n"
    "        if ($req.ssml) {\n"
    "            try {\n"
    "                $stream = Await ($synth.SynthesizeSsmlToStreamAsync([string]$req.ssml)) ([Windows.Media.SpeechSynthesis.SpeechSynthesisStream])\n"
    "            } catch {\n"
    "                $stream = Await ($synth.SynthesizeTextToStreamAsync([string]$req.text)) ([Windows.Media.SpeechSynthesis.SpeechSynthesisStream])\n"
    "            }\n"
    "        } else {\n"
    "            $stream = Await ($synth.SynthesizeTextToStreamAsync([string]$req.text)) ([Windows.Media.SpeechSynthesis.SpeechSynthesisStream])\n"
    "        }\n"
    "        $size = [uint32]$stream.Size\n"
    "        $reader = New-Object Windows.Storage.Streams.DataReader($stream)\n"
    "        Await ($reader.LoadAsync($size)) ([uint32]) | Out-Null\n"
    "        $bytes = New-Object byte[] $size\n"
    "        $reader.ReadBytes($bytes)\n"
    "        [System.IO.File]::WriteAllBytes([string]$req.out, $bytes)\n"
    "        $reader.Dispose()\n"
    "        $stream.Dispose()\n"
    '        Write-Output "OK"\n'
    "    } catch {\n"
    "        $err = $_.Exception.Message -replace '[\\r\\n]+', ' '\n"
    '        Write-Output "ERR:$err"\n'
    "    }\n"
    "}\n"
)


class _WinRTWorkerHandle:
    """Shared persistent PowerShell WinRT SpeechSynthesizer worker with clean exit."""

    def __init__(self) -> None:
        self._proc: subprocess.Popen[str] | None = None
        self._lock = threading.Lock()
        atexit.register(self.shutdown)

    def _ensure_proc(self) -> subprocess.Popen[str]:
        if self._proc is not None and self._proc.poll() is None:
            return self._proc

        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.Popen(
            ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", _WINRT_PS_WORKER_SCRIPT],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            creationflags=creationflags,
        )
        if not proc.stdout:
            proc.kill()
            raise TTSError("WinRT TTS worker failed to open stdout pipe")
        ready = proc.stdout.readline().strip()
        if ready != "READY":
            stderr_msg = proc.stderr.read().strip() if proc.stderr else ""
            proc.kill()
            raise TTSError(f"WinRT TTS worker failed to initialize: {stderr_msg or ready}")
        self._proc = proc
        log.info("Persistent WinRT OneCore TTS worker initialized (offline Tamil + Indian English ready)")
        return proc

    def send_command(self, payload: dict[str, Any]) -> str:
        with self._lock:
            for attempt in range(2):
                try:
                    proc = self._ensure_proc()
                    assert proc.stdin is not None and proc.stdout is not None
                    # Pure ASCII JSON guarantees Tamil Unicode arrives intact on PowerShell 5.1
                    proc.stdin.write(json.dumps(payload, ensure_ascii=True) + "\n")
                    proc.stdin.flush()
                    resp = proc.stdout.readline().strip()
                    if not resp:
                        raise BrokenPipeError("WinRT TTS worker returned empty response")
                    return resp
                except (BrokenPipeError, OSError):
                    self.shutdown_unlocked()
                    if attempt == 1:
                        raise
            raise TTSError("WinRT TTS worker communication failed")

    def shutdown_unlocked(self) -> None:
        proc = self._proc
        self._proc = None
        if proc is None:
            return
        try:
            if proc.poll() is None and proc.stdin is not None:
                proc.stdin.write("QUIT\n")
                proc.stdin.flush()
        except Exception:
            pass
        try:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=1.0)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass

    def shutdown(self) -> None:
        with self._lock:
            self.shutdown_unlocked()


_shared_winrt_worker = _WinRTWorkerHandle()


def _build_winrt_ssml(text: str, voice_name: str, speed: float, emotion_enabled: bool) -> str:
    """Build SSML document with emotion-aware rate & pitch prosody for WinRT OneCore."""
    style = detect_speech_emotion(text) if emotion_enabled else None
    rate_pct = round((float(speed) - 1.0) * 100) + (style.rate_delta_pct if style else 0)
    rate_pct = max(-45, min(70, rate_pct))
    pitch_pct = style.pitch_delta_pct if style else 0
    rate_str = f"{rate_pct:+d}%"
    pitch_str = f"{pitch_pct:+d}%"
    lang = "ta-IN" if "valluvar" in voice_name.lower() else "en-IN"
    escaped = xml_escape(text)
    return (
        f'<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="{lang}">'
        f'<prosody rate="{rate_str}" pitch="{pitch_str}">{escaped}</prosody>'
        "</speak>"
    )


class WinRTOneCoreTTSProvider(BaseTTSProvider):
    """Offline neural-quality Windows OneCore TTS (Tamil Valluvar + Indian English Heera/Ravi).

    Supports:
    - Zero-download offline Tamil & Indian English synthesis
    - Mixed Tamil + English bilingual fragment switching & WAV stitching
    - Emotion-aware SSML rate/pitch prosody
    - Persistent background PowerShell worker (<150ms warm latency)
    """

    def __init__(self, emotion_enabled: bool = True) -> None:
        self._emotion_enabled = emotion_enabled

    @property
    def provider_name(self) -> str:
        return "Windows OneCore (Offline Tamil/EN)"

    def _synthesize_single_fragment(self, text: str, voice_name: str, speed: float) -> bytes:
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            tmp_path = tmp.name
        try:
            ssml = _build_winrt_ssml(text, voice_name, speed, self._emotion_enabled)
            resp = _shared_winrt_worker.send_command({
                "op": "synth",
                "text": text,
                "ssml": ssml,
                "voice": voice_name,
                "out": tmp_path,
            })
            if not resp.startswith("OK"):
                raise TTSError(f"WinRT OneCore synthesis error: {resp}")
            return Path(tmp_path).read_bytes()
        finally:
            Path(tmp_path).unlink(missing_ok=True)

    async def synthesize(
        self,
        text: str,
        voice: str = "auto",
        speed: float = 1.0,
    ) -> bytes:
        if sys.platform != "win32":
            raise TTSError("WinRT OneCore TTS is only available on Windows")
        clean = (text or "").strip()
        if not clean:
            return b""

        cache_key = (clean, (voice or "auto").strip().lower(), round(float(speed), 2), self._emotion_enabled)
        cached = _winrt_wav_cache.get(cache_key)
        if cached:
            return cached

        def _do_synth() -> bytes:
            fragments = split_bilingual_fragments(clean, voice)
            if not fragments:
                return b""
            wav_parts: list[bytes] = []
            for frag_text, frag_voice in fragments:
                has_ta = bool(re.search(r"[\u0B80-\u0BFF]", frag_text))
                winrt_voice = resolve_winrt_voice_name(frag_voice if len(fragments) > 1 else voice, has_tamil=has_ta)
                # Windows en-IN OneCore pronounces unspaced "AI" as "eye"; space it naturally
                spoken_frag = re.sub(r"\bAI\b", "A I", frag_text) if not has_ta else frag_text
                wav_parts.append(self._synthesize_single_fragment(spoken_frag, winrt_voice, speed))
            return concat_wav_segments(wav_parts, gap_ms=35)

        loop = asyncio.get_running_loop()
        audio_bytes = await asyncio.wait_for(
            loop.run_in_executor(_WINRT_TTS_EXECUTOR, _do_synth),
            timeout=10.0,
        )
        if audio_bytes:
            if len(_winrt_wav_cache) >= _WINRT_CACHE_MAX:
                try:
                    _winrt_wav_cache.pop(next(iter(_winrt_wav_cache)))
                except Exception:
                    pass
            _winrt_wav_cache[cache_key] = audio_bytes
        return audio_bytes

    async def check_availability(self) -> bool:
        return sys.platform == "win32"

    async def list_voices(self) -> list[dict[str, str]]:
        if sys.platform != "win32":
            return []
        try:
            loop = asyncio.get_running_loop()
            raw = await asyncio.wait_for(
                loop.run_in_executor(_WINRT_TTS_EXECUTOR, _shared_winrt_worker.send_command, {"op": "list"}),
                timeout=6.0,
            )
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return [parsed]
            if isinstance(parsed, list):
                return [item for item in parsed if isinstance(item, dict)]
        except Exception as err:
            log.debug("Could not list WinRT OneCore voices: %s", err)
        return []


class PiperTTSProvider(BaseTTSProvider):
    """Fast local neural ONNX Text-to-Speech via piper-tts.

    Looks for downloaded `.onnx` voice models in `~/.seyal_ai/models/piper/`
    (or an explicit `model_path`). Raises `TTSError` cleanly if no model file
    is present so `TTSEngine` falls back seamlessly to WinRT OneCore.
    """

    def __init__(
        self,
        model_path: str | None = None,
        models_dir: Path | None = None,
        emotion_enabled: bool = True,
    ) -> None:
        self._model_path = model_path
        self._models_dir = models_dir or (Path.home() / ".seyal_ai" / "models" / "piper")
        self._emotion_enabled = emotion_enabled
        self._voice_cache: dict[str, Any] = {}

    @property
    def provider_name(self) -> str:
        return "Piper (Local Neural ONNX)"

    def _resolve_model_path(self, requested_voice: str = "auto") -> Path | None:
        if self._model_path:
            p = Path(self._model_path)
            if p.exists():
                return p
        if not self._models_dir.exists():
            return None
        onnx_files = sorted(self._models_dir.glob("*.onnx"))
        if not onnx_files:
            return None
        vl = (requested_voice or "").lower().strip()
        if vl and vl not in ("auto", "default"):
            for f in onnx_files:
                if vl in f.stem.lower():
                    return f
        return onnx_files[0]

    def _load_voice(self, path: Path) -> Any:
        key = str(path)
        if key not in self._voice_cache:
            from piper.voice import PiperVoice  # type: ignore[import-not-found]

            self._voice_cache[key] = PiperVoice.load(key)
            log.info("Loaded Piper ONNX voice model: %s", path.name)
        return self._voice_cache[key]

    async def synthesize(
        self,
        text: str,
        voice: str = "auto",
        speed: float = 1.0,
    ) -> bytes:
        import importlib.util

        if importlib.util.find_spec("piper") is None:
            raise TTSError("piper-tts package is not installed")
        model_file = self._resolve_model_path(voice)
        if model_file is None:
            raise TTSError(
                f"No Piper .onnx voice model found in {self._models_dir}. "
                "Download a voice pack or switch TTS provider to 'winrt'/'edge'."
            )

        def _do_synth() -> bytes:
            piper_voice = self._load_voice(model_file)
            style = detect_speech_emotion(text) if self._emotion_enabled else None
            eff_speed = max(0.5, min(2.0, float(speed) * (1.0 + (style.rate_delta_pct / 100.0 if style else 0.0))))
            length_scale = 1.0 / eff_speed
            buf = io.BytesIO()
            with wave.open(buf, "wb") as wf:
                syn_cfg = None
                try:
                    from piper.config import SynthesisConfig  # type: ignore[import-not-found]

                    syn_cfg = SynthesisConfig(length_scale=length_scale)
                except Exception:
                    syn_cfg = None
                if syn_cfg is not None:
                    piper_voice.synthesize_wav(text, wf, syn_config=syn_cfg)
                else:
                    piper_voice.synthesize_wav(text, wf)
            return buf.getvalue()

        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, _do_synth)

    async def check_availability(self) -> bool:
        import importlib.util

        return importlib.util.find_spec("piper") is not None

    async def list_voices(self) -> list[dict[str, str]]:
        if not self._models_dir.exists():
            return []
        return [
            {
                "id": f.stem,
                "name": f.stem.replace("_", " ").replace("-", " ").title(),
                "language": "multi",
                "gender": "unknown",
            }
            for f in sorted(self._models_dir.glob("*.onnx"))
        ]


class TTSEngine:
    """Text-to-Speech engine with provider abstraction and interruption support.

    Splits text into sentences and speaks them one-by-one, checking for
    interruption between each sentence.
    """

    def __init__(
        self,
        provider_name: str = "edge",
        voice: str = "auto",
        speed: float = 1.0,
        fallback_voice: str = "",
        emotion_enabled: bool = True,
    ) -> None:
        self._provider_name = provider_name
        self._voice = voice
        self._speed = speed
        self._fallback_voice = fallback_voice
        self._emotion_enabled = emotion_enabled
        self._provider: BaseTTSProvider | None = None
        self._fallback_provider: BaseTTSProvider | None = None
        self._secondary_fallback_provider: BaseTTSProvider | None = None
        self._is_speaking = False
        self._stop_requested = False
        self._lock = threading.Lock()

        self._init_providers()

    def _init_providers(self) -> None:
        """Initialize the configured TTS provider and offline fallback chain."""
        if self._provider_name == "edge":
            self._provider = EdgeTTSProvider()
            if sys.platform == "win32":
                self._fallback_provider = WinRTOneCoreTTSProvider(emotion_enabled=self._emotion_enabled)
                self._secondary_fallback_provider = Pyttsx3TTSProvider()
            else:
                self._fallback_provider = Pyttsx3TTSProvider()
        elif self._provider_name == "winrt":
            self._provider = WinRTOneCoreTTSProvider(emotion_enabled=self._emotion_enabled)
            self._fallback_provider = Pyttsx3TTSProvider()
        elif self._provider_name == "piper":
            self._provider = PiperTTSProvider(emotion_enabled=self._emotion_enabled)
            self._fallback_provider = (
                WinRTOneCoreTTSProvider(emotion_enabled=self._emotion_enabled)
                if sys.platform == "win32"
                else Pyttsx3TTSProvider()
            )
            self._secondary_fallback_provider = Pyttsx3TTSProvider()
        elif self._provider_name == "pyttsx3":
            self._provider = Pyttsx3TTSProvider()
            self._fallback_provider = None
        elif self._provider_name == "kokoro":
            self._provider = KokoroTTSProvider(voice=self._voice, speed=self._speed)
            self._fallback_provider = EdgeTTSProvider()
        else:
            log.warning(
                "Unknown TTS provider '%s', falling back to edge",
                self._provider_name,
            )
            self._provider = EdgeTTSProvider()
            self._fallback_provider = (
                WinRTOneCoreTTSProvider(emotion_enabled=self._emotion_enabled)
                if sys.platform == "win32"
                else Pyttsx3TTSProvider()
            )
            self._secondary_fallback_provider = Pyttsx3TTSProvider()
            self._provider_name = "edge"

        log.info("TTS engine initialized with provider: %s", self._provider.provider_name)

    async def synthesize(self, text: str) -> bytes:
        """Synthesize text to audio bytes."""
        try:
            if self._provider is None:
                raise TTSError("No TTS provider configured")
            if isinstance(self._provider, EdgeTTSProvider):
                return await self._provider.synthesize(
                    text,
                    self._voice,
                    self._speed,
                    emotion_enabled=self._emotion_enabled,
                )
            return await self._provider.synthesize(text, self._voice, self._speed)
        except TTSError as e:
            import time

            if (
                self._provider is not None
                and self._provider_name == "edge"
                and self._voice != "en-US-AvaNeural"
                and time.monotonic() >= _edge_cooldown_until
            ):
                log.warning("Edge TTS failed for voice '%s': %s. Trying resilient neural voice 'en-US-AvaNeural'...", self._voice, e)
                try:
                    return await self._provider.synthesize(
                        text,
                        "en-US-AvaNeural",
                        self._speed,
                        emotion_enabled=self._emotion_enabled,
                    )
                except Exception as fb_err:
                    log.debug("Fallback neural voice notice: %s", fb_err)
            if self._fallback_provider is not None:
                log.warning("Primary TTS failed (%s), trying offline fallback (%s)", e, self._fallback_provider.provider_name)
                fb_voice = self._fallback_voice or self._voice or ""
                try:
                    return await self._fallback_provider.synthesize(text, fb_voice, self._speed)
                except TTSError as fb_err:
                    if self._secondary_fallback_provider is not None:
                        log.warning("Offline fallback failed (%s), trying secondary fallback", fb_err)
                        return await self._secondary_fallback_provider.synthesize(text, self._fallback_voice or "", self._speed)
                    raise
            raise

    async def synthesize_sentences(
        self,
        text: str,
    ) -> list[bytes]:
        """Split text into sentences and synthesize each separately."""
        sentences = _split_sentences(text)
        audio_chunks: list[bytes] = []

        for sentence in sentences:
            if self._stop_requested:
                log.info("TTS synthesis stopped by interruption")
                break

            try:
                chunk = await self.synthesize(sentence)
                audio_chunks.append(chunk)
            except TTSError as e:
                log.error("TTS failed for sentence: %s", e)
                continue

        return audio_chunks

    async def synthesize_streaming(
        self,
        text: str,
    ):
        """
        Streaming TTS that yields audio chunks as they are synthesized.

        Splits text into sentences and streams each sentence's audio
        as soon as it is ready, enabling <300ms first-packet latency.

        Yields:
            bytes: PCM WAV audio chunks.
        """
        sentences = _split_sentences(text)
        for sentence in sentences:
            if self._stop_requested:
                log.info("TTS streaming stopped by interruption")
                break
            try:
                provider = self._provider
                if provider is None:
                    raise TTSError("No TTS provider configured")
                stream_fn = getattr(provider, "synthesize_streaming", None)
                if callable(stream_fn):
                    async for chunk in stream_fn(sentence):
                        yield chunk
                else:
                    chunk = await self.synthesize(sentence)
                    yield chunk
            except TTSError as e:
                log.error("TTS streaming failed for sentence: %s", e)
                continue

    def request_stop(self) -> None:
        """Request the TTS engine to stop speaking after the current sentence."""
        self._stop_requested = True
        self._is_speaking = False
        log.debug("TTS stop requested")

    def reset_stop(self) -> None:
        """Reset the stop flag for a new utterance."""
        self._stop_requested = False

    async def speak(self, text: str) -> bool:
        """Synthesize and indicate readiness to play text."""
        self._stop_requested = False
        self._is_speaking = True

        try:
            await self.synthesize(text)
            return not self._stop_requested
        except TTSError as e:
            log.error("TTS speak failed: %s", e)
            return False
        finally:
            self._is_speaking = False

    async def check_availability(self) -> bool:
        """Check if any TTS provider is available."""
        return bool(
            (self._provider and await self._provider.check_availability())
            or (self._fallback_provider and await self._fallback_provider.check_availability())
        )

    async def list_voices(self) -> list[dict[str, str]]:
        """List available voices from the current provider."""
        if self._provider:
            return await self._provider.list_voices()
        return []

    @property
    def provider_name(self) -> str:
        if self._provider:
            return self._provider.provider_name
        return "None"

    @property
    def is_speaking(self) -> bool:
        return self._is_speaking

    @property
    def voice(self) -> str:
        return self._voice

    @voice.setter
    def voice(self, value: str) -> None:
        self._voice = value

    @property
    def speed(self) -> float:
        return self._speed

    @speed.setter
    def speed(self, value: float) -> None:
        self._speed = max(0.25, min(4.0, value))
