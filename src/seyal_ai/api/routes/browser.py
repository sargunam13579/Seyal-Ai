"""
Seyal AI API — Browser Automation Endpoints.

Provides REST endpoints for:
- Opening browser and navigating URLs
- Web searches
- Element interaction (click, type, scroll, form fill)
- Tab management
- Downloading files and reading page content
"""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from seyal_ai.browser.controller import BrowserController
from seyal_ai.browser.downloader import BrowserDownloader
from seyal_ai.browser.interaction import BrowserInteraction
from seyal_ai.browser.navigator import BrowserNavigator
from seyal_ai.browser.page_reader import PageReader

router = APIRouter(prefix="/browser", tags=["Browser Automation"])

# Global shared instances
_browser_ctrl = BrowserController()
_navigator = BrowserNavigator(controller=_browser_ctrl)
_interaction = BrowserInteraction(controller=_browser_ctrl)
_downloader = BrowserDownloader(controller=_browser_ctrl)
_reader = PageReader(controller=_browser_ctrl)


class NavigateRequest(BaseModel):
    url: str


class SearchRequest(BaseModel):
    query: str
    engine: str = "duckduckgo"


class ClickRequest(BaseModel):
    target: str


class TypeRequest(BaseModel):
    text: str
    target: str | None = None
    press_enter: bool = False


class ScrollRequest(BaseModel):
    direction: str = "down"
    amount: int = 500


class TabActionRequest(BaseModel):
    action: str = Field(description="'list', 'new', 'switch', 'close'")
    index: int | None = None
    url: str | None = None


class DownloadRequest(BaseModel):
    target: str
    destination_folder: str = "Documents"
    filename: str | None = None


class FormFillRequest(BaseModel):
    fields: dict[str, str]


class SummarizePageRequest(BaseModel):
    question: str = ""
    max_words: int = Field(default=800, ge=100, le=5000)


def _get_permission_engine(request: Request) -> Any:
    from seyal_ai.security.permissions import get_permission_engine

    settings = getattr(request.app.state, "settings", None)
    perm_storage = settings.resolved_data_dir / "permissions.json" if settings is not None else None
    return get_permission_engine(storage_path=perm_storage)


def _enforce_browser_permission(request: Request, accessor: str = "Browser Studio") -> None:
    from seyal_ai.security.permissions import PermissionScope

    perm_engine = _get_permission_engine(request)
    status = perm_engine.get_scope_status(PermissionScope.BROWSER_AUTOMATION)
    if status is not None and (status.mode == "block" or not status.granted):
        raise HTTPException(
            status_code=403,
            detail="Browser Automation permission is blocked in Settings -> Permissions.",
        )
    perm_engine.record_access(PermissionScope.BROWSER_AUTOMATION, accessor=accessor)


@router.get("/status")
async def get_browser_status(request: Request) -> dict[str, Any]:
    """Return Playwright browser readiness, active session info, and permission state."""
    from seyal_ai.security.permissions import PermissionScope

    info = await asyncio.to_thread(_browser_ctrl.get_status)
    perm_engine = _get_permission_engine(request)
    perm_status = perm_engine.get_scope_status(PermissionScope.BROWSER_AUTOMATION)
    info["browser_permission"] = {
        "mode": perm_status.mode if perm_status is not None else "allow",
        "granted": bool(perm_status.granted) if perm_status is not None else True,
    }
    return info


@router.post("/navigate")
async def navigate(req: NavigateRequest, request: Request) -> dict[str, Any]:
    """Navigate active browser page to URL."""
    _enforce_browser_permission(request, accessor="Browser Navigate")
    res = await _navigator.navigate(req.url)
    return res


@router.post("/search")
async def search(req: SearchRequest, request: Request) -> dict[str, Any]:
    """Search web using specified search engine."""
    _enforce_browser_permission(request, accessor="Browser Search")
    res = await _navigator.search(req.query, engine=req.engine)
    return res


@router.post("/back")
async def browser_back(request: Request) -> dict[str, Any]:
    """Navigate back in browser history."""
    _enforce_browser_permission(request, accessor="Browser Back")
    ok = await _navigator.go_back()
    return {"success": ok}


@router.post("/forward")
async def browser_forward(request: Request) -> dict[str, Any]:
    """Navigate forward in browser history."""
    _enforce_browser_permission(request, accessor="Browser Forward")
    ok = await _navigator.go_forward()
    return {"success": ok}


@router.post("/reload")
async def browser_reload(request: Request) -> dict[str, Any]:
    """Reload active browser page."""
    _enforce_browser_permission(request, accessor="Browser Reload")
    ok = await _navigator.reload()
    return {"success": ok}


@router.post("/close")
async def browser_close(request: Request) -> dict[str, Any]:
    """Close Playwright browser instance cleanly."""
    _enforce_browser_permission(request, accessor="Browser Close")
    await _browser_ctrl.stop()
    return {"status": "closed"}


@router.get("/screenshot")
async def browser_screenshot(
    request: Request,
    full_page: bool = Query(default=False),
) -> dict[str, Any]:
    """Capture a live JPEG screenshot of the active Playwright page."""
    _enforce_browser_permission(request, accessor="Browser Screenshot")
    try:
        return await _browser_ctrl.capture_screenshot_base64(full_page=full_page)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Screenshot failed: {exc}") from exc


