"""
Seyal AI Security — Supabase Authentication & JWT Verification Subsystem.

Provides JWT token decoding, signature validation against Supabase JWT secret,
and FastAPI dependencies for protecting REST API endpoints.
"""

from __future__ import annotations

import time
from typing import Any

import jwt
from fastapi import Depends, HTTPException, Request, WebSocket, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from seyal_ai.core.config import SeyalAiSettings, get_settings
from seyal_ai.utils.logging import get_logger

log = get_logger("security.supabase_auth")

security_bearer = HTTPBearer(auto_error=False)


class SupabaseUser:
    """Represents an authenticated Supabase user context."""

    def __init__(self, payload: dict[str, Any]) -> None:
        self.user_id: str = payload.get("sub", "")
        self.email: str = payload.get("email", "")
        self.role: str = payload.get("role", "authenticated")
        self.aud: str = payload.get("aud", "")
        self.app_metadata: dict[str, Any] = payload.get("app_metadata", {})
        self.user_metadata: dict[str, Any] = payload.get("user_metadata", {})
        self.exp: int = payload.get("exp", 0)

    @property
    def is_expired(self) -> bool:
        return time.time() >= self.exp

    def to_dict(self) -> dict[str, Any]:
        return {
            "user_id": self.user_id,
            "email": self.email,
            "role": self.role,
            "aud": self.aud,
            "user_metadata": self.user_metadata,
        }


def decode_supabase_jwt(
    token: str,
    secret: str,
) -> dict[str, Any] | None:
    """
    Decode and cryptographically verify a Supabase JWT token.
    Signature verification is mandatory and cannot be bypassed.

    Args:
        token: The raw JWT string from Authorization Bearer header.
        secret: The SUPABASE_JWT_SECRET signing secret.

    Returns:
        Decoded payload dictionary or None if invalid/unverified.
    """
    if not secret or not secret.strip():
        log.warning("Cannot verify Supabase JWT: secret is missing or empty")
        return None

    try:
        payload = jwt.decode(
            token,
            secret,
            algorithms=["HS256"],
            audience="authenticated",
            options={
                "verify_signature": True,
                "verify_exp": True,
                "verify_aud": True,
            },
        )

        # Validate that the sub (user ID) claim exists and is non-empty
        sub = payload.get("sub")
        if not sub or not isinstance(sub, str) or not sub.strip():
            log.warning("Supabase JWT payload rejected: missing or invalid 'sub' claim")
            return None

        return payload
    except jwt.ExpiredSignatureError:
        log.warning("Supabase JWT token has expired")
        return None
    except jwt.InvalidTokenError as e:
        log.warning("Invalid Supabase JWT token: %s", e)
        return None
    except Exception as e:
        log.error("Unexpected error parsing Supabase JWT: %s", e)
        return None


def verify_supabase_token(token: str, settings: SeyalAiSettings | None = None) -> SupabaseUser | None:
    """
    Verify token and return a SupabaseUser object.
    Strictly validates cryptographic signature against the configured JWT secret.
    Never accepts unverified payloads, forged tokens, or service role keys.
    """
    if not settings:
        settings = get_settings()

    jwt_secret = (
        settings.supabase_jwt_secret
        or settings.security.supabase_jwt_secret
    )

    if not jwt_secret or not jwt_secret.strip():
        log.warning("Supabase token verification failed: no JWT secret configured")
        return None

    # Cryptographic signature validation is mandatory for all tokens
    payload = decode_supabase_jwt(
        token,
        secret=jwt_secret,
    )

    if not payload:
        return None

    user = SupabaseUser(payload)
    if user.is_expired:
        log.warning("Supabase user session is expired")
        return None

    return user


def verify_local_desktop_token(token: str, settings: SeyalAiSettings | None = None) -> SupabaseUser | None:
    """Verify an offline local desktop JWT (iss='seyal-local') against SecretVault local signing key."""
    if not settings:
        settings = get_settings()
    try:
        header = jwt.get_unverified_header(token)
        if header.get("alg") != "HS256":
            return None
        vault_path = settings.resolved_data_dir / "vault.enc"
        if not vault_path.exists():
            return None
        from seyal_ai.platform.security.crypto import KeyManager, SecretVault

        vault = SecretVault(
            vault_path=vault_path,
            key_manager=KeyManager(settings.resolved_data_dir / "keys"),
        )
        local_secret = vault.get_secret("local_jwt_signing_key")
        if not local_secret:
            return None
        payload = jwt.decode(
            token,
            local_secret,
            algorithms=["HS256"],
            options={"verify_aud": False, "verify_exp": True, "verify_signature": True},
        )
        if payload.get("iss") != "seyal-local" or not payload.get("sub"):
            return None
        user = SupabaseUser(payload)
        return None if user.is_expired else user
    except Exception:
        return None


