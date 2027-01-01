"""
Seyal AI Orchestrator.

Implements the agentic loop: the core cycle of
  User Input → LLM → Tool Calls → Results → LLM → Response
This is the engine that turns Seyal AI from a chatbot into an agent.
"""

from __future__ import annotations

from typing import Any

from seyal_ai.core.context import ContextManager
from seyal_ai.llm.providers.base import LLMMessage, ModelTier
from seyal_ai.llm.router import ModelRouter
from seyal_ai.tools.executor import ToolExecutor
from seyal_ai.tools.registry import ToolRegistry
from seyal_ai.utils.events import get_event_bus
from seyal_ai.utils.logging import get_logger, print_thinking

log = get_logger("core.orchestrator")

# Maximum iterations of the agentic loop to prevent infinite tool-call chains
MAX_AGENT_ITERATIONS = 10

# Specific action intents that genuinely require local OS tools
_TOOL_INTENT_COMMANDS = {
    "open ", "launch ", "start ", "close ", "kill ", "stop ", "terminate ",
    "screenshot", "capture screen", "capture photo", "take photo", "record screen",
    "volume ", "mute", "unmute", "brightness ",
    "shutdown", "restart", "sleep pc", "lock pc", "lock screen",
    "wifi ", "bluetooth ", "ip address", "system specs", "hardware status", "diagnostic",
    "delete file", "delete ", "create file", "create folder", "search file", "find file",
    "list files", "read file", "edit file", "rename ", "move file", "copy file",
    "compress ", "extract ", "transfer ", "send to phone", "send to device",
    "run command", "execute command", "powershell",
    "google search", "navigate to", "open website", "open url",
    # Autonomous Studio & Personal Worker Triggers
    "camera", "webcam", "qr code", "barcode", "scan qr", "scan barcode",
    "create pdf", "pdf create", "make pdf", "generate pdf",
    "create docx", "create word", "word doc", "word file", "docx",
    "create excel", "excel sheet", "xlsx", "spreadsheet",
    "create ppt", "powerpoint", "pptx", "slide deck", "presentation",
    "read pdf", "read document", "compare document", "compare pdf",
    "research ", "deep research", "web search", "latest news",
    "3d model", "arc reactor", "blender script", "generate image", "create image",
    "android", "adb", "phone-la", "phone la", "my phone", "mobile-la", "mobile la",
    "remind me", "remind pannu", "reminder", "reminders",
    "remember that", "remember my", "save rule", "standing rule", "always reply",
    "always call me", "my bio", "my profile", "nyabagam", "nabagam",
    "top news", "show news", "news kaattu", "play youtube", "youtube-la",
    "play video", "quiz me", "start quiz", "quiz podu", "show review", "show summary",
    "undo", "undo pannu", "revert last", "take it back", "roll back", "rollback",
    "enna undo", "what can be undone", "undo history",
    "check in", "check-in", "checkin", "proactive", "snooze check", "mute check",
    "do not disturb", "quiet hours",
    "clap to launch", "clap-to-launch", "double clap", "clap detect",
    "clap launch", "clap mode", "clap status",
    "plugin", "plugins", "reload plugin", "whatsapp", "telegram",
    "meeting notes", "meeting transcript", "flight", "flights", "train ticket",
    "google docs", "google sheets", "calendar event", "ics",
    "game update", "winget", "create plugin", "custom plugin",
    "analyze csv", "data analysis", "diagram", "flowchart", "mermaid",
    "knowledge note", "vault note", "scaffold project", "create project",
    "task board", "kanban", "add task",
}

