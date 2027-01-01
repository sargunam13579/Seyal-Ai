"""
Seyal AI API — Voice Routes.

REST endpoints for voice transcription, synthesis, and configuration.
"""

from __future__ import annotations

import asyncio
import json
import secrets
import time
from collections import deque
from pathlib import Path
from typing import Any

import numpy as np
from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Request,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.responses import Response
from starlette.websockets import WebSocketState

from seyal_ai.api.schemas import (
    VoiceConfigResponse,
    VoiceConfigUpdate,
    VoiceStatusResponse,
    VoiceSynthesizeRequest,
    VoiceTranscribeResponse,
)
from seyal_ai.platform.security.supabase_auth import require_api_access, verify_websocket_access
from seyal_ai.utils.logging import get_logger
from seyal_ai.voice.stt import STTEngine, STTError
from seyal_ai.voice.tts import TTSError

log = get_logger("api.voice")

router = APIRouter(prefix="/voice", tags=["voice"])

# Module-level STT engine cache to avoid re-init overhead per request
_stt_engine_cache: dict[str, STTEngine] = {}
_tts_engine_cache: dict[str, Any] = {}


def _get_cached_stt_engine(provider_name: str, language: str) -> STTEngine:
    """Return a cached STTEngine, creating it only once per provider+language combo."""
    cache_key = f"{provider_name}:{language}"
    if cache_key not in _stt_engine_cache:
        _stt_engine_cache[cache_key] = STTEngine(
            provider_name=provider_name,
            language=language,
        )
    return _stt_engine_cache[cache_key]


def _get_cached_tts_engine(
    provider_name: str,
    voice: str,
    speed: float,
    emotion_enabled: bool = True,
):
    """Return a cached TTSEngine, avoiding re-instantiation overhead (bounded to 32 entries)."""
    cache_key = f"{provider_name}:{voice}:{round(float(speed), 3)}:{int(bool(emotion_enabled))}"
    if cache_key not in _tts_engine_cache:
        from seyal_ai.voice.tts import TTSEngine

        if len(_tts_engine_cache) >= 32:
            try:
                _tts_engine_cache.pop(next(iter(_tts_engine_cache)))
            except Exception:
                _tts_engine_cache.clear()
        _tts_engine_cache[cache_key] = TTSEngine(
            provider_name=provider_name,
            voice=voice,
            speed=speed,
            emotion_enabled=emotion_enabled,
        )
    return _tts_engine_cache[cache_key]


def _voice_config_path(settings: Any) -> Path | None:
    resolved = getattr(settings, "resolved_data_dir", None)
    if resolved is None:
        return None
    try:
        return Path(resolved) / "voice_config.json"
    except Exception:
        return None


def apply_persisted_voice_config(settings: Any) -> dict[str, Any]:
    """Load persisted voice overrides from disk and apply them to `settings.voice`."""
    path = _voice_config_path(settings)
    if path is None or not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return {}
        vs = settings.voice
        if isinstance(raw.get("interaction_mode"), str) and raw["interaction_mode"] in (
            "voice_and_text",
            "voice_only",
            "text_only",
        ):
            vs.interaction_mode = raw["interaction_mode"]
        if isinstance(raw.get("tts_voice"), str) and raw["tts_voice"].strip():
            vs.tts.voice = raw["tts_voice"].strip()
        if isinstance(raw.get("tts_speed"), (int, float)):
            spd = float(raw["tts_speed"])
            if 0.25 <= spd <= 4.0:
                vs.tts.speed = round(spd, 2)
        if isinstance(raw.get("language"), str) and raw["language"].strip():
            vs.language = raw["language"].strip()
        if isinstance(raw.get("interrupt_enabled"), bool):
            vs.interrupt_enabled = raw["interrupt_enabled"]
        if isinstance(raw.get("auto_listen"), bool):
            vs.auto_listen = raw["auto_listen"]
        if isinstance(raw.get("auto_voice_response"), bool):
            vs.auto_voice_response = raw["auto_voice_response"]
        if isinstance(raw.get("stt_provider"), str) and raw["stt_provider"] in (
            "multilingual_gemini",
            "google_web",
            "faster_whisper",
            "vosk",
            "whisper",
        ):
            vs.stt_provider = raw["stt_provider"]
        if isinstance(raw.get("tts_provider"), str) and raw["tts_provider"] in (
            "edge",
            "winrt",
            "piper",
            "pyttsx3",
            "kokoro",
        ):
            vs.tts_provider = raw["tts_provider"]
        if isinstance(raw.get("emotion_enabled"), bool):
            vs.tts.emotion_enabled = raw["emotion_enabled"]
        return raw
    except Exception as exc:
        log.warning("Failed to load persisted voice_config.json: %s", exc)
        return {}