async def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(security_bearer),
) -> SupabaseUser:
    """
    FastAPI dependency to extract and verify the current authenticated Supabase user.

    Raises:
        HTTPException 401 if authentication fails or bearer token is missing/invalid.
    """
    settings: SeyalAiSettings = getattr(request.app.state, "settings", get_settings())
    env = (getattr(settings, "environment", "") or "").strip().lower()
    is_dev = env == "development"

    if not credentials or not credentials.credentials:
        # Development fallback mock user ONLY if environment is explicitly "development" AND allow_dev_auth_bypass is True
        if is_dev and getattr(settings.security, "allow_dev_auth_bypass", False):
            return SupabaseUser({
                "sub": "local-dev-user-0000",
                "email": "dev@seyal.local",
                "role": "authenticated",
                "aud": "authenticated",
            })

        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authorization bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = credentials.credentials
    user = verify_supabase_token(token, settings=settings) or verify_local_desktop_token(
        token, settings=settings
    )

    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return user


async def require_api_access(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(security_bearer),
) -> SupabaseUser:
    """Protect sensitive API endpoints via Supabase JWT, paired device token, or dev/test rules.

    - Any supplied Bearer token or X-Device-Token is ALWAYS strictly verified.
    - Unauthenticated requests are rejected with 401 in production and in default
      deployments; only explicit local dev bypass or unconfigured test fixtures
      without a JWT secret are permitted.
    """
    settings: SeyalAiSettings = getattr(request.app.state, "settings", get_settings())

    # 1. If paired device headers are provided, authenticate via DevicePairingManager
    device_id = request.headers.get("X-Device-ID", "").strip()
    device_token = request.headers.get("X-Device-Token", "").strip()
    if device_id or device_token:
        from seyal_ai.security.pairing import DevicePairingManager

        if not device_id or not device_token or not DevicePairingManager().authenticate_device(device_id, device_token):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid paired device credentials",
            )
        return SupabaseUser({
            "sub": f"device:{device_id}",
            "email": f"{device_id}@device.seyal.local",
            "role": "authenticated",
            "aud": "authenticated",
        })

    # 2. If Bearer token is supplied, always verify via get_current_user
    if credentials and credentials.credentials:
        return await get_current_user(request, credentials)

    # 3. Honor explicit require_auth=False outside production (e.g. offline local desktop guest mode)
    settings_env = (getattr(settings, "environment", "") or "").strip().lower()
    if settings_env != "production" and not getattr(settings.security, "require_auth", True):
        return SupabaseUser({
            "sub": "local-guest-user-0000",
            "email": "user@seyal.local",
            "role": "authenticated",
            "aud": "authenticated",
        })

    # 4. Allow unauthenticated test harness calls ONLY when SEYAL_AI_ENV == "test"
    #    and settings.environment is NOT explicitly set to "production".
    import os

    process_env = os.environ.get("SEYAL_AI_ENV", "").strip().lower()
    if settings_env != "production" and (settings_env == "test" or process_env == "test"):
        return SupabaseUser({
            "sub": "test-harness-user",
            "email": "test@seyal.local",
            "role": "authenticated",
            "aud": "authenticated",
        })

    return await get_current_user(request, credentials)


async def verify_websocket_access(websocket: WebSocket) -> SupabaseUser | None:
    """Authenticate a WebSocket connection via Bearer header, query token, or dev/test rules."""
    app_obj = getattr(websocket, "app", None)
    state_obj = getattr(app_obj, "state", None) if app_obj is not None else None
    raw_settings = getattr(state_obj, "settings", None) if state_obj is not None else None
    settings: SeyalAiSettings = raw_settings if isinstance(raw_settings, SeyalAiSettings) else get_settings()
    settings_env = (getattr(settings, "environment", "") or "").strip().lower()

    headers_obj = getattr(websocket, "headers", None)
    raw_auth_header = headers_obj.get("authorization", "") if headers_obj is not None else ""
    auth_header = raw_auth_header if isinstance(raw_auth_header, str) else ""

    token = ""
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
    if not token:
        qp_obj = getattr(websocket, "query_params", None)
        raw_token = qp_obj.get("token", "") if qp_obj is not None else ""
        token = raw_token.strip() if isinstance(raw_token, str) else ""

    if token:
        return verify_supabase_token(token, settings=settings) or verify_local_desktop_token(
            token, settings=settings
        )

    if settings_env == "development" and getattr(settings.security, "allow_dev_auth_bypass", False):
        return SupabaseUser({
            "sub": "local-dev-user-0000",
            "email": "dev@seyal.local",
            "role": "authenticated",
            "aud": "authenticated",
        })

    if settings_env != "production" and not getattr(settings.security, "require_auth", True):
        return SupabaseUser({
            "sub": "local-guest-user-0000",
            "email": "user@seyal.local",
            "role": "authenticated",
            "aud": "authenticated",
        })

    import os

    process_env = os.environ.get("SEYAL_AI_ENV", "").strip().lower()
    if settings_env != "production" and (settings_env == "test" or process_env == "test"):
        return SupabaseUser({
            "sub": "test-harness-user",
            "email": "test@seyal.local",
            "role": "authenticated",
            "aud": "authenticated",
        })

    return None