# Category-specific action triggers for Smart Tool Pruning
_CATEGORY_INTENT_PATTERNS: dict[str, tuple[str, ...]] = {
    "system": (
        "volume", "mute", "unmute", "sound", "audio",
        "brightness", "battery", "power", "shutdown", "restart",
        "sleep pc", "lock pc", "lock screen", "system info", "specs", "current time",
        "undo", "revert", "rollback", "roll back", "take it back",
        "clap to launch", "clap-to-launch", "double clap", "clap detect",
        "clap launch", "clap mode", "clap status",
    ),
    "vision": (
        "screenshot", "capture screen", "capture photo", "take photo", "record screen",
        "describe screen", "read screen", "screen ocr", "read screen text",
        "camera", "webcam", "qr", "barcode", "in front of camera",
    ),
    "documents": (
        "pdf", "docx", "word doc", "word file", "excel", "xlsx", "spreadsheet",
        "powerpoint", "pptx", "presentation", "slide", "document", "compare doc",
    ),
    "browser": (
        "google search", "search web", "search internet", "browse ", "open website",
        "open url", "navigate to", "chrome", "firefox", "edge browser", "web page",
        "research", "deep research", "latest news", "search online",
    ),
    "creative": (
        "3d ", "arc reactor", "glb", "obj", "stl", "blender", "bpy",
        "generate image", "create image", "cyber drone", "hologram crystal",
    ),
    "application": (
        "open ", "launch ", "close ", "kill ", "switch app", "list apps", "running apps",
    ),
    "files": (
        "file", "folder", "directory", "create file", "delete file", "read file",
        "edit file", "search file", "list files", "save file", "archive", "compress",
    ),
    "terminal": (
        "terminal", "powershell", "cmd ", "run command", "execute command", "shell",
    ),
    "devices": (
        "device", "bluetooth", "wifi", "network", "ip address", "hardware status",
        "android", "adb", "phone", "mobile",
    ),
    "personal": (
        "remind", "reminder", "remember", "standing rule", "always call", "always reply",
        "always warn", "profile", "bio-data", "biodata", "my college", "my course",
        "my name", "my habit", "my goal", "nyabagam", "nabagam",
        "check in", "check-in", "checkin", "proactive", "snooze check", "mute check",
        "do not disturb", "quiet hours",
    ),
    "hud": (
        "news", "headlines", "youtube", "play video", "quiz", "show review", "show summary",
    ),
    "plugins": (
        "plugin", "plugins", "reload plugin", "whatsapp", "telegram",
        "meeting notes", "meeting transcript", "flight", "flights", "train ticket",
        "google docs", "google sheets", "calendar event", "ics",
        "game update", "winget", "create plugin", "custom plugin",
        "analyze csv", "data analysis", "diagram", "flowchart", "mermaid",
        "knowledge note", "vault note", "scaffold project", "create project",
        "task board", "kanban", "add task",
    ),
}

# Group synergistic tool categories together
_EXPANDED_CATEGORY_MAP: dict[str, set[str]] = {
    "system": {"system"},
    "vision": {"vision", "system"},  # Screenshot is housed under system
    "documents": {"documents", "files", "file"},
    "browser": {"browser", "web"},
    "creative": {"creative"},
    "application": {"application", "desktop"},
    "files": {"files", "file"},
    "terminal": {"terminal", "system"},
    "devices": {"devices", "system"},
    "personal": {"personal", "memory"},
    "hud": {"hud"},
    "plugins": {"plugins", "system"},
}

# Patterns that directly belong to Seyal AI's 65+ backend autonomous tools
# (bypassing the slow screenshot/click GUI loop and allowing Tanglish questions)
_AUTONOMOUS_TOOL_PATTERNS: tuple[str, ...] = (
    # Camera / Vision
    "camera", "webcam", "qr code", "scan qr", "barcode", "scan barcode",
    # Documents & Office Studio
    "pdf", "docx", "word doc", "word file", "excel", "xlsx", "spreadsheet",
    "powerpoint", "pptx", "slide deck", "presentation", "compare document",
    "read document", "create document",
    # Browser / Web Research
    "deep research", "research ", "latest news", "search online", "summarize web",
    # 3D & Creative Studio
    "3d model", "arc reactor", "blender script", "blender ", "glb", "stl model",
    "obj model", "generate image", "create image",
    # Android / Phone Control
    "android", "adb", "phone-la", "phone la", "my phone", "mobile-la", "mobile la",
    "connected phones", "connect phone",
    # Personal Hub (reminders, bio-data, standing rules)
    "remind me", "remind pannu", "reminder", "reminders",
    "remember that", "remember my", "standing rule", "save rule",
    "always reply", "always call me", "always warn", "nyabagam", "nabagam",
    "my profile", "my bio", "bio-data", "biodata", "what do you know about me",
    "what do you remember", "enna reminders", "enna rules",
    # In-Cockpit HUD Overlays (News, Video/YouTube, Quiz, Review)
    "top news", "show news", "news kaattu", "today news", "latest headlines",
    "play youtube", "youtube-la", "youtube la", "play video", "video play",
    "quiz me", "start quiz", "quiz podu", "oru quiz", "show review", "show summary",
    # Universal Undo Stack
    "undo", "undo pannu", "revert last", "take it back", "roll back", "rollback",
    "enna undo", "what can be undone", "undo history",
    # Smart Proactive Check-ins 2.0
    "check in", "check-in", "checkin", "proactive", "snooze check", "mute check",
    "do not disturb", "quiet hours",
    # Opt-in Clap-to-Launch
    "clap to launch", "clap-to-launch", "double clap", "clap detect",
    "clap launch", "clap mode", "clap status",
    # Hot-Drop Plugins & Niche Skills
    "plugin", "plugins", "reload plugin", "whatsapp", "telegram",
    "meeting notes", "meeting transcript", "flight", "flights", "train ticket",
    "google docs", "google sheets", "calendar event", "ics",
    "game update", "winget", "create plugin", "custom plugin",
    "analyze csv", "data analysis", "diagram", "flowchart", "mermaid",
    "knowledge note", "vault note", "scaffold project", "create project",
    "task board", "kanban", "add task",
)


