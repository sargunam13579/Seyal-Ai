"""
Seyal AI API — Authentication Routes (Supabase + Offline Local Desktop PIN Auth).

Provides endpoints for:
- Verifying Supabase / local desktop JWT authentication (`/api/auth/me`)
- Reporting auth system configuration status (`/api/auth/status`)
- Offline local desktop PIN / recovery-key authentication (`/api/auth/local-login`)
  that mints a signed HS256 JWT without requiring internet or Supabase connectivity.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import time
from typing import Any

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel

from seyal_ai.core.config import SeyalAiSettings, get_settings
from seyal_ai.platform.security.crypto import KeyManager, SecretVault
from seyal_ai.security.supabase_auth import SupabaseUser, get_current_user

router = APIRouter(prefix="/auth", tags=["Authentication"])


class LocalLoginRequest(BaseModel):
    pin: str | None = None
    recovery_key: str | None = None


def _get_vault(settings: SeyalAiSettings) -> SecretVault:
    data_dir = settings.resolved_data_dir
    return SecretVault(
        vault_path=data_dir / "vault.enc",
        key_manager=KeyManager(data_dir / "keys"),
    )


def _verify_vault_pin(pin: str, vault: SecretVault) -> bool:
    salt_b64 = vault.get_secret("master_pin_salt")
    hash_b64 = vault.get_secret("master_pin_hash")
    if not salt_b64 or not hash_b64:
        return False
    try:
        salt = base64.b64decode(salt_b64.encode("ascii"))
        digest = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, iterations=120_000, dklen=32)
        candidate = base64.b64encode(digest).decode("ascii")
        return hmac.compare_digest(candidate, hash_b64)
    except Exception:
        return False


def _get_or_create_local_jwt_secret(settings: SeyalAiSettings, vault: SecretVault) -> str:
    configured = (settings.supabase_jwt_secret or settings.security.supabase_jwt_secret or "").strip()
    if configured:
        return configured
    existing = vault.get_secret("local_jwt_signing_key")
    if existing:
        return existing
    generated = secrets.token_urlsafe(48)
    vault.set_secret("local_jwt_signing_key", generated)
    return generated


@router.get("/me")
async def get_auth_me(
    user: SupabaseUser = Depends(get_current_user),
) -> dict[str, Any]:
    """Return the current authenticated user profile from a verified JWT."""
    return {
        "authenticated": True,
        "user_id": user.user_id,
        "email": user.email,
        "role": user.role,
        "aud": user.aud,
        "user_metadata": user.user_metadata,
    }


@router.post("/local-login")
async def local_desktop_login(req: LocalLoginRequest, request: Request) -> dict[str, Any]:
    """
    Authenticate offline on the local desktop using the vault Master PIN,
    SEYAL_AI_PIN env var, or encrypted Recovery Key, returning a signed HS256 JWT.
    """
    settings: SeyalAiSettings = getattr(request.app.state, "settings", get_settings())
    vault = _get_vault(settings)

    pin_val = (req.pin or "").strip()
    recovery_val = (req.recovery_key or "").strip()

    has_vault_pin = bool(vault.get_secret("master_pin_hash"))
    env_pin = (getattr(settings, "seyal_ai_pin", "") or os.environ.get("SEYAL_AI_PIN", "")).strip()

    verified = False
    if recovery_val:
        stored_recovery = vault.get_secret("vault_recovery_key")
        if stored_recovery and hmac.compare_digest(recovery_val, stored_recovery):
            verified = True
    elif pin_val:
        if (has_vault_pin and _verify_vault_pin(pin_val, vault)) or (
            env_pin and hmac.compare_digest(pin_val, env_pin)
        ):
            verified = True

    if not verified:
        if not has_vault_pin and not env_pin and not vault.get_secret("vault_recovery_key"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No local PIN configured. Set SEYAL_AI_PIN or configure a Master PIN in Security Settings.",
            )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid local PIN or recovery key.",
        )

    signing_secret = _get_or_create_local_jwt_secret(settings, vault)
    ttl_seconds = max(300, int(settings.security.session_timeout_minutes) * 60)
    now = int(time.time())
    payload = {
        "sub": "local-desktop-user",
        "email": "user@seyal.local",
        "role": "authenticated",
        "aud": "authenticated",
        "iss": "seyal-local",
        "iat": now,
        "exp": now + ttl_seconds,
        "user_metadata": {"auth_mode": "local_pin"},
    }
    token = jwt.encode(payload, signing_secret, algorithm="HS256")
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": ttl_seconds,
        "user": {
            "id": payload["sub"],
            "email": payload["email"],
            "role": payload["role"],
        },
    }


@router.get("/status")
async def get_auth_status(request: Request) -> dict[str, Any]:
    """Return the Auth system status (Supabase + offline local PIN availability)."""
    settings: SeyalAiSettings = getattr(request.app.state, "settings", get_settings())

    has_supabase_url = bool(settings.supabase_url or settings.security.supabase_url)
    has_jwt_secret = bool(
        settings.supabase_jwt_secret
        or settings.security.supabase_jwt_secret
    )
    local_pin_ready = bool(
        (getattr(settings, "seyal_ai_pin", "") or os.environ.get("SEYAL_AI_PIN", "")).strip()
    )
    if not local_pin_ready:
        try:
            vault_path = settings.resolved_data_dir / "vault.enc"
            if vault_path.exists():
                local_pin_ready = bool(_get_vault(settings).get_secret("master_pin_hash"))
        except Exception:
            local_pin_ready = False

    return {
        "provider": "supabase",
        "configured": has_supabase_url,
        "require_auth": settings.security.require_auth,
        "supabase_url": settings.supabase_url or settings.security.supabase_url,
        "jwt_verification_enabled": has_jwt_secret,
        "local_pin_auth_enabled": local_pin_ready,
        "status": "ready" if (has_supabase_url or local_pin_ready) else "missing_configuration",
    }
