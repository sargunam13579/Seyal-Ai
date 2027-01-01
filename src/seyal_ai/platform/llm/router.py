"""
Seyal AI Model Router (Canonical Platform Implementation).

Selects the appropriate LLM provider and model based on the task tier
(fast/smart/vision/local) and provider availability.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from seyal_ai.core.config import SeyalAiSettings

from seyal_ai.platform.llm.providers.base import (
    BaseLLMProvider,
    LLMMessage,
    LLMResponse,
    ModelTier,
    ToolSchema,
)
from seyal_ai.utils.logging import get_logger

log = get_logger("llm.router")


# Default models per provider and tier to prevent passing incompatible model names on fallback
PROVIDER_DEFAULT_MODELS: dict[str, dict[ModelTier, str]] = {
    "gemini": {
        ModelTier.FAST: "gemini-3.1-flash-lite",
        ModelTier.SMART: "gemini-3.1-flash-lite",
        ModelTier.VISION: "gemini-3.1-flash-lite",
        ModelTier.LOCAL: "gemini-3.1-flash-lite",
    },
    "openai": {
        ModelTier.FAST: "gpt-4o-mini",
        ModelTier.SMART: "gpt-4o",
        ModelTier.VISION: "gpt-4o",
        ModelTier.LOCAL: "gpt-4o-mini",
    },
    "anthropic": {
        ModelTier.FAST: "claude-3-5-haiku-latest",
        ModelTier.SMART: "claude-3-5-sonnet-latest",
        ModelTier.VISION: "claude-3-5-sonnet-latest",
        ModelTier.LOCAL: "claude-3-5-haiku-latest",
    },
    "ollama": {
        ModelTier.FAST: "llama3",
        ModelTier.SMART: "llama3",
        ModelTier.VISION: "llava",
        ModelTier.LOCAL: "llama3",
    },
    "local_fallback": {
        ModelTier.FAST: "local-zero-config",
        ModelTier.SMART: "local-zero-config",
        ModelTier.VISION: "local-zero-config",
        ModelTier.LOCAL: "local-zero-config",
    },
}


class LocalZeroConfigProvider(BaseLLMProvider):
    """Zero-config deterministic local fallback when no cloud keys or Ollama are running."""

    @property
    def provider_name(self) -> str:
        return "Local Zero-Config Fallback"

    async def check_availability(self) -> bool:
        return True

    async def generate(
        self,
        messages: list[LLMMessage],
        model: str = "local-zero-config",
        tools: list[ToolSchema] | None = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
    ) -> LLMResponse:
        user_msg = ""
        for msg in reversed(messages):
            if msg.role == "user" and msg.content:
                user_msg = msg.content.strip()
                break

        try:
            from seyal_ai.reliability.offline import OfflineModeManager

            engine = OfflineModeManager(force_offline=True)
            if user_msg and engine.can_handle_locally(user_msg):
                res = await engine.execute_offline_command(user_msg)
                return LLMResponse(
                    content=res.response_text,
                    finish_reason="stop",
                    model=model,
                    usage={"prompt_tokens": len(user_msg.split()), "completion_tokens": len(res.response_text.split())},
                )
        except Exception as err:
            log.debug("OfflineModeManager check skipped: %s", err)

        reply = (
            "No cloud LLM API key or local Ollama server is currently active, so Seyal AI is running in "
            "zero-config local mode. Deterministic commands (app launch, volume, battery/time status, "
            "workspace file listing, emergency stop) work immediately. Add a Gemini/OpenAI/Anthropic key "
            "in .env or run 'ollama run llama3' to enable full generative reasoning."
        )
        return LLMResponse(
            content=reply,
            finish_reason="stop",
            model=model,
            usage={"prompt_tokens": len(user_msg.split()), "completion_tokens": len(reply.split())},
        )


class ModelRouter:
    """
    Routes LLM requests to the appropriate provider and model.

    The router maintains a registry of available providers and selects
    the best one based on the requested tier and availability.
    """

    def __init__(self, settings: SeyalAiSettings | None = None) -> None:
        if settings is None:
            from seyal_ai.core.config import get_settings

            self._settings = get_settings()
        else:
            self._settings = settings
        self._providers: dict[str, BaseLLMProvider] = {}
        self._initialized = False

    def _load_persisted_overrides_and_keys(self) -> None:
        """Apply persisted model overrides and encrypted BYOK keys from SecretVault."""
        import json

        cfg = self._settings
        data_dir = cfg.resolved_data_dir

        # Load encrypted BYOK API keys when env vars aren't already explicitly set
        try:
            vault_path = data_dir / "vault.enc"
            if vault_path.exists():
                from seyal_ai.platform.security.crypto import KeyManager, SecretVault

                vault = SecretVault(vault_path=vault_path, key_manager=KeyManager(data_dir / "keys"))
                for pid, attr in (
                    ("gemini", "gemini_api_key"),
                    ("openai", "openai_api_key"),
                    ("anthropic", "anthropic_api_key"),
                ):
                    vault_key = vault.get_secret(f"llm_api_key_{pid}")
                    if vault_key and not getattr(cfg, attr, ""):
                        setattr(cfg, attr, vault_key)
        except Exception as err:
            log.debug("Vault BYOK key preload skipped: %s", err)

        # Apply persisted non-secret model overrides
        try:
            overrides_path = data_dir / "settings_overrides.json"
            if overrides_path.exists():
                raw = json.loads(overrides_path.read_text(encoding="utf-8"))
                models_cfg = raw.get("models", {}) if isinstance(raw, dict) else {}
                if models_cfg.get("activePrimaryProvider"):
                    prov = str(models_cfg["activePrimaryProvider"]).strip().lower()
                    cfg.llm.default_provider = prov
                    defaults = PROVIDER_DEFAULT_MODELS.get(prov, {})
                    if defaults:
                        cfg.llm.fast_model = defaults.get(ModelTier.FAST, cfg.llm.fast_model)
                        cfg.llm.smart_model = defaults.get(ModelTier.SMART, cfg.llm.smart_model)
                        cfg.llm.vision_model = defaults.get(ModelTier.VISION, cfg.llm.vision_model)
                if models_cfg.get("activePrimaryModel"):
                    chosen = str(models_cfg["activePrimaryModel"])
                    cfg.llm.smart_model = chosen
                    if cfg.llm.default_provider != "ollama":
                        cfg.llm.vision_model = chosen
                if models_cfg.get("temperature") is not None:
                    cfg.llm.temperature = float(models_cfg["temperature"])
                if models_cfg.get("maxTokens") is not None:
                    cfg.llm.max_tokens = int(models_cfg["maxTokens"])
                if models_cfg.get("ollamaBaseUrl"):
                    cfg.llm.ollama.base_url = str(models_cfg["ollamaBaseUrl"])
        except Exception as err:
            log.debug("Model overrides preload skipped: %s", err)

    async def initialize(self) -> None:
        """Initialize all configured LLM providers."""
        if self._initialized:
            return

        self._load_persisted_overrides_and_keys()
        cfg = self._settings

        # Register providers based on available API keys
        if cfg.gemini_api_key:
            from seyal_ai.platform.llm.providers.gemini import GeminiProvider

            provider = GeminiProvider(api_key=cfg.gemini_api_key)
            if await provider.check_availability():
                self._providers["gemini"] = provider
                log.info("✓ Gemini provider registered")

        if cfg.openai_api_key:
            from seyal_ai.platform.llm.providers.openai import OpenAIProvider

            openai_provider = OpenAIProvider(api_key=cfg.openai_api_key)
            if await openai_provider.check_availability():
                self._providers["openai"] = openai_provider
                log.info("✓ OpenAI provider registered")

        if cfg.anthropic_api_key:
            from seyal_ai.platform.llm.providers.anthropic import AnthropicProvider

            anthropic_provider = AnthropicProvider(api_key=cfg.anthropic_api_key)
            if await anthropic_provider.check_availability():
                self._providers["anthropic"] = anthropic_provider
                log.info("✓ Anthropic provider registered")

        # Always try local Ollama
        from seyal_ai.platform.llm.providers.ollama import OllamaProvider

        ollama = OllamaProvider(base_url=cfg.llm.ollama.base_url)
        if await ollama.check_availability():
            self._providers["ollama"] = ollama
            log.info("✓ Ollama (local) provider registered")

        if not self._providers:
            log.warning(
                "No cloud LLM API keys or Ollama server detected; activating zero-config local fallback provider."
            )
            self._providers["local_fallback"] = LocalZeroConfigProvider()

        self._initialized = True

    def _resolve_provider_and_model(self, tier: ModelTier) -> tuple[BaseLLMProvider, str]:
        """
        Resolve the provider and model name for a given tier.

        Falls through to available providers if the preferred one isn't configured,
        resolving the appropriate model name for the fallback provider.
        """
        cfg = self._settings.llm

        # Map tiers to (preferred_provider, model_name)
        tier_map = {
            ModelTier.FAST: (cfg.default_provider, cfg.fast_model),
            ModelTier.SMART: (cfg.default_provider, cfg.smart_model),
            ModelTier.VISION: (cfg.default_provider, cfg.vision_model),
            ModelTier.LOCAL: ("ollama", cfg.local_model),
        }

        preferred_provider_name, model = tier_map[tier]

        # Try the preferred provider
        if preferred_provider_name in self._providers:
            return self._providers[preferred_provider_name], model

        # Fallback: try any available provider (except for LOCAL tier)
        if tier != ModelTier.LOCAL:
            for name, provider in self._providers.items():
                if name != "ollama":
                    fallback_model = PROVIDER_DEFAULT_MODELS.get(name, {}).get(tier, model)
                    log.warning(
                        "Preferred provider '%s' unavailable, falling back to '%s' (model='%s')",
                        preferred_provider_name,
                        name,
                        fallback_model,
                    )
                    return provider, fallback_model

        # Last resort: Ollama or zero-config local fallback
        if "ollama" in self._providers:
            log.warning("Falling back to local Ollama model")
            return self._providers["ollama"], cfg.local_model

        if "local_fallback" in self._providers:
            log.warning("Using built-in zero-config local fallback provider")
            return self._providers["local_fallback"], "local-zero-config"

        raise RuntimeError(
            "No LLM providers available. Please configure at least one API key "
            "in your .env file, or ensure Ollama is running."
        )

    async def generate(
        self,
        messages: list[LLMMessage],
        tier: ModelTier = ModelTier.FAST,
        tools: list[ToolSchema] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        """
        Generate an LLM response, routing to the appropriate provider.

        Args:
            messages: Conversation history.
            tier: Model tier (FAST, SMART, VISION, LOCAL).
            tools: Optional tool schemas for function calling.
            temperature: Override temperature (uses config default if None).
            max_tokens: Override max tokens (uses config default if None).

        Returns:
            The LLM response with content and/or tool calls.
        """
        if not self._initialized:
            await self.initialize()

        primary_provider, primary_model = self._resolve_provider_and_model(tier)
        cfg = self._settings.llm

        candidates: list[tuple[BaseLLMProvider, str]] = [(primary_provider, primary_model)]
        for p_name, p_inst in self._providers.items():
            if p_inst != primary_provider:
                p_models = PROVIDER_DEFAULT_MODELS.get(p_name, {})
                fallback_m = p_models.get(tier) or p_models.get(ModelTier.FAST) or cfg.local_model
                candidates.append((p_inst, fallback_m))

        last_error = None
        for cand_provider, cand_model in candidates:
            try:
                log.info(
                    "Routing to %s (model=%s, tier=%s)",
                    cand_provider.provider_name,
                    cand_model,
                    tier.value,
                )
                response = await cand_provider.generate(
                    messages=messages,
                    model=cand_model,
                    tools=tools,
                    temperature=temperature or cfg.temperature,
                    max_tokens=max_tokens or cfg.max_tokens,
                )

                if response.usage:
                    log.debug(
                        "Token usage: prompt=%d, completion=%d",
                        response.usage.get("prompt_tokens", 0),
                        response.usage.get("completion_tokens", 0),
                    )

                return response
            except Exception as err:
                log.warning(
                    "Provider %s failed with error: %s. Attempting fallback if available...",
                    cand_provider.provider_name,
                    err,
                )
                last_error = err

        if last_error:
            raise last_error
        raise RuntimeError("All available LLM providers failed to generate response.")

    async def generate_stream(
        self,
        messages: list[LLMMessage],
        tier: ModelTier = ModelTier.FAST,
        tools: list[ToolSchema] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ):
        """
        Generate a streaming LLM response, yielding text delta chunks as they arrive.
        Supports automatic runtime fallback if the primary provider fails at connection.
        """
        if not self._initialized:
            await self.initialize()

        primary_provider, primary_model = self._resolve_provider_and_model(tier)
        cfg = self._settings.llm

        candidates: list[tuple[BaseLLMProvider, str]] = [(primary_provider, primary_model)]
        for p_name, p_inst in self._providers.items():
            if p_inst != primary_provider:
                p_models = PROVIDER_DEFAULT_MODELS.get(p_name, {})
                fallback_m = p_models.get(tier) or p_models.get(ModelTier.FAST) or cfg.local_model
                candidates.append((p_inst, fallback_m))

        last_error = None
        for cand_provider, cand_model in candidates:
            try:
                log.info(
                    "Routing stream to %s (model=%s, tier=%s)",
                    cand_provider.provider_name,
                    cand_model,
                    tier.value,
                )
                yielded_any = False
                async for chunk in cand_provider.generate_stream(
                    messages=messages,
                    model=cand_model,
                    tools=tools,
                    temperature=temperature or cfg.temperature,
                    max_tokens=max_tokens or cfg.max_tokens,
                ):
                    yielded_any = True
                    yield chunk

                if yielded_any:
                    return
            except Exception as err:
                log.warning(
                    "Streaming provider %s failed with error: %s. Trying fallback...",
                    cand_provider.provider_name,
                    err,
                )
                last_error = err

        if last_error:
            raise last_error

    @property
    def available_providers(self) -> list[str]:
        """Return the names of all available providers."""
        return list(self._providers.keys())

    @property
    def has_providers(self) -> bool:
        """Whether any providers are available."""
        return len(self._providers) > 0

    def _build_provider(
        self,
        provider_id: str,
        api_key: str | None = None,
        base_url: str | None = None,
    ) -> BaseLLMProvider | None:
        """Instantiate an LLM provider client for runtime reconfiguration or probing."""
        pid = provider_id.strip().lower()
        if pid == "gemini":
            key = api_key if api_key is not None else self._settings.gemini_api_key
            if not key:
                return None
            from seyal_ai.platform.llm.providers.gemini import GeminiProvider

            return GeminiProvider(api_key=key)
        if pid == "openai":
            key = api_key if api_key is not None else self._settings.openai_api_key
            if not key:
                return None
            from seyal_ai.platform.llm.providers.openai import OpenAIProvider

            return OpenAIProvider(api_key=key)
        if pid == "anthropic":
            key = api_key if api_key is not None else self._settings.anthropic_api_key
            if not key:
                return None
            from seyal_ai.platform.llm.providers.anthropic import AnthropicProvider

            return AnthropicProvider(api_key=key)
        if pid == "ollama":
            from seyal_ai.platform.llm.providers.ollama import OllamaProvider

            return OllamaProvider(base_url=base_url or self._settings.llm.ollama.base_url)
        return None

    async def reconfigure_provider(
        self,
        provider_id: str,
        api_key: str | None = None,
        base_url: str | None = None,
    ) -> bool:
        """Hot-reconfigure or remove a provider at runtime without restarting the server."""
        pid = provider_id.strip().lower()
        provider = self._build_provider(pid, api_key=api_key, base_url=base_url)
        if provider is None:
            self._providers.pop(pid, None)
            if not self._providers:
                self._providers["local_fallback"] = LocalZeroConfigProvider()
            return False

        if await provider.check_availability():
            self._providers[pid] = provider
            self._providers.pop("local_fallback", None)
            log.info("✓ Hot-reconfigured LLM provider '%s'", pid)
            return True

        self._providers.pop(pid, None)
        if not self._providers:
            self._providers["local_fallback"] = LocalZeroConfigProvider()
        return False

    async def test_provider(
        self,
        provider_id: str,
        api_key: str | None = None,
        base_url: str | None = None,
    ) -> tuple[bool, str]:
        """Run a real authenticated network probe against an LLM provider."""
        import httpx

        pid = provider_id.strip().lower()
        if pid == "ollama":
            url = (base_url or self._settings.llm.ollama.base_url).rstrip("/")
            try:
                async with httpx.AsyncClient(timeout=4.0) as client:
                    resp = await client.get(f"{url}/api/tags")
                if resp.status_code == 200:
                    models = resp.json().get("models", [])
                    return True, f"Ollama reachable at {url} ({len(models)} local model(s))."
                return False, f"Ollama returned HTTP {resp.status_code}."
            except Exception as exc:
                return False, f"Ollama unreachable at {url}: {exc}"

        key = (
            api_key
            if api_key is not None
            else getattr(self._settings, f"{pid}_api_key", "")
        )
        if not key or not key.strip():
            return False, f"No API key configured for '{pid}'."
        key = key.strip()

        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                if pid == "gemini":
                    resp = await client.get(
                        "https://generativelanguage.googleapis.com/v1beta/models",
                        params={"key": key, "pageSize": 1},
                    )
                elif pid == "openai":
                    resp = await client.get(
                        "https://api.openai.com/v1/models",
                        headers={"Authorization": f"Bearer {key}"},
                    )
                elif pid == "anthropic":
                    resp = await client.get(
                        "https://api.anthropic.com/v1/models",
                        headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
                    )
                else:
                    return False, f"Unsupported provider '{pid}'."

            if resp.status_code == 200:
                return True, f"{pid.capitalize()} API key verified."
            if resp.status_code in (400, 401, 403):
                return False, f"Invalid or unauthorized {pid.capitalize()} API key (HTTP {resp.status_code})."
            return False, f"{pid.capitalize()} returned HTTP {resp.status_code}."
        except Exception as exc:
            return False, f"Network probe failed for {pid}: {exc}"

    def get_diagnostics(self) -> dict[str, object]:
        """Return clear provider availability and setup guidance."""
        cfg = self._settings
        configured_keys = [
            name
            for name, val in (
                ("gemini", cfg.gemini_api_key),
                ("openai", cfg.openai_api_key),
                ("anthropic", cfg.anthropic_api_key),
            )
            if bool(val and val.strip())
        ]
        active = list(self._providers.keys())
        using_zero_config = active == ["local_fallback"]
        return {
            "active_providers": active,
            "configured_api_keys": configured_keys,
            "ollama_available": "ollama" in self._providers,
            "zero_config_fallback_active": using_zero_config,
            "setup_hint": (
                "Add GEMINI_API_KEY/OPENAI_API_KEY/ANTHROPIC_API_KEY in .env or start Ollama ('ollama run llama3')."
                if using_zero_config
                else "Ready"
            ),
        }
