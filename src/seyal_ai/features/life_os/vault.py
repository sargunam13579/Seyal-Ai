from __future__ import annotations

import base64
import os
import secrets
from functools import lru_cache

from seyal_ai.features.life_os.models import VaultRecord
from seyal_ai.utils.logging import get_logger

log = get_logger("life_os.vault")


@lru_cache(maxsize=1)
def _default_master_key() -> str:
    """Use configured key material, with a process-local fallback for local use."""
    return os.environ.get("SEYAL_VAULT_MASTER_KEY") or secrets.token_urlsafe(32)


def _derive_key(master_key: str, salt: bytes) -> bytes:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

    return PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=100_000).derive(
        master_key.encode("utf-8")
    )


def encrypt_record(record: VaultRecord, master_key: str | None = None) -> str:
    """Encrypt a vault record with AES-256-GCM and return a base64 envelope."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    key_material = master_key or _default_master_key()
    salt = os.urandom(16)
    nonce = os.urandom(12)
    plaintext = record.model_dump_json().encode("utf-8")
    ciphertext = AESGCM(_derive_key(key_material, salt)).encrypt(nonce, plaintext, None)
    return base64.b64encode(salt + nonce + ciphertext).decode("ascii")


def decrypt_record(encrypted_data: str, master_key: str | None = None) -> VaultRecord:
    """Authenticate and decrypt a record produced by :func:`encrypt_record`."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    payload = base64.b64decode(encrypted_data, validate=True)
    if len(payload) < 28:
        raise ValueError("Invalid encrypted vault record")
    salt, nonce, ciphertext = payload[:16], payload[16:28], payload[28:]
    key_material = master_key or _default_master_key()
    plaintext = AESGCM(_derive_key(key_material, salt)).decrypt(nonce, ciphertext, None)
    return VaultRecord.model_validate_json(plaintext)
