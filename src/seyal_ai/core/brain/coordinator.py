

"""Seyal AI — Brain Coordinator.

The central intelligence hub that wires everything together:
  - LLM Router (model selection)
  - Tool Registry + Executor (actions)
  - Context Manager (conversation memory)
  - Orchestrator (agentic loop)
  - Voice Pipeline (voice I/O — Phase 2)
  - Identity & Wake Word Manager (Phase 3)
  - Security Confirmation Manager (Phase 3)
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from seyal_ai.agents.laptop.agent import LaptopAgent

from seyal_ai.core.config import SeyalAiSettings, get_settings
from seyal_ai.core.confirmation import ConfirmationAction, ConfirmationManager
from seyal_ai.core.context import ContextManager
from seyal_ai.core.identity import IdentityManager
from seyal_ai.core.orchestrator import Orchestrator
from seyal_ai.llm.prompts.language_guardrail import (
    get_localized_response,
    get_user_language_profile,
)
from seyal_ai.llm.prompts.system import build_system_prompt
from seyal_ai.llm.providers.base import ModelTier
from seyal_ai.llm.router import ModelRouter
from seyal_ai.tools.executor import ToolExecutor
from seyal_ai.tools.registry import ToolRegistry
from seyal_ai.utils.logging import get_logger

from .name_change import detect_name_change_intent
from .tier_classifier import classify_model_tier

log = get_logger("core.brain")


class SeyalAiBrain:
    """The Seyal AI AI Brain — central intelligence hub.

    Initializes all subsystems and provides a simple interface for
    processing user input.
    """

    def __init__(
        self,
        settings: SeyalAiSettings | None = None,
        identity: IdentityManager | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._identity = identity or IdentityManager()
        from seyal_ai.platform.security.guardrails import get_safety_guardrails

        safety_storage = self._settings.resolved_data_dir / "safety.json"
        self._safety_guardrails = get_safety_guardrails(storage_path=safety_storage)
        self._confirmation = ConfirmationManager(
            default_timeout=float(self._safety_guardrails.settings.confirmation_timeout_sec)
        )

        self._router = ModelRouter(self._settings)
        self._registry = ToolRegistry()
        self._context = ContextManager(
            max_turns=self._settings.memory.working_memory_max_turns,
            knowledge_hub_path=self._settings.resolved_data_dir / "user_knowledge_hub.json",
        )
        self._contexts: dict[str, ContextManager] = {}
        self._context_locks: dict[str, asyncio.Lock] = {}
        from seyal_ai.accessibility.audio_feedback import AudioFeedbackManager
        from seyal_ai.accessibility.custom_commands import CustomCommandManager
        from seyal_ai.devices.manager import get_device_manager
        from seyal_ai.memory.manager import get_memory_manager
        from seyal_ai.planning.manager import TaskManager
        from seyal_ai.platform.security.permissions import get_permission_engine
        from seyal_ai.reliability.connection_recovery import ConnectionRecoveryManager
        from seyal_ai.reliability.offline import OfflineModeManager
        from seyal_ai.security.pairing import DevicePairingManager

        perm_storage = self._settings.resolved_data_dir / "permissions.json"
        self._permission_engine = get_permission_engine(storage_path=perm_storage)
        self._permissions = self._permission_engine.scope_manager
        self._executor = ToolExecutor(
            registry=self._registry,
            max_retries=self._settings.llm.max_retries,
            confirm_callback=self._confirm_tool_execution,
            permission_engine=self._permission_engine,
            safety_guardrails=self._safety_guardrails,
        )
        self._orchestrator = Orchestrator(
            router=self._router,
            registry=self._registry,
            executor=self._executor,
            context=self._context,
        )

        self._memory = get_memory_manager()
        self._devices = get_device_manager()
        self._task_manager = TaskManager(
            router=self._router,
            registry=self._registry,
            tool_executor=self._executor,
            confirmation_manager=self._confirmation,
        )
        self._pairing = DevicePairingManager()
        self._custom_commands = CustomCommandManager()
        self._audio_feedback = AudioFeedbackManager()
        self._offline = OfflineModeManager()
        self._recovery = ConnectionRecoveryManager()
        from seyal_ai.personalization import get_personalization_manager

        self._personalization = get_personalization_manager(
            storage_path=self._settings.resolved_data_dir / "personalization.json"
        )

        self._initialized = False
        self._voice_pipeline: Any | None = None
        self._laptop_agent: LaptopAgent | None = None
        from seyal_ai.agents.computer_use.agent import ConversationalComputerUseAgent

        self._computer_use_agent = ConversationalComputerUseAgent(
            router=self._router,
            confirmation=self._confirmation,
            settings=self._settings,
            orchestrator=self._orchestrator,
        )

    async def initialize(self) -> None:
        """Initialize all subsystems.

        Call this once at startup before processing any requests.
        """
        if self._initialized:
            return

        log.info("Initializing Seyal AI Brain...")

        # Initialize LLM providers
        await self._router.initialize()

        if not self._router.has_providers:
            log.warning(
                "No LLM providers available! "
                "Set API keys in .env or start Ollama for local inference."
            )

        # Register tools
        self._register_tools()

        # Set up system prompt with assistant identity and personalization
        self._refresh_system_prompt()

        self._initialized = True
        log.info(
            "%s Brain initialized — %d tools, %d LLM providers",
            self._identity.name,
            self._registry.count,
            len(self._router.available_providers),
        )

    def _refresh_system_prompt(self) -> None:
        """Update the system prompt with current identity, available tools, persona hub, and personalization."""
        personalization_snippet = self._personalization.get_system_prompt_snippet()
        try:
            from seyal_ai.services.user_knowledge_service import get_user_knowledge_service

            hub_svc = get_user_knowledge_service(
                storage_path=self._settings.resolved_data_dir / "user_knowledge_hub.json"
            )
            persona_snippet = hub_svc.build_persona_prompt_snippet(max_chars=700)
            if persona_snippet:
                personalization_snippet = (
                    f"{personalization_snippet}\n\n{persona_snippet}".strip()
                    if personalization_snippet
                    else persona_snippet
                )
        except Exception as hub_err:
            log.debug("Persona snippet refresh notice: %s", hub_err)
        system_prompt = build_system_prompt(
            available_tools=self._registry.tool_names,
            user_name=self._identity.user_name,
            assistant_name=self._identity.name,
            personalization_snippet=personalization_snippet,
        )
        self._context.set_system_prompt(system_prompt)
        for ctx in self._contexts.values():
            ctx.set_system_prompt(system_prompt)
        log.debug("System prompt refreshed for assistant '%s'", self._identity.name)

    def get_conversation_lock(self, conversation_id: str | None = None) -> asyncio.Lock:
        """Get or create an asyncio.Lock for a specific conversation to prevent concurrent race conditions."""
        key = conversation_id or "__global__"
        if key not in self._context_locks:
            self._context_locks[key] = asyncio.Lock()
        return self._context_locks[key]

    async def get_or_hydrate_context(self, conversation_id: str | None = None) -> ContextManager:
        """Get or initialize the temporary In-RAM session window for conversation_id."""
        if not conversation_id:
            return self._context

        if conversation_id in self._contexts:
            return self._contexts[conversation_id]

        # Pure in-RAM temporary session context (conversations are never persisted to disk/DB)
        ctx = ContextManager(
            max_turns=self._settings.memory.working_memory_max_turns,
            knowledge_hub_path=self._settings.resolved_data_dir / "user_knowledge_hub.json",
        )
        ctx.set_system_prompt(self._context.system_prompt)

        # Maintain bounded cache (prune oldest if > 50 active in-RAM sessions)
        if len(self._contexts) > 50:
            oldest_key = next(iter(self._contexts))
            del self._contexts[oldest_key]

        self._contexts[conversation_id] = ctx
        return ctx

    def _register_tools(self) -> None:
        """Register all available tools."""
        if self._settings.laptop_agent.enabled:
            from seyal_ai.agents.laptop.agent import LaptopAgent
            from seyal_ai.tools.system import get_laptop_tools

            laptop_tools = get_laptop_tools()
            self._registry.register_many(laptop_tools)
            self._laptop_agent = LaptopAgent(
                settings=self._settings,
                confirmation=self._confirmation,
                permission_engine=self._permission_engine,
            )
            log.info("Registered %d laptop tools and created LaptopAgent", len(laptop_tools))
        else:
            from seyal_ai.tools.system.basic import get_starter_tools

            starter_tools = get_starter_tools()
            self._registry.register_many(starter_tools)
            log.info("Registered %d starter tools", len(starter_tools))

    def _detect_name_change_intent(self, user_input: str) -> str | None:
        """Detect if the user is asking to change the assistant's name."""
        return detect_name_change_intent(user_input, self._identity.name)

    def _classify_tier(self, user_input: str) -> ModelTier:
        """Select model tier based on input keywords."""
        return classify_model_tier(user_input)

    async def process(
        self,
        user_input: str,
        allow_tools: bool = True,
        conversation_id: str | None = None,
    ) -> str:
        """Process a user input and return the response.

        This is the main entry point for all user interactions.

        Args:
            user_input: The user's message or command.
            allow_tools: Whether system/laptop tools are allowed for execution.
            conversation_id: Unique conversation identifier for multi-session isolation and persistence hydration.

        Returns:
            Seyal AI's response as a string.
        """
        if not self._initialized:
            await self.initialize()

        clean_input = user_input.strip()

        # Audio feedback on input received
        self._audio_feedback.on_wake()

        # Step 1: Check if user issued an emergency kill switch or cancellation command
        from seyal_ai.planning.cancellation import CancellationType

        cancel_type = self._task_manager.cancellation.detect_cancellation_intent(clean_input)
        if cancel_type == CancellationType.EMERGENCY:
            self._task_manager.emergency_stop()
            self._audio_feedback.on_emergency_stop()
            mt, kl = get_user_language_profile()
            return get_localized_response("emergency_stop", mt, kl)
        elif cancel_type == CancellationType.GRACEFUL and self._task_manager.active_plan:
            self._task_manager.cancel_active_task()
            mt, kl = get_user_language_profile()
            return get_localized_response("task_cancelled", mt, kl)

        # Step 2: Check custom accessibility macros / command expansion
        expanded = self._custom_commands.match_and_expand(clean_input)
        if expanded:
            log.info("Expanded custom command '%s' into %d action(s)", clean_input, len(expanded))
            clean_input = expanded[0] if len(expanded) == 1 else "; ".join(expanded)

        # Step 3: Check if offline OR high-confidence instant local hardware/status command
        instant_local_ok = False
        if self._offline.can_handle_locally(clean_input):
            if self._offline.force_offline or not self._router.has_providers:
                instant_local_ok = True
            else:
                try:
                    from seyal_ai.models import get_intent_router

                    lr = get_intent_router()
                    if lr is not None:
                        pred = lr.predict(clean_input)
                        fast_act = str(pred.get("fast_action", ""))
                        if (
                            float(pred.get("route_confidence", 0.0)) >= 0.88
                            and float(pred.get("fast_action_confidence", 0.0)) >= 0.88
                            and fast_act in {
                                "volume_up",
                                "volume_down",
                                "volume_mute",
                                "battery_status",
                                "system_status",
                            }
                        ):
                            instant_local_ok = True
                except Exception:
                    pass

        if instant_local_ok:
            local_res = await self._offline.execute_offline_command(clean_input)
            if local_res.success:
                self._audio_feedback.on_success()
            else:
                self._audio_feedback.on_error()
            return local_res.response_text

        # Step 4: Check if there is a pending confirmation awaiting user response
        if self._confirmation.has_pending:
            status, message = await self._confirmation.handle_response(clean_input)
            return message

        # Step 5: Check if user is asking to change the assistant name
        target_name = self._detect_name_change_intent(clean_input)
        if target_name:
            self._audio_feedback.on_confirmation()
            return self.request_name_change(target_name)

        # Step 6: Inspect user input for explicit preference learning
        await self._memory.auto_learn_from_message(clean_input)

        # Step 7: Check if input is a multi-step task goal (only if tools allowed)
        if allow_tools and self._task_manager.is_multi_step_goal(clean_input):
            log.info("Detected multi-step goal, routing to TaskManager")
            lock = self.get_conversation_lock(conversation_id)
            async with lock:
                active_ctx = await self.get_or_hydrate_context(conversation_id)
                active_ctx.add_user_message(clean_input)
                task_result = await self._task_manager.run_goal(
                    clean_input,
                    context={"conversation_id": conversation_id} if conversation_id else None,
                )
                active_ctx.add_assistant_message(task_result.final_output)
            if self._settings.ui.show_thinking and task_result.plan_id:
                active_p = self._task_manager.get_task(task_result.plan_id)
                if active_p:
                    self._task_manager.progress.render_progress_panel(active_p)
            if task_result.success:
                self._audio_feedback.on_success()
            else:
                self._audio_feedback.on_error()
            return task_result.final_output

        # Step 8: Single-turn request through agentic orchestrator with conversation isolation & lock
        tier = self._classify_tier(clean_input)

        lock = self.get_conversation_lock(conversation_id)
        async with lock:
            active_ctx = await self.get_or_hydrate_context(conversation_id)

            # Semantic Long-Term Memory Recall & Reference resolution
            enriched_input = clean_input
            try:
                # 1. Semantic memory recall
                if self._memory.is_enabled:
                    semantic_memories = await self._memory.search_memory(query=clean_input, limit=3)
                    if semantic_memories:
                        mem_items = [f"- {m.key}: {m.value}" for m in semantic_memories]
                        memory_context = "\n".join(mem_items)
                        enriched_input = f"{clean_input}\n\n[Recalled Long-Term Memories]:\n{memory_context}"
                        log.info("Recalled %d relevant semantic memories for query", len(semantic_memories))

                # 2. Context & reference resolution for pronouns ("that file", "my python project", "it")
                resolved = await self._memory.resolver.resolve_reference(
                    user_input=clean_input,
                    recent_dialog_turns=active_ctx.get_recent_turns(3),
                )
                if resolved:
                    ref_context = ", ".join(f"{k}: {v}" for k, v in resolved.items() if v)
                    if ref_context:
                        enriched_input = f"{enriched_input}\n[Context References Resolved: {ref_context}]"
                        log.info("Resolved conversational references: %s", ref_context)
            except Exception as ref_err:
                log.debug("Notice during memory & reference resolution: %s", ref_err)

            response = await self._orchestrator.process(
                user_input=enriched_input,
                tier=tier,
                show_thinking=self._settings.ui.show_thinking,
                allow_tools=allow_tools,
                context=active_ctx,
            )
        self._audio_feedback.on_success()
        return response

    async def process_stream(
        self,
        user_input: str,
        allow_tools: bool = False,
        conversation_id: str | None = None,
    ):
        """Process user input and stream response chunks in real-time."""
        if not self._initialized:
            await self.initialize()

        clean_input = user_input.strip()

        # Support offline local commands, confirmations, and multi-step goals in stream mode too
        if (
            self._confirmation.has_pending
            or ((self._offline.force_offline or not self._router.has_providers) and self._offline.can_handle_locally(clean_input))
            or (allow_tools and self._task_manager.is_multi_step_goal(clean_input))
        ):
            result_text = await self.process(
                user_input=clean_input,
                allow_tools=allow_tools,
                conversation_id=conversation_id,
            )
            if result_text:
                yield result_text
            return

        tier = self._classify_tier(clean_input)

        lock = self.get_conversation_lock(conversation_id)
        async with lock:
            active_ctx = await self.get_or_hydrate_context(conversation_id)

            # Semantic Long-Term Memory Recall & Reference resolution for streaming
            enriched_input = clean_input
            try:
                if self._memory.is_enabled:
                    semantic_memories = await self._memory.search_memory(query=clean_input, limit=3)
                    if semantic_memories:
                        mem_items = [f"- {m.key}: {m.value}" for m in semantic_memories]
                        memory_context = "\n".join(mem_items)
                        enriched_input = f"{clean_input}\n\n[Recalled Long-Term Memories]:\n{memory_context}"

                resolved = await self._memory.resolver.resolve_reference(
                    user_input=clean_input,
                    recent_dialog_turns=active_ctx.get_recent_turns(3),
                )
                if resolved:
                    ref_context = ", ".join(f"{k}: {v}" for k, v in resolved.items() if v)
                    if ref_context:
                        enriched_input = f"{enriched_input}\n[Context References Resolved: {ref_context}]"
            except Exception as ref_err:
                log.debug("Notice during streaming memory & reference resolution: %s", ref_err)

            async for chunk in self._orchestrator.process_stream(
                user_input=enriched_input,
                tier=tier,
                allow_tools=allow_tools,
                context=active_ctx,
            ):
                yield chunk

    async def _confirm_tool_execution(
        self,
        tool_name: str,
        parameters: dict[str, Any],
        risk_level: str,
    ) -> bool:
        """Create a pending confirmation prompt for high-risk tools rather than auto-approving."""
        prompt_msg = (
            f"Confirmation required before executing '{tool_name}' (risk={risk_level}). "
            "Reply 'Yes' to confirm or 'No' to cancel."
        )

        async def _execute_confirmed(payload: dict[str, Any]) -> str:
            res = await self._executor.execute(
                tool_name=payload["tool_name"],
                parameters=payload["parameters"],
                skip_confirmation=True,
            )
            return res.output if res.success else (res.error or f"Tool '{payload['tool_name']}' failed.")

        self._confirmation.create_confirmation(
            action=ConfirmationAction.EXECUTE_TOOL,
            prompt_message=prompt_msg,
            payload={"tool_name": tool_name, "parameters": parameters},
            on_confirm=_execute_confirmed,
        )
        return False

    def request_name_change(self, target_name: str) -> str:
        """Initiate a name change request requiring user confirmation.

        Args:
            target_name: The requested new name for the assistant.

        Returns:
            Confirmation prompt message.
        """
        current_name = self._identity.name
        mt, kl = get_user_language_profile()
        prompt = get_localized_response(
            "name_change_ask", mt, kl, current_name=current_name, target_name=target_name
        )

        self._confirmation.create_confirmation(
            action=ConfirmationAction.CHANGE_NAME,
            prompt_message=prompt,
            payload={"target_name": target_name},
            on_confirm=self._apply_name_change,
        )
        return prompt

    def _apply_name_change(self, payload: dict[str, Any]) -> str:
        """Apply confirmed name change and update system prompts."""
        target_name = payload["target_name"]
        self._identity.set_name(target_name, sync_wake_word=True)
        self._refresh_system_prompt()

        # Update running voice pipeline wake words if active
        if self._voice_pipeline is not None:
            self._voice_pipeline.wake_word_detector.update_wake_words(
                primary=self._identity.wake_word,
                aliases=self._identity.aliases,
            )

        log.info("Assistant name successfully changed to %s", target_name)
        mt, kl = get_user_language_profile()
        return get_localized_response("name_change_done", mt, kl, target_name=target_name)

    def reset_conversation(self, conversation_id: str | None = None) -> None:
        """Reset the conversation context for a fresh start."""
        if conversation_id:
            if conversation_id in self._contexts:
                self._contexts[conversation_id].clear()
                del self._contexts[conversation_id]
        else:
            self._context.clear()
            self._contexts.clear()
        self._orchestrator.reset()
        if self._computer_use_agent is not None:
            self._computer_use_agent.reset_session()
        log.info("Conversation reset (conversation_id=%s)", conversation_id)

    # --- Voice Pipeline (Phase 2) ---

    async def start_voice(self) -> None:
        """Initialize and start the voice pipeline.

        Creates the VoicePipeline from settings and begins
        listening for voice input.
        """
        if not self._initialized:
            await self.initialize()

        if self._voice_pipeline is not None and self._voice_pipeline.is_running:
            log.warning("Voice pipeline is already running")
            return

        try:
            from seyal_ai.voice.pipeline import VoicePipeline

            self._voice_pipeline = VoicePipeline.from_settings(
                brain=self,
                settings=self._settings,
            )
            await self._voice_pipeline.start()
            log.info("Voice pipeline started")
        except Exception as e:
            log.error("Failed to start voice pipeline: %s", e)
            raise

    async def stop_voice(self) -> None:
        """Stop the voice pipeline and release resources."""
        if self._voice_pipeline is not None:
            await self._voice_pipeline.stop()
            self._voice_pipeline = None
            log.info("Voice pipeline stopped")

    @property
    def identity(self) -> IdentityManager:
        """Access the assistant's IdentityManager."""
        return self._identity

    @property
    def memory_manager(self) -> Any:
        """Get the memory manager instance."""
        return self._memory

    @property
    def device_manager(self) -> Any:
        """Get the unified device manager instance."""
        return self._devices

    @property
    def confirmation(self) -> ConfirmationManager:
        """Access the ConfirmationManager."""
        return self._confirmation

    @property
    def name(self) -> str:
        """Assistant name shortcut."""
        return self._identity.name

    @property
    def voice_pipeline(self) -> Any:
        """Access the voice pipeline (None if not started)."""
        return self._voice_pipeline

    @property
    def is_voice_active(self) -> bool:
        """Whether the voice pipeline is currently running."""
        return self._voice_pipeline is not None and self._voice_pipeline.is_running

    @property
    def is_initialized(self) -> bool:
        return self._initialized

    @property
    def available_tools(self) -> list[str]:
        return self._registry.tool_names

    @property
    def laptop_agent(self) -> LaptopAgent | None:
        """Access the laptop agent instance (if enabled)."""
        return self._laptop_agent

    @property
    def task_manager(self) -> Any:
        """Access the task planning and execution manager."""
        return self._task_manager

    @property
    def memory(self) -> Any:
        """Access the MemoryManager."""
        return self._memory

    @property
    def permissions(self) -> Any:
        """Access the PermissionScopeManager."""
        return self._permissions

    @property
    def pairing(self) -> Any:
        """Access the DevicePairingManager."""
        return self._pairing

    @property
    def custom_commands(self) -> Any:
        """Access the CustomCommandManager."""
        return self._custom_commands

    @property
    def audio_feedback(self) -> Any:
        """Access the AudioFeedbackManager."""
        return self._audio_feedback

    @property
    def offline_manager(self) -> Any:
        """Access the OfflineModeManager."""
        return self._offline

    @property
    def recovery_manager(self) -> Any:
        """Access the ConnectionRecoveryManager."""
        return self._recovery

    @property
    def computer_use_agent(self) -> Any:
        """Access the Conversational Computer-Use Agent instance."""
        return self._computer_use_agent

    @property
    def personalization(self) -> Any:
        """Access the PersonalizationManager."""
        return self._personalization