@router.post("/click")
async def click_element(req: ClickRequest, request: Request) -> dict[str, Any]:
    """Click element on active page."""
    _enforce_browser_permission(request, accessor="Browser Click")
    success = await _interaction.click(req.target)
    if not success:
        raise HTTPException(status_code=400, detail=f"Could not click target '{req.target}'")
    return {"success": True, "target": req.target}


@router.post("/type")
async def type_element(req: TypeRequest, request: Request) -> dict[str, Any]:
    """Type text into element or focused control."""
    _enforce_browser_permission(request, accessor="Browser Type")
    success = await _interaction.type_text(
        target=req.target, text=req.text, press_enter=req.press_enter
    )
    if not success:
        raise HTTPException(status_code=400, detail=f"Could not type into target '{req.target}'")
    return {"success": True, "text_length": len(req.text)}


@router.post("/scroll")
async def scroll_page(req: ScrollRequest, request: Request) -> dict[str, Any]:
    """Scroll webpage."""
    _enforce_browser_permission(request, accessor="Browser Scroll")
    success = await _interaction.scroll(direction=req.direction, amount=req.amount)
    return {"success": success, "direction": req.direction, "amount": req.amount}


@router.get("/content")
async def read_page(
    request: Request,
    max_words: int = Query(default=600, ge=50, le=5000),
) -> dict[str, Any]:
    """Extract readable text content and links from active page."""
    _enforce_browser_permission(request, accessor="Browser Read")
    content = await _reader.read(max_length=max_words * 6)
    return {
        "title": content.title,
        "url": content.url,
        "total_words": content.total_words,
        "headings": content.headings,
        "text_content": content.text_content,
        "links_count": len(content.links),
    }


@router.post("/summarize")
async def summarize_page(req: SummarizePageRequest, request: Request) -> dict[str, Any]:
    """Read active page and summarize or answer a question via ModelRouter (with offline fallback)."""
    _enforce_browser_permission(request, accessor="Browser Summarize")
    content = await _reader.read(max_length=req.max_words * 6)
    brain = getattr(request.app.state, "brain", None)
    router_obj = getattr(brain, "_router", None) if brain is not None else None
    question = req.question.strip()
    summary = ""
    used_ai = False
    model_used = "offline_fallback"

    if router_obj is not None and content.text_content.strip():
        try:
            from seyal_ai.platform.llm.providers.base import LLMMessage, ModelTier

            task = (
                f"Answer this question about the webpage concisely in 1-3 sentences: {question}"
                if question
                else "Summarize this webpage concisely in 2-4 natural, voice-friendly sentences."
            )
            resp = await router_obj.generate(
                messages=[
                    LLMMessage(role="system", content="You are Seyal AI's Smart Browser assistant."),
                    LLMMessage(
                        role="user",
                        content=f"{task}\n\nTitle: {content.title}\nURL: {content.url}\n\n{content.text_content[:12000]}",
                    ),
                ],
                tier=ModelTier.FAST,
                temperature=0.3,
                max_tokens=400,
            )
            if resp and resp.content and resp.finish_reason != "error":
                summary = resp.content.strip()
                used_ai = True
                model_used = resp.model or "gemini"
        except Exception:
            pass

    if not summary:
        snippet = " ".join(content.text_content.split())[:420]
        summary = snippet or f"Loaded '{content.title}' ({content.url})."

    return {
        "title": content.title,
        "url": content.url,
        "summary": summary,
        "used_ai": used_ai,
        "model_used": model_used,
    }


@router.post("/tabs")
async def manage_tabs(req: TabActionRequest, request: Request) -> dict[str, Any]:
    """Manage browser tabs."""
    _enforce_browser_permission(request, accessor="Browser Tabs")
    act = req.action.lower()
    if act == "list":
        tabs = await _browser_ctrl.list_tabs()
        return {
            "tabs": [
                {"index": t.index, "title": t.title, "url": t.url, "active": t.is_active}
                for t in tabs
            ]
        }
    elif act == "new":
        tab = await _browser_ctrl.new_tab(url=req.url)
        return {"action": "new", "index": tab.index, "title": tab.title, "url": tab.url}
    elif act == "switch":
        if req.index is None:
            raise HTTPException(status_code=400, detail="Missing 'index' parameter")
        tab = await _browser_ctrl.switch_tab(req.index)
        return {"action": "switch", "index": tab.index, "title": tab.title, "url": tab.url}
    elif act == "close":
        closed = await _browser_ctrl.close_tab(req.index)
        return {"action": "close", "success": closed}
    raise HTTPException(status_code=400, detail=f"Invalid tab action '{req.action}'")


@router.post("/download")
async def download_file(req: DownloadRequest, request: Request) -> dict[str, Any]:
    """Download a file and save to target directory."""
    _enforce_browser_permission(request, accessor="Browser Download")
    res = await _downloader.download(
        url_or_click_target=req.target,
        destination_folder=req.destination_folder,
        filename=req.filename,
    )
    if not res.success:
        raise HTTPException(status_code=400, detail=res.error or "Download failed")
    return {
        "success": True,
        "file_path": res.file_path,
        "filename": res.filename,
        "size_bytes": res.file_size_bytes,
        "sha256": res.sha256_hash,
    }


@router.post("/form")
async def fill_form(req: FormFillRequest, request: Request) -> dict[str, Any]:
    """Fill multiple fields in a form."""
    _enforce_browser_permission(request, accessor="Browser Form")
    results = await _interaction.fill_form(req.fields)
    return {"results": results, "filled": sum(1 for v in results.values() if v)}
