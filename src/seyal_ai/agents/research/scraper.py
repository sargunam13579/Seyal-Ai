"""Seyal AI — Autonomous Research Agent: SSRF-guarded scraper & rate limiter."""

from __future__ import annotations

import asyncio
import html
import random
import re
import time
from typing import Any

import httpx

from seyal_ai.agents.browser.ssrf import SSRFGuard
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


def extract_clean_text(raw_html: str, max_chars: int = 8000) -> str:
    """Strip HTML tags/scripts/styles and normalize readable text."""
    cleaned = re.sub(r"(?is)<(script|style|noscript).*?>.*?</\1>", " ", raw_html)
    cleaned = re.sub(r"(?s)<[^>]+>", " ", cleaned)
    cleaned = html.unescape(cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:max_chars]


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
            jitter = random.random() * 0.5
            sleep = base + jitter
            return sleep, True
        return 0.0, False


async def fetch_and_extract(
    url: str,
    limiter: RateLimiter | None = None,
    timeout_seconds: float = 10.0,
) -> dict[str, Any]:
    """Fetch an HTTP/HTTPS URL safely (SSRF-guarded) and extract readable text."""
    if _is_blocked_host(url):
        raise ValueError(f"Blocked unsafe host in URL: {url}")

    from urllib.parse import urlparse

    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError(f"Unsupported or invalid URL: {url}")

    SSRFGuard.resolve_and_verify(parsed.hostname, port=parsed.port or (443 if parsed.scheme == "https" else 80))

    if limiter is not None:
        await limiter.acquire()

    async with httpx.AsyncClient(timeout=timeout_seconds, follow_redirects=False) as client:
        resp = await client.get(url, headers={"User-Agent": "Seyal-AI-Research/1.0"})
        resp.raise_for_status()
        text = extract_clean_text(resp.text)
        return {"url": url, "status_code": resp.status_code, "text": text}