def is_autonomous_tool_goal(user_input: str) -> bool:
    """Return True if the request targets Seyal AI's direct tool ecosystem
    (vision camera, documents, web research, 3D/creative, Android ADB, personal reminders/bio-data),
    even when phrased as a question in English or Tanglish."""
    lowered = user_input.lower().strip()
    if not lowered:
        return False
    return any(pat in lowered for pat in _AUTONOMOUS_TOOL_PATTERNS)

_EXPLICIT_QUESTION_STARTERS = (
    "what", "why", "how", "who", "when", "where", "can", "could", "explain", "describe", "tell",
    "enna", "edhu", "ethu", "eppadi", "yen", "yaaru", "solla", "sollu", "vilakku",
)


def _requires_tools(user_input: str) -> bool:
    """
    Check if the user input requires system action tools (Tool Path) or is conversational (Fast Path).
    Avoids false positives on regular questions containing words like 'system', 'file', 'script'.
    """
    lowered = user_input.lower().strip()
    if not lowered:
        return False

    # Pure conversational / informational questions go to Fast Streaming Path
    # unless they explicitly ask for a direct local OS/file action.
    explicit_action_in_question = (
        "take screenshot", "open ", "launch ", "delete file", "find file",
        "search file", "list files", "read file", "rename ", "run command",
    )
    if lowered.endswith("?") and not any(cmd in lowered for cmd in explicit_action_in_question):
        return False

    words = lowered.split()
    first_word = words[0] if words else ""
    if first_word in _EXPLICIT_QUESTION_STARTERS and not any(cmd in lowered for cmd in explicit_action_in_question):
        return False

    # Check for direct action command patterns
    return any(cmd in lowered for cmd in _TOOL_INTENT_COMMANDS)


def resolve_relevant_categories(user_input: str) -> set[str] | None:
    """
    Resolve specific tool categories needed for the user command.

    Returns:
        - None if user input is conversational (Fast Path - zero tools needed).
        - A small set of category names (e.g. {'system'} or {'browser', 'web'}).
        - None if it requires tools but intent spans general/unspecified categories (falls back to all tools).
    """
    if not _requires_tools(user_input) and not is_autonomous_tool_goal(user_input):
        return None

    lowered = user_input.lower().strip()
    active_categories: set[str] = set()

    for cat_key, patterns in _CATEGORY_INTENT_PATTERNS.items():
        if any(pat in lowered for pat in patterns):
            expanded = _EXPANDED_CATEGORY_MAP.get(cat_key, {cat_key})
            active_categories.update(expanded)

    return active_categories if active_categories else None



