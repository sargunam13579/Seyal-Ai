"""
End-to-end tests for Module 4 — Smart Browser & Web Research Agent.

Verifies:
- Real Playwright Chromium navigation, live DOM non-mutation in PageReader.read(),
  live JS click interaction, JPEG screenshot capture, and multi-tab lifecycle
  against a local HTTP test server (zero internet flakiness).
- Real ResearchSearcher DuckDuckGo HTML parsing (including uddg= URL unwrapping)
  and concurrent BeautifulSoup article scraping against local HTTP test server.
- FastAPI /api/browser/* and /api/research/* routes, JSON + query param support,
  history list/delete, and PermissionScope.BROWSER_AUTOMATION 403 block.
- DeepWebResearchTool registration in get_laptop_tools().
"""

from __future__ import annotations

import base64
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from seyal_ai.agents.research.searcher import ResearchSearcher
from seyal_ai.api.routes import browser as browser_routes
from seyal_ai.api.routes import research as research_routes
from seyal_ai.browser.controller import BrowserController
from seyal_ai.browser.interaction import BrowserInteraction
from seyal_ai.browser.navigator import BrowserNavigator
from seyal_ai.browser.page_reader import PageReader
from seyal_ai.security.permissions import PermissionScope, get_permission_engine
from seyal_ai.tools.system import get_laptop_tools


class _LocalTestServer:
    """In-process HTTP server serving an interactive page, article, and mock DDG HTML."""

    def __init__(self) -> None:
        self.base_url = ""
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def __enter__(self) -> _LocalTestServer:
        parent = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt: str, *args: object) -> None:
                return

            def do_GET(self) -> None:
                if self.path.startswith("/article"):
                    html = (
                        "<html><head><title>Seyal Article</title></head>"
                        "<body><nav>Nav Noise</nav><main><h1>Edge AI Guide</h1>"
                        "<p>Seyal AI runs fast local ONNX models on Windows laptops.</p>"
                        "</main><footer>Footer Noise</footer></body></html>"
                    )
                else:
                    html = (
                        "<html><head><title>Seyal Test Page</title></head>"
                        "<body>"
                        "<nav id='top-nav'><a href='/article'>Read Article</a></nav>"
                        "<h1>Welcome Seyal</h1>"
                        "<p>Interactive Playwright verification page.</p>"
                        "<button id='btn' onclick=\"document.getElementById('cnt').innerText='Clicks: 1'\">Click Me</button>"
                        "<div id='cnt'>Clicks: 0</div>"
                        f"<a href='{parent.base_url}/article'>Guide Link</a>"
                        "</body></html>"
                    )
                self._send(html)

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                _ = self.rfile.read(length)
                target = urllib.parse.quote(f"{parent.base_url}/article", safe="")
                ddg_html = (
                    "<html><body>"
                    "<div class='result'>"
                    f"<a class='result__a' href='//duckduckgo.com/l/?uddg={target}'>Seyal Edge AI Guide</a>"
                    "<a class='result__snippet'>Fast local Windows AI assistant.</a>"
                    "</div></body></html>"
                )
                self._send(ddg_html)

            def _send(self, body: str) -> None:
                raw = body.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        port = self._server.server_address[1]
        self.base_url = f"http://127.0.0.1:{port}"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *args: object) -> None:
        if self._server:
            self._server.shutdown()
            self._server.server_close()


@pytest.mark.asyncio
async def test_real_playwright_browser_e2e() -> None:
    ctrl = BrowserController(headless=True)
    nav = BrowserNavigator(controller=ctrl)
    reader = PageReader(controller=ctrl)
    inter = BrowserInteraction(controller=ctrl)

    try:
        with _LocalTestServer() as srv:
            res = await nav.navigate(srv.base_url)
            assert res["status_code"] == 200
            assert "Seyal Test Page" in res["title"]

            # PageReader must extract content WITHOUT removing live <nav> element!
            content = await reader.read()
            assert "Welcome Seyal" in content.headings
            assert "Interactive Playwright verification page." in content.text_content
            page = await ctrl.get_active_page()
            nav_exists = await page.evaluate("() => Boolean(document.getElementById('top-nav'))")
            assert nav_exists is True

            # Real JS click interaction
            clicked = await inter.click("Click Me")
            assert clicked is True
            cnt_text = await page.evaluate("() => document.getElementById('cnt').innerText")
            assert cnt_text == "Clicks: 1"

            # Real JPEG screenshot capture
            shot = await ctrl.capture_screenshot_base64()
            raw_jpg = base64.b64decode(shot["image_base64"])
            assert raw_jpg.startswith(b"\xff\xd8")
            assert shot["mime"] == "image/jpeg"

            # Multi-tab lifecycle
            tab2 = await ctrl.new_tab(f"{srv.base_url}/article")
            assert "Seyal Article" in tab2.title
            tabs = await ctrl.list_tabs()
            assert len(tabs) == 2
            switched = await ctrl.switch_tab(0)
            assert switched.index == 0
            closed = await ctrl.close_tab(1)
            assert closed is True
            assert len(await ctrl.list_tabs()) == 1
    finally:
        await ctrl.stop()


@pytest.mark.asyncio
async def test_real_research_searcher_ddg_html_and_scraping() -> None:
    with _LocalTestServer() as srv:
        searcher = ResearchSearcher(ddg_search_url=f"{srv.base_url}/search")
        sources = await searcher.search_and_extract(["Seyal Edge AI"])
        assert len(sources) == 1
        src = sources[0]
        assert src["title"] == "Seyal Edge AI Guide"
        assert src["url"] == f"{srv.base_url}/article"
        assert "local ONNX models" in src["excerpt"]
        assert "Nav Noise" not in src["excerpt"]
        assert "Footer Noise" not in src["excerpt"]


def test_browser_and_research_api_routes_and_permissions(tmp_path: Path) -> None:
    app = FastAPI()
    settings = MagicMock()
    settings.resolved_data_dir = tmp_path
    app.state.settings = settings
    app.include_router(browser_routes.router, prefix="/api")
    app.include_router(research_routes.router)

    perm_engine = get_permission_engine(storage_path=tmp_path / "permissions.json")
    perm_engine.set_mode(PermissionScope.BROWSER_AUTOMATION, "block")

    with TestClient(app) as client:
        st = client.get("/api/browser/status")
        assert st.status_code == 200
        data = st.json()
        assert data["playwright_available"] is True
        assert data["chromium_installed"] is True
        assert data["browser_permission"]["granted"] is False

        # Blocked permission -> 403
        nav_blocked = client.post("/api/browser/navigate", json={"url": "https://example.com"})
        assert nav_blocked.status_code == 403

        # Research history & delete roundtrip
        fake_store: dict[str, dict[str, object]] = {
            "res_123": {
                "status": "completed",
                "topic": "Test Topic",
                "result": {"sources_count": 2, "report_markdown": "# OK"},
                "completed_at": 100.0,
            }
        }
        with patch.object(research_routes, "_task_store", fake_store), patch.object(
            research_routes, "_save_research_tasks"
        ):
            hist = client.get("/api/research/history")
            assert hist.status_code == 200
            assert hist.json()[0]["task_id"] == "res_123"

            deleted = client.delete("/api/research/history/res_123")
            assert deleted.status_code == 200
            assert deleted.json()["status"] == "deleted"


def test_deep_web_research_tool_registered() -> None:
    names = {t.name for t in get_laptop_tools()}
    assert "deep_web_research" in names
