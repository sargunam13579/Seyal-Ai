"""
Seyal AI Browser Controller — Playwright-backed Browser & Tab Management.

Provides high-performance browser lifecycle management:
- Starting/stopping Playwright Chromium/Edge instances
- Context and multi-tab lifecycle (open, close, switch, list)
- Auto-reconnection and headless/headed mode support
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import importlib.util
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from seyal_ai.utils.logging import get_logger

log = get_logger("browser.controller")


@dataclass
class TabInfo:
    """Metadata describing a browser tab/page."""

    index: int
    title: str
    url: str
    is_active: bool = False


class BrowserController:
    """Manages Playwright browser engine, browser contexts, and tab instances."""

    def __init__(self, headless: bool = True, browser_type: str = "chromium") -> None:
        self._headless = headless
        self._browser_type = browser_type
        self._playwright: Any = None
        self._browser: Any = None
        self._context: Any = None
        self._pages: list[Any] = []
        self._active_page_idx: int = 0
        self._launch_channel: str = "chromium"
        self._lock = asyncio.Lock()
        self._chromium_checked: bool = False
        self._chromium_installed: bool = False

    def _detect_chromium_binary(self) -> bool:
        """Check if Playwright Chromium binary exists on disk without spawning a sync loop."""
        if self._chromium_checked:
            return self._chromium_installed
        self._chromium_checked = True
        search_roots: list[Path] = []
        env_path = os.environ.get("PLAYWRIGHT_BROWSERS_PATH", "").strip()
        if env_path and env_path != "0":
            search_roots.append(Path(env_path))
        local_app = os.environ.get("LOCALAPPDATA", "").strip()
        if local_app:
            search_roots.append(Path(local_app) / "ms-playwright")
        search_roots.append(Path.home() / ".cache" / "ms-playwright")

        for root in search_roots:
            if not root.is_dir():
                continue
            for pattern in (
                "chromium-*/chrome-win*/chrome.exe",
                "chromium_headless_shell-*/chrome-*/chrome-headless-shell.exe",
                "chromium-*/chrome-linux/chrome",
            ):
                if any(root.glob(pattern)):
                    self._chromium_installed = True
                    return True
        self._chromium_installed = False
        return False

    def get_status(self) -> dict[str, Any]:
        """Return lightweight sync-safe Playwright browser status."""
        pw_available = importlib.util.find_spec("playwright") is not None
        active_url = ""
        active_title = ""
        if self.is_running and self._pages:
            idx = max(0, min(self._active_page_idx, len(self._pages) - 1))
            page = self._pages[idx]
            try:
                if not page.is_closed():
                    active_url = page.url or ""
            except Exception:
                pass
        return {
            "playwright_available": pw_available,
            "chromium_installed": self._detect_chromium_binary() if pw_available else False,
            "browser_running": self.is_running,
            "channel": self._launch_channel,
            "tabs_count": len(self._pages) if self.is_running else 0,
            "active_url": active_url,
            "active_title": active_title,
        }

    @property
    def is_running(self) -> bool:
        """Check if browser process is actively running."""
        return self._browser is not None and self._browser.is_connected()

    async def start(self) -> None:
        """Start Playwright browser engine and default page context."""
        async with self._lock:
            if self.is_running:
                return

            try:
                import importlib

                playwright_mod = importlib.import_module("playwright.async_api")
                async_playwright = playwright_mod.async_playwright

                self._playwright = await async_playwright().start()

                browser_launcher = getattr(
                    self._playwright, self._browser_type, self._playwright.chromium
                )
                launch_attempts: list[tuple[str, dict[str, Any]]] = [
                    (
                        "chromium",
                        {
                            "headless": self._headless,
                            "args": ["--no-sandbox", "--disable-setuid-sandbox"],
                        },
                    ),
                    ("msedge", {"channel": "msedge", "headless": self._headless}),
                    ("chrome", {"channel": "chrome", "headless": self._headless}),
                ]
                last_exc: Exception | None = None
                for channel_name, kwargs in launch_attempts:
                    try:
                        self._browser = await browser_launcher.launch(**kwargs)
                        self._launch_channel = channel_name
                        break
                    except Exception as launch_err:
                        last_exc = launch_err
                        log.debug("Browser launch via '%s' unavailable: %s", channel_name, launch_err)
                if self._browser is None:
                    raise last_exc or RuntimeError("Failed to launch any Chromium browser channel")

                self._context = await self._browser.new_context(
                    viewport={"width": 1280, "height": 800},
                    user_agent=(
                        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) "
                        "Chrome/124.0.0.0 Safari/537.36"
                    ),
                    accept_downloads=True,
                )

                page = await self._context.new_page()
                self._pages = [page]
                self._active_page_idx = 0
                log.info("Browser controller started successfully (%s)", self._browser_type)
            except Exception as e:
                log.warning("Could not launch Playwright browser: %s", e)
                # Ensure state is reset
                await self._cleanup()
                raise

    async def get_active_page(self) -> Any:
        """Get current active Playwright Page instance, starting browser if necessary."""
        if not self.is_running:
            await self.start()

        async with self._lock:
            # Prune any pages closed externally
            alive: list[Any] = []
            for p in self._pages:
                try:
                    if not p.is_closed():
                        alive.append(p)
                except Exception:
                    continue
            self._pages = alive

            if not self._pages:
                if self._context:
                    page = await self._context.new_page()
                    self._pages.append(page)
                    self._active_page_idx = 0
                else:
                    raise RuntimeError("Browser context not available")

            idx = max(0, min(self._active_page_idx, len(self._pages) - 1))
            self._active_page_idx = idx
            return self._pages[idx]

    async def capture_screenshot_base64(
        self, full_page: bool = False, quality: int = 72
    ) -> dict[str, Any]:
        """Capture a JPEG screenshot of the active Playwright page as base64."""
        page = await self.get_active_page()
        raw_bytes = await page.screenshot(type="jpeg", quality=quality, full_page=full_page)
        return {
            "image_base64": base64.b64encode(raw_bytes).decode("ascii"),
            "mime": "image/jpeg",
            "url": page.url or "about:blank",
            "title": await page.title() or "Page",
            "tabs_count": len(self._pages),
        }

    async def new_tab(self, url: str | None = None) -> TabInfo:
        """Open a new browser tab and optionally navigate to URL."""
        if not self.is_running:
            await self.start()

        async with self._lock:
            if not self._context:
                raise RuntimeError("Browser context is not initialized")

            page = await self._context.new_page()
            self._pages.append(page)
            self._active_page_idx = len(self._pages) - 1

        if url:
            try:
                await page.goto(url, wait_until="domcontentloaded", timeout=15000)
            except Exception as e:
                log.warning("Navigation to '%s' timed out or failed: %s", url, e)

        title = await page.title() or "New Tab"
        return TabInfo(
            index=self._active_page_idx,
            title=title,
            url=page.url or (url or "about:blank"),
            is_active=True,
        )

    async def close_tab(self, index: int | None = None) -> bool:
        """Close a specific tab or active tab."""
        if not self.is_running:
            return False

        async with self._lock:
            if not self._pages:
                return False

            target_idx = self._active_page_idx if index is None else index
            if target_idx < 0 or target_idx >= len(self._pages):
                return False

            page_to_close = self._pages.pop(target_idx)
            try:
                await page_to_close.close()
            except Exception as e:
                log.warning("Error closing page: %s", e)

            # Adjust active tab index
            if not self._pages:
                if self._context:
                    new_p = await self._context.new_page()
                    self._pages.append(new_p)
                    self._active_page_idx = 0
            else:
                self._active_page_idx = min(self._active_page_idx, len(self._pages) - 1)

            return True

    async def switch_tab(self, index: int) -> TabInfo:
        """Switch active tab to specified index."""
        if not self.is_running:
            await self.start()

        async with self._lock:
            if index < 0 or index >= len(self._pages):
                raise IndexError(f"Tab index {index} out of range (0-{len(self._pages) - 1})")

            self._active_page_idx = index
            page = self._pages[index]

        title = await page.title() or "Tab"
        return TabInfo(
            index=index,
            title=title,
            url=page.url,
            is_active=True,
        )

    async def list_tabs(self) -> list[TabInfo]:
        """List all open browser tabs and their URLs."""
        if not self.is_running:
            return []

        tabs: list[TabInfo] = []
        for i, page in enumerate(self._pages):
            try:
                t = await page.title() or "Untitled"
                u = page.url or "about:blank"
                tabs.append(
                    TabInfo(
                        index=i,
                        title=t,
                        url=u,
                        is_active=(i == self._active_page_idx),
                    )
                )
            except Exception:
                tabs.append(
                    TabInfo(
                        index=i, title="Tab", url="unknown", is_active=(i == self._active_page_idx)
                    )
                )

        return tabs

    async def _cleanup(self) -> None:
        """Internal resource teardown."""
        self._pages.clear()
        self._active_page_idx = 0
        if self._context:
            with contextlib.suppress(Exception):
                await self._context.close()
            self._context = None

        if self._browser:
            with contextlib.suppress(Exception):
                await self._browser.close()
            self._browser = None

        if self._playwright:
            with contextlib.suppress(Exception):
                await self._playwright.stop()
            self._playwright = None

    async def stop(self) -> None:
        """Stop and close all browser instances."""
        async with self._lock:
            await self._cleanup()
            log.info("Browser controller stopped.")
