"""
Seyal AI — Gemini Live Real-Time Bidirectional Voice Engine.

Provides sub-second full-duplex 16kHz PCM in -> 24kHz native audio out streaming
with live input/output transcriptions, native barge-in, and direct tool calling
into Seyal AI's 71 backend tools and parallel worker queue.

Automatically yields to the local offline pipeline (Faster-Whisper + WinRT TTS)
whenever the network/API key is unavailable or all live model rungs fail.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from typing import Any

from google import genai
from google.genai import types

from seyal_ai.utils.logging import get_logger

log = get_logger("voice.live_engine")

# Verified live model ladder (tried left-to-right on handshake)
LIVE_MODEL_LADDER: tuple[str, ...] = (
    "models/gemini-3.1-flash-live-preview",
    "models/gemini-2.5-flash-native-audio-latest",
    "models/gemini-2.5-flash-native-audio-preview-12-2025",
)

LIVE_VOICES: tuple[str, ...] = (
    "Aoede",
    "Puck",
    "Charon",
    "Kore",
    "Fenrir",
    "Leda",
    "Orus",
    "Zephyr",
)

DEFAULT_LIVE_VOICE = "Aoede"

_MALE_VOICE_HINTS = ("valluvar", "ravi", "andrew", "brian", "puck", "charon", "fenrir", "orus", "male")
_FEMALE_VOICE_HINTS = ("pallavi", "heera", "ava", "emma", "aoede", "kore", "leda", "zephyr", "female")

_ACTIVE_SESSIONS = 0


class LiveEngineUnavailableError(RuntimeError):
    """Raised when no Gemini Live model can be connected (triggers offline fallback)."""


def resolve_live_voice_name(voice_hint: str | None) -> str:
    """Map a Seyal AI / Edge / WinRT voice hint cleanly to a valid Gemini Live voice."""
    raw = (voice_hint or "").strip()
    if not raw:
        return DEFAULT_LIVE_VOICE
    for canonical in LIVE_VOICES:
        if raw.lower() == canonical.lower():
            return canonical
    lower = raw.lower()
    if any(hint in lower for hint in _MALE_VOICE_HINTS):
        return "Puck"
    if any(hint in lower for hint in _FEMALE_VOICE_HINTS):
        return "Aoede"
    return DEFAULT_LIVE_VOICE


def resolve_gemini_api_key(settings: Any | None = None) -> str:
    """Resolve the active Gemini API key from environment or settings."""
    env_key = (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip()
    if env_key:
        return env_key
    if settings is not None:
        key = str(getattr(getattr(settings, "llm", None), "gemini_api_key", "") or "").strip()
        if key:
            return key
    try:
        from seyal_ai.core.config import load_settings

        loaded = load_settings()
        return str(getattr(getattr(loaded, "llm", None), "gemini_api_key", "") or "").strip()
    except Exception:
        return ""


def build_live_system_instruction(settings: Any | None = None, language: str = "auto") -> str:
    """Build a crisp voice-first Seyal AI system instruction with persona & standing rules."""
    persona_block = ""
    try:
        from seyal_ai.services.user_knowledge_service import get_user_knowledge_service

        if settings is not None and getattr(settings, "resolved_data_dir", None) is not None:
            hub_path = settings.resolved_data_dir / "user_knowledge_hub.json"
            persona_block = get_user_knowledge_service(
                storage_path=hub_path
            ).build_persona_prompt_snippet(max_chars=700)
        else:
            persona_block = get_user_knowledge_service().build_persona_prompt_snippet(max_chars=700)
    except Exception:
        persona_block = ""

    lang_note = (
        f"Preferred language hint: {language}. Always match the language of the user's most recent utterance "
        "(friendly Tanglish if they speak Tanglish, Tamil if Tamil, English if English)."
        if language and language.lower() != "auto"
        else "Always match the language of the user's most recent utterance "
        "(friendly Tanglish if they speak Tanglish, Tamil if Tamil, English if English)."
    )

    lines = [
        "You are Seyal AI, a voice-first autonomous personal AI operating system running on Windows.",
        "Speak directly in 1 to 2 natural, concise spoken sentences. Never use markdown bullets, tables, asterisks, or emojis.",
        lang_note,
        "Acknowledge before a silence: before calling any slow desktop, document, research, camera, or phone tool, "
        "say one short natural sentence naming what you are doing, then call the tool immediately in the same turn.",
        "For instant actions (opening an app, setting a reminder, checking system info), just call the tool and report the result plainly.",
        "Use run_seyal_task for documents (PDF/Word/Excel/PPT), web research, 3D/Arc Reactor/Blender studio work, "
        "Android phone control, file tasks, or multi-step compound requests.",
        "Never pretend you executed a task without actually calling its tool.",
    ]
    if persona_block:
        lines.extend(["", "User Personal Context & Active Standing Rules:", persona_block])
    return "\n".join(lines)


def build_live_tool_declarations() -> list[dict[str, Any]]:
    """Return 9 compact Gemini Live function declarations covering all Seyal AI capabilities."""
    return [
        {
            "name": "run_seyal_task",
            "description": (
                "Execute any autonomous Seyal AI task including laptop actions, PDF/Word/Excel/PPT "
                "creation or reading, deep web research, 3D/Arc Reactor/Blender generation, Android "
                "ADB phone control, or compound parallel multi-tasks."
            ),
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "goal": {
                        "type": "STRING",
                        "description": "Natural language task description to execute.",
                    }
                },
                "required": ["goal"],
            },
        },
        {
            "name": "open_application",
            "description": "Launch a desktop application on Windows (e.g., chrome, notepad, vscode, calculator, edge).",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "app_name": {
                        "type": "STRING",
                        "description": "Application name to open.",
                    }
                },
                "required": ["app_name"],
            },
        },
        {
            "name": "set_reminder",
            "description": (
                "Schedule a proactive one-time spoken reminder. Supports relative times "
                "('in 2 minutes', '5 minutes la', 'in 1 hour') and clock times ('7:30 PM', '19:30')."
            ),
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "title": {"type": "STRING", "description": "What to remind the user about."},
                    "target_time": {"type": "STRING", "description": "When to remind (e.g. 'in 2 minutes', '7:30 PM')."},
                    "notes": {"type": "STRING", "description": "Optional extra details."},
                },
                "required": ["title"],
            },
        },
        {
            "name": "remember_user_fact",
            "description": "Save a personal user bio-data fact or preference (name, college, habit, goal, etc.).",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "key": {"type": "STRING", "description": "Fact label."},
                    "value": {"type": "STRING", "description": "Fact value to remember."},
                },
                "required": ["key", "value"],
            },
        },
        {
            "name": "add_standing_rule",
            "description": "Save a permanent standing rule Seyal AI must always follow.",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "title": {"type": "STRING", "description": "Short rule title."},
                    "description": {"type": "STRING", "description": "Exact directive to always follow."},
                },
                "required": ["title"],
            },
        },
        {
            "name": "list_reminders_and_profile",
            "description": "Read all pending one-time reminders, stored bio-data facts, and active standing rules.",
            "parameters": {
                "type": "OBJECT",
                "properties": {},
            },
        },
        {
            "name": "get_system_info",
            "description": "Get live CPU usage, RAM usage, disk usage, battery percentage, and open window count.",
            "parameters": {
                "type": "OBJECT",
                "properties": {},
            },
        },
        {
            "name": "inspect_camera",
            "description": "Capture a webcam frame to detect objects, scan QR/barcodes, or read visible text via OCR.",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "question": {"type": "STRING", "description": "Optional question about what is in front of the camera."},
                },
            },
        },
        {
            "name": "undo_last_action",
            "description": (
                "Undo the most recent reversible file or system action performed by Seyal AI "
                "(create/edit/rename/move/copy/folder/delete file, volume, or brightness), "
                "or list recent actions that can be undone."
            ),
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "action": {
                        "type": "STRING",
                        "description": "Either 'undo' (default) to revert the last change, or 'list' to view recent undoable actions.",
                    },
                },
            },
        },
    ]


async def execute_live_tool(
    name: str,
    args: dict[str, Any] | None = None,
    brain: Any | None = None,
) -> tuple[bool, str]:
    """Execute a Gemini Live tool call safely without raising exceptions."""
    params = dict(args or {})
    try:
        if name == "get_system_info":
            from seyal_ai.services.awareness import get_awareness_service

            live = get_awareness_service().get_live_telemetry()
            sys_info = live.get("system_info") or {}
            cpu = (sys_info.get("cpu") or {}).get("current_percent", 0)
            ram = (sys_info.get("ram") or {}).get("used_percent", 0)
            disk = (sys_info.get("disk") or {}).get("used_percent", 0)
            batt = sys_info.get("battery")
            batt_str = f", Battery {batt.get('percent')}%" + (" (charging)" if batt.get("power_plugged") else " (unplugged)") if batt else ""
            wins = live.get("open_windows_count", 0)
            return True, f"CPU {cpu:.0f}%, RAM {ram:.0f}%, Disk {disk:.0f}%{batt_str}, {wins} open windows."

        if name == "run_seyal_task":
            goal = str(params.get("goal") or "").strip()
            if not goal:
                return False, "Missing required 'goal' parameter."
            cu_agent = getattr(brain, "_computer_use_agent", None) if brain is not None else None
            if cu_agent is not None:
                res = await cu_agent.run_goal(goal)
                ok = res.get("status", "completed") not in ("failed", "permission_blocked", "stopped")
                narr = str(res.get("narration") or res.get("error") or "Task completed.").strip()
                return ok, narr[:600]
            orch = getattr(brain, "_orchestrator", None) if brain is not None else None
            if orch is not None:
                res = await orch.run_autonomous_goal(goal)
                return bool(res.get("success", True)), str(res.get("narration") or "Done.")[:600]
            return False, "Seyal AI task engine is not initialized yet."

        # Direct tool execution through Brain's ToolExecutor when available
        executor = getattr(brain, "_executor", None) if brain is not None else None
        if executor is not None:
            result = await executor.execute(tool_name=name, parameters=params)
            return bool(result.success), str(result.output or "")[:600]

        # Lightweight standalone fallback for personal hub & undo tools (tests / brain-less probes)
        if name == "undo_last_action":
            from seyal_ai.tools.system.undo_tools import UndoLastActionTool

            res = await UndoLastActionTool().execute(**params)
            return bool(res.success), str(res.output or "")[:600]

        if name in ("set_reminder", "remember_user_fact", "add_standing_rule", "list_reminders_and_profile"):
            from seyal_ai.tools.personal import get_personal_hub_tools

            tool_map = {t.name: t for t in get_personal_hub_tools()}
            tool = tool_map.get(name)
            if tool is not None:
                res = await tool.execute(**params)
                return bool(res.success), str(res.output or "")[:600]

        return False, f"Tool '{name}' is unavailable right now."
    except Exception as exc:
        log.warning("Live tool '%s' execution error: %s", name, exc)
        return False, f"Error executing {name}: {exc}"


def get_live_engine_status(settings: Any | None = None) -> dict[str, Any]:
    """Return Gemini Live voice engine availability and runtime metadata."""
    has_key = bool(resolve_gemini_api_key(settings))
    return {
        "available": has_key,
        "configured_model": LIVE_MODEL_LADDER[0],
        "ladder": list(LIVE_MODEL_LADDER),
        "voices": list(LIVE_VOICES),
        "default_voice": DEFAULT_LIVE_VOICE,
        "active_sessions": _ACTIVE_SESSIONS,
        "fallback_engine": "faster_whisper + winrt",
    }


class GeminiLiveVoiceSession:
    """Manages a single bidirectional Gemini Live audio+tool WebSocket session."""

    def __init__(
        self,
        settings: Any | None = None,
        brain: Any | None = None,
        voice: str | None = None,
        language: str = "auto",
    ) -> None:
        self._settings = settings
        self._brain = brain
        self.voice_name = resolve_live_voice_name(voice)
        self.language = language or "auto"
        self.model_name: str = ""
        self.resume_handle: str | None = None
        self._api_key = resolve_gemini_api_key(settings)
        self._client: genai.Client | None = None
        self._cm: Any | None = None
        self._session: Any | None = None
        self._counted = False

    async def connect(self) -> None:
        """Open a live session using the first working model in LIVE_MODEL_LADDER."""
        global _ACTIVE_SESSIONS
        if not self._api_key:
            raise LiveEngineUnavailableError("No Gemini API key configured.")

        self._client = genai.Client(
            api_key=self._api_key,
            http_options={"api_version": "v1alpha"},
        )
        system_instruction = build_live_system_instruction(self._settings, language=self.language)
        tool_decls = build_live_tool_declarations()

        last_err: Exception | None = None
        for model_name in LIVE_MODEL_LADDER:
            base_kwargs: dict[str, Any] = {
                "response_modalities": ["AUDIO"],
                "speech_config": types.SpeechConfig(
                    voice_config=types.VoiceConfig(
                        prebuilt_voice_config=types.PrebuiltVoiceConfig(
                            voice_name=self.voice_name
                        )
                    )
                ),
                "system_instruction": system_instruction,
                "input_audio_transcription": types.AudioTranscriptionConfig(),
                "output_audio_transcription": types.AudioTranscriptionConfig(),
                "tools": [{"function_declarations": tool_decls}],
            }
            enhanced_kwargs: dict[str, Any] = {
                **base_kwargs,
                "context_window_compression": types.ContextWindowCompressionConfig(
                    sliding_window=types.SlidingWindow()
                ),
                "realtime_input_config": types.RealtimeInputConfig(
                    automatic_activity_detection=types.AutomaticActivityDetection(
                        silence_duration_ms=450,
                        prefix_padding_ms=120,
                    )
                ),
            }
            for attempt_label, cfg_kwargs in (("tuned", enhanced_kwargs), ("plain", base_kwargs)):
                try:
                    config = types.LiveConnectConfig(**cfg_kwargs)
                    cm = self._client.aio.live.connect(model=model_name, config=config)
                    session = await cm.__aenter__()
                    self._cm = cm
                    self._session = session
                    self.model_name = model_name
                    _ACTIVE_SESSIONS += 1
                    self._counted = True
                    log.info(
                        "Gemini Live connected: model=%s mode=%s voice=%s lang=%s",
                        model_name,
                        attempt_label,
                        self.voice_name,
                        self.language,
                    )
                    return
                except Exception as exc:
                    last_err = exc
                    log.warning(
                        "Gemini Live handshake failed on %s (%s): %s",
                        model_name,
                        attempt_label,
                        exc,
                    )

        raise LiveEngineUnavailableError(
            f"All Gemini Live models failed: {last_err}"
        )

    async def send_audio_pcm16(self, pcm_bytes: bytes) -> None:
        if self._session is None or not pcm_bytes:
            return
        await self._session.send_realtime_input(
            audio=types.Blob(data=pcm_bytes, mime_type="audio/pcm;rate=16000")
        )

    async def send_text(self, text: str) -> None:
        if self._session is None or not text.strip():
            return
        await self._session.send_realtime_input(text=text.strip())

    async def send_tool_responses(self, responses: list[types.FunctionResponse]) -> None:
        if self._session is None or not responses:
            return
        await self._session.send_tool_response(function_responses=responses)

    async def receive(self) -> AsyncIterator[Any]:
        """Yield responses continuously across multiple turns until the session closes."""
        while self._session is not None:
            got_any = False
            async for resp in self._session.receive():
                got_any = True
                sru = getattr(resp, "session_resumption_update", None)
                if sru is not None and getattr(sru, "resumable", False):
                    handle = getattr(sru, "new_handle", None)
                    if handle:
                        self.resume_handle = str(handle)
                yield resp
            if not got_any:
                break

    async def close(self) -> None:
        global _ACTIVE_SESSIONS
        if self._counted:
            _ACTIVE_SESSIONS = max(0, _ACTIVE_SESSIONS - 1)
            self._counted = False
        cm = self._cm
        self._cm = None
        self._session = None
        if cm is not None:
            try:
                await cm.__aexit__(None, None, None)
            except Exception as exc:
                log.debug("Gemini Live close notice: %s", exc)