def _save_persisted_voice_config(settings: Any) -> None:
    """Atomically persist current `settings.voice` overrides to `voice_config.json`."""
    path = _voice_config_path(settings)
    if path is None:
        return
    try:
        vs = settings.voice
        payload = {
            "interaction_mode": vs.interaction_mode,
            "tts_voice": vs.tts.voice,
            "tts_speed": vs.tts.speed,
            "language": vs.language,
            "interrupt_enabled": bool(getattr(vs, "interrupt_enabled", True)),
            "auto_listen": bool(getattr(vs, "auto_listen", True)),
            "auto_voice_response": bool(getattr(vs, "auto_voice_response", True)),
            "stt_provider": vs.stt_provider,
            "tts_provider": vs.tts_provider,
            "emotion_enabled": bool(getattr(vs.tts, "emotion_enabled", True)),
        }
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".tmp.{secrets.token_hex(4)}")
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        tmp.replace(path)
    except Exception as exc:
        log.warning("Failed to persist voice_config.json: %s", exc)


def _get_brain(request: Request):
    """Get the SeyalAiBrain from app state."""
    return request.app.state.brain


async def _safe_send_json(ws: WebSocket, payload: dict[str, Any]) -> bool:
    """Send JSON payload over WebSocket with client state and disconnection safety."""
    try:
        state = getattr(ws, "client_state", None)
        # Check if connected or if ws is a unit test mock
        if state == WebSocketState.CONNECTED or state is None or "Mock" in type(ws).__name__:
            await ws.send_text(json.dumps(payload))
            return True
    except Exception as e:
        log.debug("WebSocket safe send notice: %s", e)
    return False


# ---------------------------------------------------------------------------
# Transcription
# ---------------------------------------------------------------------------


@router.post(
    "/transcribe",
    response_model=VoiceTranscribeResponse,
    summary="Transcribe audio to text",
    dependencies=[Depends(require_api_access)],
)
async def transcribe_audio(
    request: Request,
    audio: UploadFile = File(..., description="Audio file (WAV, 16kHz mono preferred)"),
    language: str = "auto",
) -> VoiceTranscribeResponse:
    """
    Upload an audio file and get the transcribed text.

    Supports WAV format (16kHz, 16-bit, mono recommended).
    """
    try:
        from seyal_ai.voice.audio_io import wav_bytes_to_audio

        settings = request.app.state.settings

        # Read audio file
        audio_bytes = await audio.read()
        if not audio_bytes:
            raise HTTPException(status_code=400, detail="Empty audio file")

        # Convert WAV to numpy array
        try:
            audio_data, sample_rate = wav_bytes_to_audio(audio_bytes)
        except Exception as e:
            raise HTTPException(
                status_code=400,
                detail="Invalid audio format. Please upload a WAV file.",
            ) from e

        # Transcribe using cached STT engine with multilingual language detection
        stt = _get_cached_stt_engine(settings.voice.stt_provider, language)
        trans_res = await stt.transcribe_with_language(audio_data, sample_rate, language)

        return VoiceTranscribeResponse(
            text=trans_res.text,
            language=trans_res.language,
            provider=stt.provider_name,
            success=True,
        )

    except STTError as e:
        return VoiceTranscribeResponse(
            text="",
            language=language,
            success=False,
            error=str(e),
        )
    except HTTPException:
        raise
    except Exception as e:
        log.error("Transcription error: %s", e)
        raise HTTPException(status_code=500, detail=f"Transcription failed: {e}") from e


