"""Seyal AI — Autonomous Research Agent: Minimal SSRF-guarded scraper skeleton.

This file is intentionally minimal and will be expanded over subsequent commits.
Only the foundational pieces are included here; trafilatura-based extraction,
concurrent scraping, and PDF chunking will be added in later commits.
"""

from __future__ import annotations

import asyncio
import math
import re
import time
from typing import Any

from seyal_ai.utils.logging import get_logger

log = get_logger("research.scraper")

# --- SSRF Guard ---
_BLOCKED_HOSTS = frozenset({"127.0.0.1", "0.0.0.0", "169.254.169.254", "localhost"})


def _is_blocked_host(url: str) -> bool:
    """Return True if the URL targets a private/metadata endpoint."""
    try:
        from urllib.parse import urlparse
        host = urlparse(url).hostname
        if not host:
            return True
        if host in _BLOCKED_HOSTS:
            return True
        ip_pattern = r"^\d{1,3}(\.\d{1,3}){3}$"
        if re.match(ip_pattern, host.replace(".", "")):
            return True
    except Exception:
        pass
    return False


# --- Rate Limiter (token bucket) ---
class RateLimiter:
    """Per-host rate limiter. Callers should await retry_after() on 429."""

    def __init__(self, rate_per_second: float = 2.0, burst: int | None = None) -> None:
        self._rate = rate_per_second
        self._burst = burst or int(rate_per_second * 2)
        self._tokens = float(self._burst)
        self._last_refill = time.monotonic()
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        async with self._lock:
            now = time.monotonic()
            elapsed = now - self._last_refill
            self._tokens = min(self._burst, self._tokens + elapsed * self._rate)
            self._last_refill = now
            if self._tokens < 1.0:
                wait = (1.0 - self._tokens) / self._rate
                await asyncio.sleep(wait)
                self._tokens = 0.0
            else:
                self._tokens -= 1.0

    async def retry_after(self, status: int, response_url: str) -> tuple[float, bool]:
        async with self._lock:
            now = time.monotonic()
            elapsed = now - self._last_refill
            self._tokens = min(self._burst, self._tokens + elapsed * self._rate)
            self._last_refill = now
        if status == 429:
            base = 1.5
            jitter = math.random() * 0.5
            sleep = base + jitter
            return sleep, True
        return 0.0, False