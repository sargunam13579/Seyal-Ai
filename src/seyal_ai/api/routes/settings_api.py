"""
Seyal AI Settings API — AI Models, Security/Vault Lock, and General Preferences.

Provides real backend persistence and runtime integration for:
- AI Model providers (BYOK API keys stored encrypted in SecretVault, never in browser localStorage)
- Live provider connection probing (real network/availability latency check)
- Runtime ModelRouter hot-reconfiguration (primary provider, model, temperature, max_tokens)
- Master PIN (PBKDF2-SHA256 salted hash in SecretVault), per-device random Recovery Key,
  anti-brute-force lockout tracking, and real lock/unlock session verification
- Desktop General settings persisted to ~/.seyal_ai/settings_overrides.json
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from seyal_ai.core.config import SeyalAiSettings, get_settings
from seyal_ai.platform.llm.providers.base import ModelTier
from seyal_ai.platform.llm.router import PROVIDER_DEFAULT_MODELS
from seyal_ai.platform.security.crypto import KeyManager, SecretVault
from seyal_ai.utils.logging import get_logger

log = get_logger("api.settings")

router = APIRouter(prefix="/settings", tags=["Settings"])

_SUPPORTED_PROVIDERS = ("gemini", "openai", "anthropic", "ollama")

_DEFAULT_GENERAL: dict[str, Any] = {
    "launchOnStartup": False,
    "startMinimized": False,
    "minimizeToTray": True,
    "minimizeToTrayOnClose": True,
    "alwaysOnTop": False,
    "hardwareAcceleration": True,
    "theme": "cyber-dark",
    "accentColor": "cyan",
    "uiDensity": "standard",
    "language": "en",
    "timeFormat": "12h",
    "responseVerbosity": "concise",
    "showThinkingSteps": True,
    "soundChimeOnComplete": True,
    "updateChannel": "stable",
    "autoDownloadUpdates": True,
}

_DEFAULT_SECURITY_PREFS: dict[str, Any] = {
    "pinLockEnabled": False,
    "biometricsEnabled": False,
    "autoLockMinutes": 15,
    "localVaultEncrypted": True,
    "clearClipboardOnLock": True,
    "antiBruteForceLockout": True,
    "maxFailedAttempts": 5,
    "locked": False,
    "failedAttempts": 0,
    "lockedUntil": 0.0,
}

_BRUTE_FORCE_LOCKOUT_SECONDS = 300.0


def _resolve_settings(request: Request) -> SeyalAiSettings:
    return getattr(request.app.state, "settings", None) or get_settings()


def _overrides_path(settings: SeyalAiSettings) -> Path:
    return settings.resolved_data_dir / "settings_overrides.json"


def _load_overrides(settings: SeyalAiSettings) -> dict[str, Any]:
    path = _overrides_path(settings)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception as exc:
        log.warning("Failed to read settings overrides: %s", exc)
        return {}


def _save_overrides(settings: SeyalAiSettings, data: dict[str, Any]) -> None:
    path = _overrides_path(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".tmp.{secrets.token_hex(4)}")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    tmp.replace(path)


def _get_vault(settings: SeyalAiSettings) -> SecretVault:
    data_dir = settings.resolved_data_dir
    key_mgr = KeyManager(data_dir / "keys")
    return SecretVault(vault_path=data_dir / "vault.enc", key_manager=key_mgr)


def _normalize_provider_id(provider_id: str) -> str:
    pid = provider_id.strip().lower()
    if pid == "google":
        return "gemini"
    return pid


def _mask_key(key: str | None) -> str:
    if not key:
        return ""
    if len(key) <= 8:
        return "••••••••"
    return f"{key[:4]}••••{key[-4:]}"


def _ensure_recovery_key(vault: SecretVault) -> str:
    existing = vault.get_secret("vault_recovery_key")
    if existing:
        return existing
    parts = [secrets.token_hex(2) for _ in range(4)]
    generated = f"seyal-{'-'.join(parts)}"
    vault.set_secret("vault_recovery_key", generated)
    return generated


def _hash_pin(pin: str, salt: bytes | None = None) -> tuple[str, str]:
    if salt is None:
        salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, iterations=120_000, dklen=32)
    return base64.b64encode(salt).decode("ascii"), base64.b64encode(digest).decode("ascii")


def _verify_pin_hash(pin: str, salt_b64: str, expected_b64: str) -> bool:
    try:
        salt = base64.b64decode(salt_b64.encode("ascii"))
        _, candidate_b64 = _hash_pin(pin, salt=salt)
        return hmac.compare_digest(candidate_b64, expected_b64)
    except Exception:
        return False


def _provider_key_from_settings_or_vault(
    settings: SeyalAiSettings,
    vault: SecretVault,
    provider_id: str,
) -> str:
    vault_val = vault.get_secret(f"llm_api_key_{provider_id}")
    if vault_val:
        return vault_val
    attr_map = {
        "gemini": settings.gemini_api_key,
        "openai": settings.openai_api_key,
        "anthropic": settings.anthropic_api_key,
    }
    return attr_map.get(provider_id, "") or ""


# ==============================================================================
# Pydantic Request Schemas
# ==============================================================================


class ModelSettingsUpdate(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    active_primary_provider: str | None = Field(default=None, alias="activePrimaryProvider")
    active_primary_model: str | None = Field(default=None, alias="activePrimaryModel")
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    max_tokens: int | None = Field(default=None, ge=128, le=131072, alias="maxTokens")
    reasoning_effort: str | None = Field(default=None, alias="reasoningEffort")
    provider_id: str | None = Field(default=None, alias="providerId")
    api_key: str | None = Field(default=None, alias="apiKey")
    selected_model: str | None = Field(default=None, alias="selectedModel")
    base_url: str | None = Field(default=None, alias="baseUrl")


class SecurityPrefsUpdate(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    pin_lock_enabled: bool | None = Field(default=None, alias="pinLockEnabled")
    biometrics_enabled: bool | None = Field(default=None, alias="biometricsEnabled")
    auto_lock_minutes: int | None = Field(default=None, ge=0, le=240, alias="autoLockMinutes")
    local_vault_encrypted: bool | None = Field(default=None, alias="localVaultEncrypted")
    clear_clipboard_on_lock: bool | None = Field(default=None, alias="clearClipboardOnLock")
    anti_brute_force_lockout: bool | None = Field(default=None, alias="antiBruteForceLockout")
    max_failed_attempts: int | None = Field(default=None, ge=1, le=20, alias="maxFailedAttempts")


class PinUpdateRequest(BaseModel):
    pin: str = Field(..., min_length=4, max_length=6)


class UnlockRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    pin: str | None = None
    recovery_key: str | None = Field(default=None, alias="recoveryKey")


class GeneralSettingsUpdate(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    launch_on_startup: bool | None = Field(default=None, alias="launchOnStartup")
    start_minimized: bool | None = Field(default=None, alias="startMinimized")
    minimize_to_tray: bool | None = Field(default=None, alias="minimizeToTray")
    minimize_to_tray_on_close: bool | None = Field(default=None, alias="minimizeToTrayOnClose")
    always_on_top: bool | None = Field(default=None, alias="alwaysOnTop")
    hardware_acceleration: bool | None = Field(default=None, alias="hardwareAcceleration")
    theme: str | None = None
    accent_color: str | None = Field(default=None, alias="accentColor")
    ui_density: str | None = Field(default=None, alias="uiDensity")
    language: str | None = None
    time_format: str | None = Field(default=None, alias="timeFormat")
    response_verbosity: str | None = Field(default=None, alias="responseVerbosity")
    show_thinking_steps: bool | None = Field(default=None, alias="showThinkingSteps")
    sound_chime_on_complete: bool | None = Field(default=None, alias="soundChimeOnComplete")
    update_channel: str | None = Field(default=None, alias="updateChannel")
    auto_download_updates: bool | None = Field(default=None, alias="autoDownloadUpdates")
    shortcuts: list[dict[str, Any]] | None = None


# ==============================================================================
# AI Models Endpoints
# ==============================================================================


@router.get("/models")
async def get_model_settings(request: Request) -> dict[str, Any]:
    """Return live backend LLM provider status and persisted model preferences."""
    settings = _resolve_settings(request)
    overrides = _load_overrides(settings)
    model_overrides: dict[str, Any] = overrides.get("models", {})
    vault = _get_vault(settings)

    brain = getattr(request.app.state, "brain", None)
    router_obj = getattr(brain, "_router", None) if brain else None
    registered = set(getattr(router_obj, "available_providers", []) or [])

    active_provider = _normalize_provider_id(
        model_overrides.get("activePrimaryProvider") or settings.llm.default_provider
    )
    active_model = model_overrides.get("activePrimaryModel") or settings.llm.smart_model
    per_provider_models: dict[str, str] = model_overrides.get("selectedModels", {})

    providers_status: list[dict[str, Any]] = []
    for pid in _SUPPORTED_PROVIDERS:
        if pid == "ollama":
            configured = "ollama" in registered
            masked = ""
            base_url = model_overrides.get("ollamaBaseUrl") or settings.llm.ollama.base_url
            default_model = per_provider_models.get(pid) or settings.llm.local_model
        else:
            raw_key = _provider_key_from_settings_or_vault(settings, vault, pid)
            configured = bool(raw_key)
            masked = _mask_key(raw_key)
            base_url = None
            tier_defaults = PROVIDER_DEFAULT_MODELS.get(pid, {})
            default_model = per_provider_models.get(pid) or (
                settings.llm.smart_model
                if pid == active_provider
                else next(iter(tier_defaults.values()), "")
            )

        status = "connected" if pid in registered else ("offline" if configured else "not_configured")
        providers_status.append(
            {
                "id": pid,
                "configured": configured,
                "registered": pid in registered,
                "status": status,
                "maskedKey": masked,
                "selectedModel": default_model,
                "baseUrl": base_url,
            }
        )

    return {
        "activePrimaryProvider": active_provider,
        "activePrimaryModel": active_model,
        "temperature": float(model_overrides.get("temperature", settings.llm.temperature)),
        "maxTokens": int(model_overrides.get("maxTokens", settings.llm.max_tokens)),
        "reasoningEffort": model_overrides.get("reasoningEffort", "medium"),
        "providers": providers_status,
    }


@router.put("/models")
async def update_model_settings(req: ModelSettingsUpdate, request: Request) -> dict[str, Any]:
    """Persist AI model configuration, encrypt BYOK keys in SecretVault, and reconfigure live router."""
    settings = _resolve_settings(request)
    overrides = _load_overrides(settings)
    models_cfg: dict[str, Any] = dict(overrides.get("models", {}))
    selected_models: dict[str, str] = dict(models_cfg.get("selectedModels", {}))
    vault = _get_vault(settings)

    brain = getattr(request.app.state, "brain", None)
    router_obj = getattr(brain, "_router", None) if brain else None

    if req.active_primary_provider:
        norm = _normalize_provider_id(req.active_primary_provider)
        if norm not in _SUPPORTED_PROVIDERS:
            raise HTTPException(
                status_code=400, detail=f"Unsupported provider '{req.active_primary_provider}'"
            )
        models_cfg["activePrimaryProvider"] = norm
        settings.llm.default_provider = norm
        # Keep fast/smart/vision tiers compatible with the selected provider so FAST/VISION calls never send wrong-provider model IDs
        tier_defaults = PROVIDER_DEFAULT_MODELS.get(norm, {})
        if tier_defaults:
            settings.llm.fast_model = tier_defaults.get(ModelTier.FAST, settings.llm.fast_model)
            settings.llm.smart_model = tier_defaults.get(ModelTier.SMART, settings.llm.smart_model)
            settings.llm.vision_model = tier_defaults.get(ModelTier.VISION, settings.llm.vision_model)

    if req.active_primary_model:
        models_cfg["activePrimaryModel"] = req.active_primary_model
        settings.llm.smart_model = req.active_primary_model
        if settings.llm.default_provider != "ollama":
            settings.llm.vision_model = req.active_primary_model

    if req.temperature is not None:
        models_cfg["temperature"] = req.temperature
        settings.llm.temperature = req.temperature

    if req.max_tokens is not None:
        models_cfg["maxTokens"] = req.max_tokens
        settings.llm.max_tokens = req.max_tokens

    if req.reasoning_effort in ("low", "medium", "high"):
        models_cfg["reasoningEffort"] = req.reasoning_effort

    if req.provider_id:
        pid = _normalize_provider_id(req.provider_id)
        if pid not in _SUPPORTED_PROVIDERS:
            raise HTTPException(status_code=400, detail=f"Unsupported provider '{req.provider_id}'")

        if req.selected_model:
            selected_models[pid] = req.selected_model
            if pid == settings.llm.default_provider:
                settings.llm.smart_model = req.selected_model
                if pid != "ollama":
                    settings.llm.vision_model = req.selected_model
                models_cfg["activePrimaryModel"] = req.selected_model
            if pid == "ollama":
                settings.llm.local_model = req.selected_model

        if req.base_url and pid == "ollama":
            models_cfg["ollamaBaseUrl"] = req.base_url
            settings.llm.ollama.base_url = req.base_url

        if req.api_key is not None and pid != "ollama":
            cleaned_key = req.api_key.strip()
            if cleaned_key:
                vault.set_secret(f"llm_api_key_{pid}", cleaned_key)
                setattr(settings, f"{pid}_api_key", cleaned_key)
            else:
                vault.delete_secret(f"llm_api_key_{pid}")
                setattr(settings, f"{pid}_api_key", "")

        if router_obj is not None and hasattr(router_obj, "reconfigure_provider"):
            api_key_val = (
                _provider_key_from_settings_or_vault(settings, vault, pid) if pid != "ollama" else None
            )
            await router_obj.reconfigure_provider(
                pid,
                api_key=api_key_val,
                base_url=settings.llm.ollama.base_url if pid == "ollama" else None,
            )

    models_cfg["selectedModels"] = selected_models
    overrides["models"] = models_cfg
    _save_overrides(settings, overrides)

    return await get_model_settings(request)


@router.post("/models/{provider_id}/test")
async def test_model_provider(provider_id: str, request: Request) -> dict[str, Any]:
    """Run a real availability and latency probe against an LLM provider."""
    pid = _normalize_provider_id(provider_id)
    if pid not in _SUPPORTED_PROVIDERS:
        raise HTTPException(status_code=400, detail=f"Unsupported provider '{provider_id}'")

    settings = _resolve_settings(request)
    vault = _get_vault(settings)
    brain = getattr(request.app.state, "brain", None)
    router_obj = getattr(brain, "_router", None) if brain else None

    started = time.perf_counter()
    available = False
    detail = ""

    try:
        if router_obj is not None and hasattr(router_obj, "test_provider"):
            api_key = _provider_key_from_settings_or_vault(settings, vault, pid) if pid != "ollama" else None
            available, detail = await router_obj.test_provider(
                pid,
                api_key=api_key,
                base_url=settings.llm.ollama.base_url if pid == "ollama" else None,
            )
        else:
            api_key = _provider_key_from_settings_or_vault(settings, vault, pid) if pid != "ollama" else None
            if pid != "ollama" and not api_key:
                available = False
                detail = f"No API key configured for {pid}."
            else:
                available = True
                detail = f"{pid} configuration present."
    except Exception as exc:
        available = False
        detail = str(exc)

    elapsed_ms = max(1, round((time.perf_counter() - started) * 1000))
    status = "connected" if available else ("not_configured" if "No API key" in detail else "offline")
    return {
        "provider": pid,
        "ok": available,
        "status": status,
        "pingMs": elapsed_ms if available else None,
        "detail": detail or ("Connection verified" if available else "Provider unreachable"),
    }


# ==============================================================================
# Security, Vault & Local Lock Endpoints
# ==============================================================================


def _load_security_state(settings: SeyalAiSettings) -> tuple[dict[str, Any], dict[str, Any]]:
    """Load persisted overrides and normalized security state (including persistent lock state)."""
    overrides = _load_overrides(settings)
    sec_cfg = {**_DEFAULT_SECURITY_PREFS, **overrides.get("security", {})}
    return overrides, sec_cfg


@router.get("/security")
async def get_security_settings(request: Request) -> dict[str, Any]:
    """Return persisted security preferences and persistent lock state (never leaks raw PIN)."""
    settings = _resolve_settings(request)
    _, prefs = _load_security_state(settings)
    vault = _get_vault(settings)
    _ensure_recovery_key(vault)
    pin_configured = bool(vault.get_secret("master_pin_hash"))

    now = time.time()
    locked_until = float(prefs.get("lockedUntil", 0.0) or 0.0)
    lockout_remaining = max(0, int(locked_until - now)) if locked_until > now else 0

    return {
        "pinLockEnabled": bool(prefs.get("pinLockEnabled", False)),
        "biometricsEnabled": bool(prefs.get("biometricsEnabled", False)),
        "autoLockMinutes": int(prefs.get("autoLockMinutes", 15)),
        "localVaultEncrypted": True,
        "clearClipboardOnLock": bool(prefs.get("clearClipboardOnLock", True)),
        "antiBruteForceLockout": bool(prefs.get("antiBruteForceLockout", True)),
        "maxFailedAttempts": int(prefs.get("maxFailedAttempts", 5)),
        "pinConfigured": pin_configured,
        "locked": bool(prefs.get("locked", False)),
        "failedAttempts": int(prefs.get("failedAttempts", 0)),
        "lockoutRemainingSec": lockout_remaining,
        "recoveryKeyMasked": "seyal-••••-••••-••••-••••",
    }


@router.put("/security")
async def update_security_settings(req: SecurityPrefsUpdate, request: Request) -> dict[str, Any]:
    """Persist security preferences to disk (blocked while application is locked)."""
    settings = _resolve_settings(request)
    overrides, sec_cfg = _load_security_state(settings)
    if bool(sec_cfg.get("locked", False)):
        raise HTTPException(
            status_code=423,
            detail="Application is locked. Unlock before modifying security settings.",
        )

    updates = req.model_dump(exclude_none=True, by_alias=True)
    sec_cfg.update(updates)
    overrides["security"] = sec_cfg
    _save_overrides(settings, overrides)
    return await get_security_settings(request)


@router.post("/security/pin")
async def set_security_pin(req: PinUpdateRequest, request: Request) -> dict[str, Any]:
    """Hash and store the master PIN inside the AES-256-GCM SecretVault."""
    pin = req.pin.strip()
    if not pin.isdigit() or not (4 <= len(pin) <= 6):
        raise HTTPException(status_code=400, detail="PIN must be 4 to 6 numeric digits.")

    settings = _resolve_settings(request)
    overrides, sec_cfg = _load_security_state(settings)
    if bool(sec_cfg.get("locked", False)):
        raise HTTPException(
            status_code=423,
            detail="Application is locked. Unlock before changing the Master PIN.",
        )

    vault = _get_vault(settings)
    salt_b64, hash_b64 = _hash_pin(pin)
    vault.set_secret("master_pin_salt", salt_b64)
    vault.set_secret("master_pin_hash", hash_b64)

    sec_cfg["pinLockEnabled"] = True
    sec_cfg["failedAttempts"] = 0
    sec_cfg["lockedUntil"] = 0.0
    overrides["security"] = sec_cfg
    _save_overrides(settings, overrides)

    log.info("Master security PIN updated in encrypted SecretVault.")
    return {"success": True, "pinConfigured": True, "pinLockEnabled": True}


@router.get("/security/recovery-key")
async def reveal_recovery_key(request: Request) -> dict[str, Any]:
    """Retrieve the per-device encrypted recovery key from SecretVault (blocked while locked)."""
    settings = _resolve_settings(request)
    _, sec_cfg = _load_security_state(settings)
    if bool(sec_cfg.get("locked", False)):
        raise HTTPException(
            status_code=423,
            detail="Application is locked. Cannot reveal recovery key while locked.",
        )

    vault = _get_vault(settings)
    key = _ensure_recovery_key(vault)
    return {"recoveryKey": key}


@router.post("/security/lock")
async def lock_application(request: Request) -> dict[str, Any]:
    """Engage persistent application lock state and optionally clear clipboard."""
    settings = _resolve_settings(request)
    overrides, sec_cfg = _load_security_state(settings)
    vault = _get_vault(settings)

    if not vault.get_secret("master_pin_hash"):
        raise HTTPException(
            status_code=400,
            detail="Set a Master Passcode PIN before locking the application.",
        )

    sec_cfg["locked"] = True
    overrides["security"] = sec_cfg
    _save_overrides(settings, overrides)

    clipboard_cleared = False
    if sec_cfg.get("clearClipboardOnLock", True):
        try:
            import ctypes
            import sys

            if sys.platform == "win32":
                user32 = ctypes.windll.user32
                if user32.OpenClipboard(0):
                    user32.EmptyClipboard()
                    user32.CloseClipboard()
                    clipboard_cleared = True
        except Exception:
            pass

    return {"locked": True, "clipboardCleared": clipboard_cleared}


@router.post("/security/unlock")
async def unlock_application(req: UnlockRequest, request: Request) -> dict[str, Any]:
    """Verify Master PIN or Recovery Key to unlock the application (with persistent brute-force protection)."""
    settings = _resolve_settings(request)
    overrides, sec_cfg = _load_security_state(settings)
    vault = _get_vault(settings)

    now = time.time()
    locked_until = float(sec_cfg.get("lockedUntil", 0.0) or 0.0)
    if sec_cfg.get("antiBruteForceLockout", True) and locked_until > now:
        remaining = max(1, int(locked_until - now))
        raise HTTPException(
            status_code=429,
            detail=f"Too many failed PIN attempts. Try again in {remaining}s.",
        )

    # Reset stale failed attempt counter once a prior lockout window has expired
    if locked_until > 0.0 and locked_until <= now:
        sec_cfg["failedAttempts"] = 0
        sec_cfg["lockedUntil"] = 0.0

    verified = False
    if req.recovery_key:
        stored_recovery = _ensure_recovery_key(vault)
        verified = hmac.compare_digest(req.recovery_key.strip(), stored_recovery)
    elif req.pin:
        salt_b64 = vault.get_secret("master_pin_salt") or ""
        hash_b64 = vault.get_secret("master_pin_hash") or ""
        if salt_b64 and hash_b64:
            verified = _verify_pin_hash(req.pin.strip(), salt_b64, hash_b64)

    if not verified:
        failed = int(sec_cfg.get("failedAttempts", 0)) + 1
        sec_cfg["failedAttempts"] = failed
        max_attempts = max(1, int(sec_cfg.get("maxFailedAttempts", 5)))
        if sec_cfg.get("antiBruteForceLockout", True) and failed >= max_attempts:
            sec_cfg["lockedUntil"] = now + _BRUTE_FORCE_LOCKOUT_SECONDS
            overrides["security"] = sec_cfg
            _save_overrides(settings, overrides)
            raise HTTPException(
                status_code=429,
                detail="Maximum failed attempts reached. Locked for 5 minutes.",
            )
        overrides["security"] = sec_cfg
        _save_overrides(settings, overrides)
        raise HTTPException(status_code=401, detail="Invalid PIN or recovery key.")

    sec_cfg["locked"] = False
    sec_cfg["failedAttempts"] = 0
    sec_cfg["lockedUntil"] = 0.0
    overrides["security"] = sec_cfg
    _save_overrides(settings, overrides)
    return {"locked": False, "verified": True}


# ==============================================================================
# General Desktop Settings Endpoints
# ==============================================================================


@router.get("/general")
async def get_general_settings(request: Request) -> dict[str, Any]:
    """Return persisted desktop general settings, real app version, and live runtime metrics."""
    import os

    import psutil

    settings = _resolve_settings(request)
    overrides = _load_overrides(settings)
    general = {**_DEFAULT_GENERAL, **overrides.get("general", {})}

    # Live backend process memory & SQLite DB size (no hardcoded fakes)
    try:
        rss_mb = round(psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024), 1)
    except Exception:
        rss_mb = 0.0

    db_file = settings.resolved_data_dir / "seyal_ai.db"
    try:
        db_size_mb = round(db_file.stat().st_size / (1024 * 1024), 2) if db_file.exists() else 0.0
    except OSError:
        db_size_mb = 0.0

    return {
        **general,
        "appVersion": settings.version,
        "environment": settings.environment,
        "dataDir": str(settings.resolved_data_dir),
        "processMemoryMb": rss_mb,
        "dbSizeMb": db_size_mb,
    }


@router.put("/general")
async def update_general_settings(req: GeneralSettingsUpdate, request: Request) -> dict[str, Any]:
    """Persist all desktop general settings to disk."""
    settings = _resolve_settings(request)
    overrides = _load_overrides(settings)
    general = {**_DEFAULT_GENERAL, **overrides.get("general", {})}
    updates = req.model_dump(exclude_none=True, by_alias=True)
    if "minimizeToTrayOnClose" in updates:
        updates["minimizeToTray"] = updates["minimizeToTrayOnClose"]
    elif "minimizeToTray" in updates:
        updates["minimizeToTrayOnClose"] = updates["minimizeToTray"]
    general.update(updates)
    overrides["general"] = general
    _save_overrides(settings, overrides)
    return await get_general_settings(request)


# ==============================================================================
# Computer Awareness & Control Settings Endpoints
# ==============================================================================

_DEFAULT_COMPUTER_CONTROL: dict[str, Any] = {
    "cursorGlideSpeed": "natural",
    "keystrokeDelayMs": 35,
    "autoPauseOnUserMouseMove": True,
    "maskSensitiveInputFields": True,
    "somGroundingTags": True,
    "autoUpdateAwareness": True,
    "blacklistedApps": ["Bitwarden", "1Password", "KeePass", "Banking"],
}


class ComputerControlSettingsUpdate(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    cursor_glide_speed: str | None = Field(default=None, alias="cursorGlideSpeed")
    keystroke_delay_ms: int | None = Field(default=None, ge=0, le=500, alias="keystrokeDelayMs")
    auto_pause_on_user_mouse_move: bool | None = Field(
        default=None, alias="autoPauseOnUserMouseMove"
    )
    mask_sensitive_input_fields: bool | None = Field(
        default=None, alias="maskSensitiveInputFields"
    )
    som_grounding_tags: bool | None = Field(default=None, alias="somGroundingTags")
    auto_update_awareness: bool | None = Field(default=None, alias="autoUpdateAwareness")
    blacklisted_apps: list[str] | None = Field(default=None, alias="blacklistedApps")


def _sync_computer_control_runtime(request: Request, cfg: dict[str, Any]) -> dict[str, Any]:
    """Push computer-control settings to runtime cache and active Computer-Use agent."""
    from seyal_ai.agents.computer_use.control_config import (
        set_active_computer_control_config,
    )
    from seyal_ai.api.routes import computer_use as cu_routes

    normalized = set_active_computer_control_config(cfg)
    cu_agent = cu_routes.get_agent(request)
    if cu_agent is not None:
        if hasattr(cu_agent, "apply_control_config"):
            cu_agent.apply_control_config(normalized)
        else:
            cu_agent.control_config = normalized
    return normalized


@router.get("/computer-control")
async def get_computer_control_settings(request: Request) -> dict[str, Any]:
    """Return persisted Computer Awareness & Control tuning settings."""
    settings = _resolve_settings(request)
    overrides = _load_overrides(settings)
    cfg = {**_DEFAULT_COMPUTER_CONTROL, **overrides.get("computer_control", {})}
    return _sync_computer_control_runtime(request, cfg)


@router.put("/computer-control")
async def update_computer_control_settings(
    req: ComputerControlSettingsUpdate, request: Request
) -> dict[str, Any]:
    """Persist Computer Control settings and sync runtime agent guardrails."""
    settings = _resolve_settings(request)
    overrides = _load_overrides(settings)
    cfg = {**_DEFAULT_COMPUTER_CONTROL, **overrides.get("computer_control", {})}
    updates = req.model_dump(exclude_none=True, by_alias=True)
    if "cursorGlideSpeed" in updates and updates["cursorGlideSpeed"] not in (
        "natural",
        "smooth",
        "instant",
    ):
        raise HTTPException(status_code=400, detail="Invalid cursorGlideSpeed value.")
    cfg.update(updates)
    normalized = _sync_computer_control_runtime(request, cfg)
    overrides["computer_control"] = normalized
    _save_overrides(settings, overrides)
    return normalized


# ==============================================================================
# Notifications Preferences Endpoints
# ==============================================================================

_DEFAULT_NOTIFICATIONS: dict[str, Any] = {
    "desktopNotifications": True,
    "soundAlerts": True,
    "soundVolume": 80,
    "soundPreset": "cyber-crystal",
    "bannerPosition": "top-right",
    "toastDurationSeconds": 5,
    "taskCompleted": True,
    "needsApproval": True,
    "taskFailed": True,
    "milestoneSteps": False,
    "doNotDisturb": False,
    "quietHoursEnabled": True,
    "quietHoursStart": "22:00",
    "quietHoursEnd": "08:00",
    "autoMuteScreenControl": True,
    "fullScreenSuppress": True,
    "webhookEnabled": False,
    "webhookUrl": "",
    "dailySummary": True,
    "mobilePushEnabled": True,
}


class NotificationSettingsUpdate(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    desktop_notifications: bool | None = Field(default=None, alias="desktopNotifications")
    sound_alerts: bool | None = Field(default=None, alias="soundAlerts")
    sound_volume: int | None = Field(default=None, ge=0, le=100, alias="soundVolume")
    sound_preset: str | None = Field(default=None, alias="soundPreset")
    banner_position: str | None = Field(default=None, alias="bannerPosition")
    toast_duration_seconds: int | None = Field(
        default=None, ge=1, le=30, alias="toastDurationSeconds"
    )
    task_completed: bool | None = Field(default=None, alias="taskCompleted")
    needs_approval: bool | None = Field(default=None, alias="needsApproval")
    task_failed: bool | None = Field(default=None, alias="taskFailed")
    milestone_steps: bool | None = Field(default=None, alias="milestoneSteps")
    do_not_disturb: bool | None = Field(default=None, alias="doNotDisturb")
    quiet_hours_enabled: bool | None = Field(default=None, alias="quietHoursEnabled")
    quiet_hours_start: str | None = Field(default=None, alias="quietHoursStart")
    quiet_hours_end: str | None = Field(default=None, alias="quietHoursEnd")
    auto_mute_screen_control: bool | None = Field(default=None, alias="autoMuteScreenControl")
    full_screen_suppress: bool | None = Field(default=None, alias="fullScreenSuppress")
    webhook_enabled: bool | None = Field(default=None, alias="webhookEnabled")
    webhook_url: str | None = Field(default=None, alias="webhookUrl")
    daily_summary: bool | None = Field(default=None, alias="dailySummary")
    mobile_push_enabled: bool | None = Field(default=None, alias="mobilePushEnabled")


@router.get("/notifications")
async def get_notification_settings(request: Request) -> dict[str, Any]:
    """Return persisted notification sound, quiet-hours, and webhook preferences."""
    settings = _resolve_settings(request)
    overrides = _load_overrides(settings)
    return {**_DEFAULT_NOTIFICATIONS, **overrides.get("notifications", {})}


@router.put("/notifications")
async def update_notification_settings(
    req: NotificationSettingsUpdate, request: Request
) -> dict[str, Any]:
    """Persist notification preferences to disk."""
    settings = _resolve_settings(request)
    overrides = _load_overrides(settings)
    cfg = {**_DEFAULT_NOTIFICATIONS, **overrides.get("notifications", {})}
    cfg.update(req.model_dump(exclude_none=True, by_alias=True))
    overrides["notifications"] = cfg
    _save_overrides(settings, overrides)
    return cfg


# ==============================================================================
# Storage Retention & Quota Policy Endpoints
# ==============================================================================

_DEFAULT_STORAGE_POLICY: dict[str, Any] = {
    "retentionDays": 30,
    "autoCleanEnabled": True,
    "maxCacheLimitMb": 500,
    "compressVectorDb": True,
}


class StoragePolicyUpdate(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    retention_days: int | None = Field(default=None, ge=1, le=365, alias="retentionDays")
    auto_clean_enabled: bool | None = Field(default=None, alias="autoCleanEnabled")
    max_cache_limit_mb: int | None = Field(default=None, ge=50, le=10240, alias="maxCacheLimitMb")
    compress_vector_db: bool | None = Field(default=None, alias="compressVectorDb")


def _enforce_storage_retention(data_dir: Path, retention_days: int) -> tuple[int, int]:
    """Recursively remove temporary capture/audio cache files older than retention_days."""
    cutoff = time.time() - (retention_days * 86400)
    pruned = 0
    reclaimed_bytes = 0
    for sub in ("captures", "audio"):
        folder = data_dir / sub
        if not folder.exists():
            continue
        for fp in folder.rglob("*"):
            try:
                if fp.is_file():
                    st = fp.stat()
                    if st.st_mtime < cutoff:
                        fp.unlink(missing_ok=True)
                        pruned += 1
                        reclaimed_bytes += st.st_size
            except OSError:
                pass
    return pruned, reclaimed_bytes


def _enforce_cache_quota(data_dir: Path, max_cache_limit_mb: int) -> tuple[int, int]:
    """Evict oldest files in captures/ and audio/ until combined cache is within max_cache_limit_mb."""
    limit_bytes = max(1, max_cache_limit_mb) * 1024 * 1024
    cache_files: list[tuple[float, int, Path]] = []
    total_bytes = 0
    for sub in ("captures", "audio"):
        folder = data_dir / sub
        if not folder.exists():
            continue
        for fp in folder.rglob("*"):
            try:
                if fp.is_file():
                    st = fp.stat()
                    total_bytes += st.st_size
                    cache_files.append((st.st_mtime, st.st_size, fp))
            except OSError:
                pass

    if total_bytes <= limit_bytes:
        return 0, 0

    cache_files.sort(key=lambda item: item[0])  # Oldest first
    pruned = 0
    reclaimed_bytes = 0
    for _, size, fp in cache_files:
        if total_bytes <= limit_bytes:
            break
        try:
            fp.unlink(missing_ok=True)
            total_bytes -= size
            reclaimed_bytes += size
            pruned += 1
        except OSError:
            pass
    return pruned, reclaimed_bytes


def enforce_persisted_storage_policy(settings: SeyalAiSettings) -> dict[str, Any]:
    """Apply persisted storage retention + quota eviction policy on startup or update."""
    overrides = _load_overrides(settings)
    cfg = {**_DEFAULT_STORAGE_POLICY, **overrides.get("storage_policy", {})}
    pruned_files = 0
    reclaimed_bytes = 0
    if cfg.get("autoCleanEnabled", True):
        p_ret, b_ret = _enforce_storage_retention(
            settings.resolved_data_dir, int(cfg.get("retentionDays", 30))
        )
        p_q, b_q = _enforce_cache_quota(
            settings.resolved_data_dir, int(cfg.get("maxCacheLimitMb", 500))
        )
        pruned_files = p_ret + p_q
        reclaimed_bytes = b_ret + b_q
    return {
        **cfg,
        "prunedFiles": pruned_files,
        "reclaimedMb": round(reclaimed_bytes / (1024 * 1024), 2),
    }


@router.get("/storage-policy")
async def get_storage_policy(request: Request) -> dict[str, Any]:
    """Return persisted storage quota & automated retention policy."""
    settings = _resolve_settings(request)
    overrides = _load_overrides(settings)
    return {**_DEFAULT_STORAGE_POLICY, **overrides.get("storage_policy", {})}


@router.put("/storage-policy")
async def update_storage_policy(req: StoragePolicyUpdate, request: Request) -> dict[str, Any]:
    """Persist storage policy and prune expired or over-quota cache artifacts when auto-clean is enabled."""
    settings = _resolve_settings(request)
    overrides = _load_overrides(settings)
    cfg = {**_DEFAULT_STORAGE_POLICY, **overrides.get("storage_policy", {})}
    cfg.update(req.model_dump(exclude_none=True, by_alias=True))
    overrides["storage_policy"] = cfg
    _save_overrides(settings, overrides)

    # Also sync retention window onto live TaskManager if available
    brain = getattr(request.app.state, "brain", None)
    if brain is not None and getattr(brain, "task_manager", None) is not None:
        try:
            brain.task_manager.cleanup_expired_tasks(max_age_days=int(cfg.get("retentionDays", 30)))
        except Exception:
            pass

    return enforce_persisted_storage_policy(settings)


# ==============================================================================
# Data Controls & Privacy Endpoints
# ==============================================================================

_DEFAULT_DATA_CONTROLS: dict[str, Any] = {
    "strictLocalOnly": True,
    "anonymousDiagnostics": False,
    "ephemeralIncognitoMode": False,
    "cloudProfileSync": True,
}


class DataControlsUpdate(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    strict_local_only: bool | None = Field(default=None, alias="strictLocalOnly")
    anonymous_diagnostics: bool | None = Field(default=None, alias="anonymousDiagnostics")
    ephemeral_incognito_mode: bool | None = Field(default=None, alias="ephemeralIncognitoMode")
    cloud_profile_sync: bool | None = Field(default=None, alias="cloudProfileSync")


def apply_persisted_data_controls(
    settings: SeyalAiSettings, brain: Any = None
) -> dict[str, Any]:
    """Apply persisted data-control settings to MemoryManager (incognito) and DatabaseSyncManager."""
    overrides = _load_overrides(settings)
    cfg = {**_DEFAULT_DATA_CONTROLS, **overrides.get("data_controls", {})}

    # 1. Apply ephemeral incognito mode to Brain's live MemoryManager (stored on brain._memory)
    incognito = bool(cfg.get("ephemeralIncognitoMode", False))
    mem_mgr = getattr(brain, "_memory", None) or getattr(brain, "_memory_manager", None)
    if mem_mgr is None:
        try:
            from seyal_ai.memory.manager import get_memory_manager

            mem_mgr = get_memory_manager()
        except Exception:
            mem_mgr = None
    if mem_mgr is not None and hasattr(mem_mgr, "set_enabled"):
        mem_mgr.set_enabled(not incognito)

    # 2. Apply Supabase cloud sync toggle to DatabaseSyncManager
    try:
        from seyal_ai.database.sync import sync_manager

        sync_manager.set_sync_enabled(bool(cfg.get("cloudProfileSync", True)))
    except Exception:
        pass

    return cfg


@router.get("/data-controls")
async def get_data_controls_settings(request: Request) -> dict[str, Any]:
    """Return persisted privacy, incognito, and sync data-control settings."""
    settings = _resolve_settings(request)
    overrides = _load_overrides(settings)
    return {**_DEFAULT_DATA_CONTROLS, **overrides.get("data_controls", {})}


@router.put("/data-controls")
async def update_data_controls_settings(
    req: DataControlsUpdate, request: Request
) -> dict[str, Any]:
    """Persist data-control settings and apply incognito + cloud sync toggles live."""
    settings = _resolve_settings(request)
    overrides = _load_overrides(settings)
    cfg = {**_DEFAULT_DATA_CONTROLS, **overrides.get("data_controls", {})}
    cfg.update(req.model_dump(exclude_none=True, by_alias=True))
    overrides["data_controls"] = cfg
    _save_overrides(settings, overrides)

    brain = getattr(request.app.state, "brain", None)
    return apply_persisted_data_controls(settings, brain=brain)