# ---------------------------------------------------------------------------
# Synthesis
# ---------------------------------------------------------------------------


@router.post(
    "/synthesize",
    summary="Synthesize text to speech audio",
    dependencies=[Depends(require_api_access)],
)
async def synthesize_speech(
    request: Request,
    body: VoiceSynthesizeRequest,
) -> Response:
    """
    Convert text to speech audio.

    Returns audio bytes (MP3 for Edge TTS, WAV for pyttsx3).
    """
    try:
        settings = request.app.state.settings

        tts = _get_cached_tts_engine(
            provider_name=settings.voice.tts_provider,
            voice=body.voice or settings.voice.tts.voice,
            speed=body.speed or settings.voice.tts.speed,
            emotion_enabled=bool(getattr(settings.voice.tts, "emotion_enabled", True)),
        )

        audio_bytes = await tts.synthesize(body.text)

        # Determine content type based on actual synthesized audio container (supports fallback to WAV)
        is_wav = audio_bytes.startswith(b"RIFF") or settings.voice.tts_provider != "edge"
        content_type = "audio/wav" if is_wav else "audio/mpeg"
        filename = "speech.wav" if is_wav else "speech.mp3"

        return Response(
            content=audio_bytes,
            media_type=content_type,
            headers={
                "Content-Disposition": f"attachment; filename={filename}",
            },
        )

    except TTSError as e:
        raise HTTPException(status_code=500, detail=f"Synthesis failed: {e}") from e
    except Exception as e:
        log.error("Synthesis error: %s", e)
        raise HTTPException(status_code=500, detail=f"Synthesis failed: {e}") from e


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------


@router.get(
    "/config",
    response_model=VoiceConfigResponse,
    summary="Get voice configuration",
    dependencies=[Depends(require_api_access)],
)
async def get_voice_config(request: Request) -> VoiceConfigResponse:
    """Get the current voice configuration and pipeline status."""
    brain = _get_brain(request)
    settings = request.app.state.settings

    if brain.voice_pipeline is not None:
        status = brain.voice_pipeline.get_status()
        return VoiceConfigResponse(
            enabled=settings.voice.enabled,
            running=status["running"],
            state=status["state"],
            interaction_mode=status["interaction_mode"],
            language=status["language"],
            stt_provider=status["stt_provider"],
            tts_provider=status["tts_provider"],
            tts_voice=status["tts_voice"],
            tts_speed=status["tts_speed"],
            interrupt_enabled=status["interrupt_enabled"],
            auto_listen=bool(getattr(settings.voice, "auto_listen", True)),
            auto_voice_response=bool(getattr(settings.voice, "auto_voice_response", True)),
            emotion_enabled=bool(getattr(settings.voice.tts, "emotion_enabled", True)),
            vad_uses_silero=status["vad_uses_silero"],
        )

    return VoiceConfigResponse(
        enabled=settings.voice.enabled,
        running=False,
        state="stopped",
        interaction_mode=settings.voice.interaction_mode,
        language=settings.voice.language,
        stt_provider=settings.voice.stt_provider,
        tts_provider=settings.voice.tts_provider,
        tts_voice=settings.voice.tts.voice,
        tts_speed=settings.voice.tts.speed,
        interrupt_enabled=settings.voice.interrupt_enabled,
        auto_listen=bool(getattr(settings.voice, "auto_listen", True)),
        auto_voice_response=bool(getattr(settings.voice, "auto_voice_response", True)),
        emotion_enabled=bool(getattr(settings.voice.tts, "emotion_enabled", True)),
    )