class Orchestrator:
    """
    Coordinates the agentic loop: LLM reasoning → tool execution → final response.

    Attributes:
        last_tool_calls: Tool calls executed during the last message turn.
    """

    def __init__(
        self,
        router: ModelRouter,
        registry: ToolRegistry,
        executor: ToolExecutor,
        context: ContextManager,
    ) -> None:
        self._router = router
        self._registry = registry
        self._executor = executor
        self._context = context
        self._event_bus = get_event_bus()
        self.last_tool_calls: list[dict[str, Any]] = []

    async def process(
        self,
        user_input: str,
        tier: ModelTier = ModelTier.FAST,
        show_thinking: bool = True,
        allow_tools: bool = True,
        context: ContextManager | None = None,
    ) -> str:
        """
        Process a user input through the full agentic loop.

        Args:
            user_input: The user's message or command.
            tier: Which model tier to use for this request.
            show_thinking: Whether to print thinking steps in the terminal.
            allow_tools: Whether system tools are allowed for this request.
            context: ContextManager instance for this conversation (defaults to global).

        Returns:
            The final text response from Seyal AI.
        """
        ctx = context or self._context

        # Clear tool calls history for this turn
        self.last_tool_calls = []

        # Add user message to context
        ctx.add_user_message(user_input)

        # Fast Path vs Tool Path determination with Smart Category Pruning
        needs_tools = allow_tools and _requires_tools(user_input)
        if needs_tools:
            target_categories = resolve_relevant_categories(user_input)
            if target_categories:
                tool_schemas = self._registry.get_schemas(categories=target_categories)
                log.info(
                    "Smart Tool Pruning active: Selected %d tools from categories: %s (reduced from %d total)",
                    len(tool_schemas),
                    ", ".join(sorted(target_categories)),
                    self._registry.count,
                )
            else:
                tool_schemas = self._registry.get_schemas()
        else:
            tool_schemas = None

        # Emit event
        await self._event_bus.emit(
            "user.message",
            {"content": user_input, "mode": "tool" if needs_tools else "fast"},
            source="orchestrator",
        )

        executed_tools: list[dict[str, Any]] = []

        try:
            # --- Agentic Loop ---
            for iteration in range(MAX_AGENT_ITERATIONS):
                log.debug("Agentic loop iteration %d (needs_tools=%s)", iteration + 1, needs_tools)

                if show_thinking and iteration > 0:
                    print_thinking(f"Thinking... (step {iteration + 1})")

                # Send to LLM (keep tools attached across iterations so multi-tool chaining works)
                active_tools = tool_schemas if tool_schemas else None
                messages = ctx.get_messages()

                response = await self._router.generate(
                    messages=messages,
                    tier=tier,
                    tools=active_tools,
                )

                # If the LLM returned a final text response (no tool calls), we're done
                if not response.has_tool_calls:
                    final_response = response.content or "I have completed the task."
                    ctx.add_assistant_message(final_response)
                    self.last_tool_calls = executed_tools

                    await self._event_bus.emit(
                        "assistant.response",
                        {"content": final_response, "iterations": iteration + 1},
                        source="orchestrator",
                    )
                    return final_response

                # Add the assistant's tool-calling intent to context
                if response.content:
                    ctx.add_assistant_message(response.content)

                # Execute each tool call and collect results
                for tc in response.tool_calls:
                    log.info("LLM requested tool: %s(%s)", tc.name, tc.arguments)

                    if show_thinking:
                        print_thinking(f"Calling {tc.name}...")

                    result = await self._executor.execute(
                        tool_name=tc.name,
                        parameters=tc.arguments,
                    )

                    executed_tools.append({
                        "name": tc.name,
                        "arguments": tc.arguments if isinstance(tc.arguments, dict) else {},
                        "result": result.output,
                        "success": result.success,
                    })
                    self.last_tool_calls = executed_tools

                    # Add tool result to context for the next LLM iteration
                    ctx.add_tool_result(
                        tool_call_id=tc.id,
                        tool_name=tc.name,
                        result=result.output,
                    )

            # If we exhausted all iterations, return what we have
            log.warning("Agentic loop reached max iterations (%d)", MAX_AGENT_ITERATIONS)
            self.last_tool_calls = executed_tools
            final = "I've been working on this task but reached my step limit. Here's what I've done so far."
            ctx.add_assistant_message(final)
            return final
        except Exception:
            # Prevent context poisoning: rollback dangling user message if no response was recorded
            if ctx._messages and ctx._messages[-1].role == "user":
                ctx._messages.pop()
            raise

    async def process_stream(
        self,
        user_input: str,
        tier: ModelTier = ModelTier.FAST,
        allow_tools: bool = False,
        context: ContextManager | None = None,
    ):
        """
        Process user input and stream text chunks in real-time.
        """
        ctx = context or self._context
        self.last_tool_calls = []

        if allow_tools and _requires_tools(user_input):
            full_response = await self.process(
                user_input=user_input,
                tier=tier,
                show_thinking=False,
                allow_tools=True,
                context=ctx,
            )
            if full_response:
                yield full_response
            return

        ctx.add_user_message(user_input)
        messages = ctx.get_messages()

        try:
            full_chunks: list[str] = []
            async for chunk in self._router.generate_stream(
                messages=messages,
                tier=tier,
            ):
                full_chunks.append(chunk)
                yield chunk

            final_response = "".join(full_chunks)
            if final_response:
                ctx.add_assistant_message(final_response)
        except Exception:
            # Prevent context poisoning: rollback dangling user message if no assistant response completed
            if ctx._messages and ctx._messages[-1].role == "user":
                ctx._messages.pop()
            raise

    async def run_autonomous_goal(
        self,
        goal: str,
        persona_context: str = "",
        tier: ModelTier = ModelTier.FAST,
        max_iterations: int = 4,
    ) -> dict[str, Any]:
        """Execute a single voice/text goal directly through registered Seyal AI tools.

        Returns a structured dict suitable for ConversationalComputerUseAgent:
        {success, narration, tools_used, steps_executed}
        """
        target_categories = resolve_relevant_categories(goal)
        if target_categories:
            tool_schemas = self._registry.get_schemas(categories=target_categories)
        else:
            tool_schemas = self._registry.get_schemas()
        if not tool_schemas:
            tool_schemas = self._registry.get_schemas()

        sys_lines = [
            "You are Seyal AI, an autonomous voice-first personal AI worker on Windows.",
            "Execute the user's request directly using the available tools instead of telling them to click manually.",
            "Reply in 1-2 short, natural spoken sentences (no markdown tables, bullets, or code blocks).",
            "Match the user's language (friendly Tanglish if they spoke Tanglish, English otherwise).",
        ]
        if persona_context.strip():
            sys_lines.append("")
            sys_lines.append("Personal Context & Active Standing Rules:")
            sys_lines.append(persona_context.strip())

        messages: list[LLMMessage] = [
            LLMMessage(role="system", content="\n".join(sys_lines)),
            LLMMessage(role="user", content=goal),
        ]

        tools_used: list[dict[str, Any]] = []
        final_narration = ""
        all_succeeded = True

        for iteration in range(max(1, max_iterations)):
            response = await self._router.generate(
                messages=messages,
                tier=tier,
                tools=tool_schemas if tool_schemas else None,
            )

            if not response.has_tool_calls:
                final_narration = (response.content or "").strip()
                break

            if response.content:
                messages.append(LLMMessage(role="assistant", content=response.content))

            for tc in response.tool_calls:
                params = tc.arguments if isinstance(tc.arguments, dict) else {}
                log.info(
                    "Autonomous worker [%d/%d] calling tool: %s(%s)",
                    iteration + 1,
                    max_iterations,
                    tc.name,
                    params,
                )
                result = await self._executor.execute(tool_name=tc.name, parameters=params)
                if not result.success:
                    all_succeeded = False
                tools_used.append({
                    "name": tc.name,
                    "arguments": params,
                    "success": result.success,
                    "output": str(result.output or ""),
                })
                messages.append(
                    LLMMessage(
                        role="tool",
                        name=tc.name,
                        tool_call_id=tc.id,
                        content=str(result.output or ""),
                    )
                )

        if not final_narration:
            if tools_used:
                last_out = str(tools_used[-1].get("output") or "").strip()
                final_narration = (
                    last_out[:240]
                    if last_out
                    else f"Done! Executed {', '.join(t['name'] for t in tools_used)}."
                )
            else:
                final_narration = "I could not find a matching tool for that request."
                all_succeeded = False

        return {
            "success": all_succeeded if tools_used else bool(final_narration),
            "narration": final_narration,
            "tools_used": tools_used,
            "steps_executed": max(1, len(tools_used)) if tools_used else 0,
        }

    def reset(self) -> None:
        """Reset the conversation context."""
        self._context.clear()
        log.info("Conversation context reset")