@router.put(
    "/config",
    response_model=VoiceConfigResponse,
    summary="Update voice configuration",
    dependencies=[Depends(require_api_access)],
)
async def update_voice_config(
    request: Request,
    body: VoiceConfigUpdate,
) -> VoiceConfigResponse:
    """Update voice configuration (persisted to disk and applied to running pipeline if active)."""
    brain = _get_brain(request)
    settings = request.app.state.settings
    pipeline = brain.voice_pipeline

    if body.interaction_mode is not None:
        raw_mode = body.interaction_mode.strip()
        # Accept frontend trigger aliases ('hands_free' / 'push_to_talk') gracefully
        if raw_mode == "hands_free":
            settings.voice.auto_listen = True
            if settings.voice.interaction_mode == "text_only":
                settings.voice.interaction_mode = "voice_and_text"
        elif raw_mode == "push_to_talk":
            settings.voice.auto_listen = False
            if settings.voice.interaction_mode == "text_only":
                settings.voice.interaction_mode = "voice_and_text"
        elif raw_mode in ("voice_and_text", "voice_only", "text_only"):
            settings.voice.interaction_mode = raw_mode
            if pipeline is not None:
                try:
                    pipeline.interaction_mode = raw_mode
                except ValueError as e:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Invalid interaction mode: {body.interaction_mode}",
                    ) from e
        else:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid interaction mode: {body.interaction_mode}",
            )

    if body.tts_voice is not None:
        clean_voice = body.tts_voice.strip()
        if not clean_voice:
            raise HTTPException(status_code=400, detail="tts_voice cannot be blank.")
        settings.voice.tts.voice = clean_voice
        if pipeline is not None:
            pipeline.tts_engine.voice = clean_voice

    if body.tts_speed is not None:
        settings.voice.tts.speed = round(float(body.tts_speed), 2)
        if pipeline is not None:
            pipeline.tts_engine.speed = settings.voice.tts.speed

    if body.language is not None:
        clean_lang = body.language.strip()
        if not clean_lang:
            raise HTTPException(status_code=400, detail="language cannot be blank.")
        settings.voice.language = clean_lang
        if pipeline is not None:
            pipeline.language = clean_lang

    if body.interrupt_enabled is not None:
        settings.voice.interrupt_enabled = bool(body.interrupt_enabled)
        if pipeline is not None:
            pipeline.interrupt_enabled = bool(body.interrupt_enabled)

    if body.auto_listen is not None:
        settings.voice.auto_listen = bool(body.auto_listen)

    if body.auto_voice_response is not None:
        settings.voice.auto_voice_response = bool(body.auto_voice_response)

    if body.stt_provider is not None:
        stt_val = body.stt_provider.strip().lower()
        if stt_val not in ("multilingual_gemini", "google_web", "faster_whisper", "vosk", "whisper"):
            raise HTTPException(status_code=400, detail=f"Invalid stt_provider: {body.stt_provider}")
        settings.voice.stt_provider = stt_val

    if body.tts_provider is not None:
        tts_val = body.tts_provider.strip().lower()
        if tts_val not in ("edge", "winrt", "piper", "pyttsx3", "kokoro"):
            raise HTTPException(status_code=400, detail=f"Invalid tts_provider: {body.tts_provider}")
        settings.voice.tts_provider = tts_val

    if body.emotion_enabled is not None:
        settings.voice.tts.emotion_enabled = bool(body.emotion_enabled)

    _save_persisted_voice_config(settings)
    return await get_voice_config(request)


@router.get(
    "/status",
    response_model=VoiceStatusResponse,
    summary="Get detailed voice status with available voices",
    dependencies=[Depends(require_api_access)],
)
async def get_voice_status(request: Request) -> VoiceStatusResponse:
    """Get detailed voice pipeline status including available voices."""
    config = await get_voice_config(request)

    # Get available voices
    voices: list[dict[str, str]] = []
    try:
        from seyal_ai.voice.tts import TTSEngine

        settings = request.app.state.settings
        tts = TTSEngine(provider_name=settings.voice.tts_provider)
        voices = await tts.list_voices()
    except Exception as e:
        log.debug("Could not list voices: %s", e)

    return VoiceStatusResponse(
        pipeline=config,
        available_voices=voices[:20],  # Limit to 20 voices
    )


# ---------------------------------------------------------------------------
# Pipeline Control
# ---------------------------------------------------------------------------


@router.post("/start", summary="Start the voice pipeline", dependencies=[Depends(require_api_access)])
async def start_voice(request: Request) -> dict:
    """Start the voice pipeline for real-time voice interaction."""
    brain = _get_brain(request)

    if brain.is_voice_active:
        return {"status": "already_running", "message": "Voice pipeline is already running"}

    try:
        await brain.start_voice()
        return {"status": "started", "message": "Voice pipeline started"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to start voice: {e}") from e


@router.post("/stop", summary="Stop the voice pipeline", dependencies=[Depends(require_api_access)])
async def stop_voice(request: Request) -> dict:
    """Stop the voice pipeline."""
    brain = _get_brain(request)

    if not brain.is_voice_active:
        return {"status": "already_stopped", "message": "Voice pipeline is not running"}

    await brain.stop_voice()
    return {"status": "stopped", "message": "Voice pipeline stopped"}


# ---------------------------------------------------------------------------
# Realtime WebSocket Audio Streaming & Instant Barge-In
# ---------------------------------------------------------------------------


@router.websocket("/ws")
async def voice_websocket_stream(websocket: WebSocket) -> None:
    """
    Bidirectional Real-Time Voice WebSocket.

    - Receives streaming 16kHz 16-bit Mono PCM audio chunks directly from client mic.
    - Runs Voice Activity Detection (Silero VAD / Energy filter).
    - Emits instant 'barge_in' event if user speaks while assistant is speaking.
    - Performs fast STT transcription on silence boundary and emits 'transcript' event.
    """
    ws_user = await verify_websocket_access(websocket)
    if ws_user is None:
        await websocket.close(code=1008, reason="Authentication required")
        return

    await websocket.accept()
    log.info("Client connected to Realtime Voice WebSocket (/voice/ws)")

    from seyal_ai.voice.vad import VADState, VoiceActivityDetector

    ws_settings = getattr(websocket.app.state, "settings", None)
    try:
        raw_energy = int(ws_settings.voice.vad.energy_threshold)
    except Exception:
        raw_energy = 240
    vad_energy_threshold = max(220, raw_energy)

    vad = VoiceActivityDetector(
        sample_rate=16000,
        silence_threshold_ms=780,
        min_speech_ms=220,
        energy_threshold=vad_energy_threshold,
    )
    vad.reset()

    language = (
        getattr(ws_settings.voice, "language", "auto")
        if ws_settings is not None and hasattr(ws_settings, "voice")
        else "auto"
    )
    interrupt_enabled = (
        bool(getattr(ws_settings.voice, "interrupt_enabled", True))
        if ws_settings is not None and hasattr(ws_settings, "voice")
        else True
    )
    is_speaking_turn = False
    last_speaking_end_ts: float = 0.0
    speech_chunks: list[np.ndarray] = []
    preroll_chunks: deque[np.ndarray] = deque(maxlen=6)
    max_speech_rms: float = 0.0
    last_interim_time = 0.0
    interim_task: asyncio.Task | None = None
    current_turn_seq = 0

    try:
        # Acknowledge connection
        await _safe_send_json(websocket, {
            "event": "connected",
            "message": "Seyal AI Realtime Voice Connected",
            "sample_rate": 16000,
            "language": language,
            "interrupt_enabled": interrupt_enabled,
        })

        while True:
            message = await websocket.receive()
            if message.get("type") == "websocket.disconnect":
                log.info("Client disconnected from Realtime Voice WebSocket")
                break
            if "text" in message and message["text"]:
                try:
                    payload = json.loads(message["text"])
                    msg_type = payload.get("type", "")

                    if msg_type == "config":
                        if "language" in payload and isinstance(payload["language"], str):
                            language = payload["language"]
                            log.info("Realtime Voice language updated to: %s", language)
                        if "interrupt_enabled" in payload and isinstance(payload["interrupt_enabled"], bool):
                            interrupt_enabled = payload["interrupt_enabled"]
                            log.info("Realtime Voice interrupt_enabled updated to: %s", interrupt_enabled)
                    elif msg_type == "assistant_speaking":
                        was_speaking = is_speaking_turn
                        is_speaking_turn = bool(payload.get("status", False))
                        if is_speaking_turn:
                            speech_chunks.clear()
                            preroll_chunks.clear()
                            max_speech_rms = 0.0
                        elif was_speaking:
                            last_speaking_end_ts = time.monotonic()
                    elif msg_type == "ping":
                        await _safe_send_json(websocket, {"event": "pong"})
                except Exception as parse_err:
                    log.debug("WebSocket text message parse error: %s", parse_err)

            elif "bytes" in message and message["bytes"]:
                raw_bytes = message["bytes"]
                if len(raw_bytes) == 0:
                    continue

                # Interpret bytes as 16-bit signed PCM
                chunk_int16 = np.frombuffer(raw_bytes, dtype=np.int16)
                chunk_rms = float(np.sqrt(np.mean(chunk_int16.astype(np.float32) ** 2)))
                in_echo_grace = (not is_speaking_turn) and ((time.monotonic() - last_speaking_end_ts) < 0.55)
                if in_echo_grace and chunk_rms < max(900.0, vad_energy_threshold * 3.0):
                    # Ignore residual speaker reverb immediately between TTS sentences
                    continue
                vad_state = vad.process_chunk(chunk_int16, is_assistant_speaking=is_speaking_turn)

                if vad_state == VADState.IDLE:
                    if not is_speaking_turn:
                        preroll_chunks.append(chunk_int16)

                elif vad_state == VADState.SPEECH:
                    if is_speaking_turn:
                        if not interrupt_enabled:
                            # Barge-in disabled by user setting: ignore mic audio while assistant speaks
                            continue
                        if chunk_rms < max(1100.0, vad_energy_threshold * 3.8):
                            # Reject laptop speaker echo / soft room noise while assistant is speaking
                            continue
                        # Acoustic Barge-In: User spoke while assistant was speaking!
                        log.info("Acoustic barge-in detected mid-speech: muting playback and capturing speech")
                        is_speaking_turn = False
                        current_turn_seq += 1
                        if preroll_chunks and not speech_chunks:
                            speech_chunks.extend(preroll_chunks)
                            preroll_chunks.clear()
                        max_speech_rms = chunk_rms
                        # Notify frontend immediately to silence playback
                        await _safe_send_json(websocket, {
                            "event": "barge_in",
                            "message": "Acoustic interruption detected",
                        })
                        await _safe_send_json(websocket, {
                            "event": "speech_started",
                            "message": "User started speaking",
                        })
                    elif len(speech_chunks) == 0:
                        current_turn_seq += 1
                        if preroll_chunks:
                            speech_chunks.extend(preroll_chunks)
                            preroll_chunks.clear()
                        max_speech_rms = 0.0
                        # Immediate notification to frontend that user started speaking
                        await _safe_send_json(websocket, {
                            "event": "speech_started",
                            "message": "User started speaking",
                        })
                    # Track peak chunk RMS (avoids dilution from pre-roll & trailing silence)
                    max_speech_rms = max(max_speech_rms, chunk_rms)
                    # PRESERVE all speech chunks (do not clear user's words on barge-in)
                    speech_chunks.append(chunk_int16)

                    # Only run background google_web interim STT when google_web is the active STT provider
                    # (avoids rate-limiting and unwanted interim noise interrupts in Voice-Only mode)
                    active_stt_prov = str(
                        getattr(getattr(ws_settings, "voice", None), "stt_provider", "multilingual_gemini")
                        or "multilingual_gemini"
                    )
                    now = time.time()
                    total_samples = sum(len(c) for c in speech_chunks)
                    if (
                        active_stt_prov == "google_web"
                        and total_samples >= 12000
                        and (now - last_interim_time >= 1.25)
                        and (interim_task is None or interim_task.done())
                    ):
                        last_interim_time = now
                        current_audio = np.concatenate(speech_chunks)
                        curr_lang = language
                        seq = current_turn_seq

                        async def _stream_interim(
                            audio_data: np.ndarray,
                            lang: str,
                            turn_seq: int,
                            expected_seq: int = seq,
                        ):
                            try:
                                fast_stt = _get_cached_stt_engine("google_web", lang)
                                res = await fast_stt.transcribe_with_language(
                                    audio_data, 16000, lang, fast_interim=True
                                )
                                if res.text and res.text.strip() and turn_seq == expected_seq:
                                    await _safe_send_json(websocket, {
                                        "event": "interim_transcript",
                                        "text": res.text.strip(),
                                        "language": res.language,
                                    })
                            except Exception as interim_err:
                                log.debug("Realtime interim STT notice: %s", interim_err)

                        interim_task = asyncio.create_task(_stream_interim(current_audio, curr_lang, seq))

                elif vad_state == VADState.SILENCE and speech_chunks:
                    # Include final trailing chunk so word endings are never clipped
                    speech_chunks.append(chunk_int16)
                    full_audio = np.concatenate(speech_chunks)
                    speech_chunks = []
                    preroll_chunks.clear()
                    captured_max_rms = max_speech_rms
                    max_speech_rms = 0.0
                    vad.reset()

                    # Minimum duration check (~0.25s) and sweet-spot peak-chunk vocal energy + amplitude check
                    peak_amp = float(np.max(np.abs(full_audio)))
                    min_peak_rms = max(220.0, vad_energy_threshold * 0.90)
                    if len(full_audio) >= 4000 and captured_max_rms >= min_peak_rms and peak_amp >= 550.0:
                        try:
                            # Default to multilingual_gemini (preserves full mixed Tamil/Tanglish/English)
                            stt_prov = "multilingual_gemini"
                            try:
                                settings = getattr(websocket.app.state, "settings", None)
                                if settings and settings.voice.stt_provider:
                                    stt_prov = settings.voice.stt_provider
                            except Exception:
                                pass

                            stt = _get_cached_stt_engine(stt_prov, language)
                            trans_res = await stt.transcribe_with_language(full_audio, 16000, language)

                            # Turn complete: cancel any residual interim task and advance turn sequence
                            current_turn_seq += 1
                            if interim_task and not interim_task.done():
                                interim_task.cancel()
                            interim_task = None

                            if trans_res.text and trans_res.text.strip():
                                await _safe_send_json(websocket, {
                                    "event": "transcript",
                                    "text": trans_res.text.strip(),
                                    "language": trans_res.language,
                                })
                            else:
                                await _safe_send_json(websocket, {
                                    "event": "stt_empty",
                                    "message": "Speech could not be recognized",
                                    "language": language,
                                })
                        except Exception as stt_err:
                            current_turn_seq += 1
                            if interim_task and not interim_task.done():
                                interim_task.cancel()
                            interim_task = None
                            log.debug("Realtime STT transcribe notice: %s", stt_err)
                            await _safe_send_json(websocket, {
                                "event": "stt_error",
                                "error": str(stt_err),
                                "language": language,
                            })
                    else:
                        current_turn_seq += 1
                        if interim_task and not interim_task.done():
                            interim_task.cancel()
                        interim_task = None

    except WebSocketDisconnect:
        log.info("Client disconnected from Realtime Voice WebSocket")
    except Exception as e:
        log.error("Realtime Voice WebSocket error: %s", e)
    finally:
        if interim_task and not interim_task.done():
            interim_task.cancel()
        interim_task = None
        speech_chunks.clear()

