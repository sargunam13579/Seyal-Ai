"""
Seyal AI — In-Cockpit Center Overlay Service.

Manages ephemeral floating panels projected directly inside the cockpit center
stage without navigating away from the 3D Holographic Face:
  - Live News headlines (Google News RSS, zero extra deps)
  - YouTube / Video player (privacy-enhanced embed or local/HTML5 URL)
  - Interactive Quiz cards (LLM-generated or fallback questions + score tracking)
  - Document / Code / Content review cards with severity-badged findings

Zero clutter when idle: active is None until a voice command or API triggers one.
"""

from __future__ import annotations

import datetime
import json
import re
import time
import urllib.parse
import uuid
import xml.etree.ElementTree as ET
from typing import Any

import httpx

from seyal_ai.utils.logging import get_logger

log = get_logger("services.hud_overlay")

_YT_ID_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?:youtube\.com/watch\?.*?v=|youtu\.be/|youtube\.com/embed/|youtube\.com/shorts/)([A-Za-z0-9_-]{11})"),
    re.compile(r"^[A-Za-z0-9_-]{11}$"),
)


def extract_youtube_id(url_or_text: str) -> str | None:
    """Extract an 11-character YouTube video ID from common URL forms."""
    raw = (url_or_text or "").strip()
    if not raw:
        return None
    for pat in _YT_ID_PATTERNS:
        m = pat.search(raw)
        if m:
            return m.group(1) if m.lastindex else m.group(0)
    return None


async def search_youtube_video_id(query: str) -> tuple[str | None, str]:
    """Search YouTube for a matching playable video ID with a strict 6s timeout."""
    cleaned = (query or "").strip()
    if not cleaned:
        return None, ""
    direct = extract_youtube_id(cleaned)
    if direct:
        return direct, cleaned

    encoded = urllib.parse.quote_plus(cleaned)
    url = f"https://www.youtube.com/results?search_query={encoded}"
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
        ),
        "Accept-Language": "en-US,en;q=0.9",
    }
    try:
        async with httpx.AsyncClient(timeout=6.0, follow_redirects=True) as client:
            resp = await client.get(url, headers=headers)
            if resp.status_code != 200:
                return None, cleaned
            html = resp.text
            match_id = re.search(r'"videoId":"([A-Za-z0-9_-]{11})"', html)
            if not match_id:
                return None, cleaned
            vid_id = match_id.group(1)
            match_title = re.search(
                rf'"videoId":"{re.escape(vid_id)}".{{0,500}}?"title":\{{"runs":\[\{{"text":"([^"]{{1,120}})"',
                html,
            )
            title = match_title.group(1) if match_title else cleaned
            return vid_id, title
    except Exception as exc:
        log.debug("YouTube search notice for '%s': %s", cleaned, exc)
        return None, cleaned


async def fetch_live_news(topic: str = "top world news", max_items: int = 6) -> list[dict[str, str]]:
    """Fetch real headlines from Google News RSS (zero extra packages)."""
    limit = max(1, min(12, int(max_items)))
    cleaned = (topic or "").strip()
    if not cleaned or cleaned.lower() in ("top news", "top world news", "latest news", "headlines", "news"):
        rss_url = "https://news.google.com/rss?hl=en-IN&gl=IN&ceid=IN:en"
    else:
        q = urllib.parse.quote_plus(cleaned)
        rss_url = f"https://news.google.com/rss/search?q={q}&hl=en-IN&gl=IN&ceid=IN:en"

    try:
        async with httpx.AsyncClient(timeout=6.0, follow_redirects=True) as client:
            resp = await client.get(rss_url, headers={"User-Agent": "Mozilla/5.0 SeyalAI/1.0"})
            if resp.status_code != 200:
                return []
            root = ET.fromstring(resp.text)
    except Exception as exc:
        log.debug("Google News RSS fetch notice for '%s': %s", cleaned, exc)
        return []

    items: list[dict[str, str]] = []
    for item in root.findall("./channel/item"):
        title_el = item.find("title")
        link_el = item.find("link")
        pub_el = item.find("pubDate")
        src_el = item.find("source")

        headline = (title_el.text or "").strip() if title_el is not None else ""
        url = (link_el.text or "").strip() if link_el is not None else ""
        source = (src_el.text or "").strip() if src_el is not None else ""
        published = (pub_el.text or "").strip() if pub_el is not None else ""

        if not headline:
            continue
        if not source and " - " in headline:
            parts = headline.rsplit(" - ", 1)
            headline, source = parts[0].strip(), parts[1].strip()
        # Trim RSS RFC822 date down cleanly
        if len(published) > 16:
            published = published[:16].strip()

        items.append({
            "headline": headline,
            "source": source or "Google News",
            "url": url,
            "published": published,
        })
        if len(items) >= limit:
            break
    return items


def _fallback_quiz_questions(topic: str, num_questions: int) -> list[dict[str, Any]]:
    t = (topic or "General Tech").strip()
    bank = [
        {
            "question": f"Which approach is best when learning {t} effectively?",
            "options": ["Hands-on mini projects", "Only memorizing terms", "Skipping fundamentals", "Never testing"],
            "answer": "Hands-on mini projects",
            "note": "Building small working pieces locks concepts in faster.",
        },
        {
            "question": f"What should you check first when debugging a {t} problem?",
            "options": ["Exact error message & logs", "Restarting everything blindly", "Deleting all files", "Ignoring warnings"],
            "answer": "Exact error message & logs",
            "note": "Reading the actual error pinpoints the root cause immediately.",
        },
        {
            "question": f"Why is modular design useful in {t}?",
            "options": ["Easier testing & updates", "Slower execution always", "Harder collaboration", "More duplication"],
            "answer": "Easier testing & updates",
            "note": "Clean small modules stay maintainable as a project grows.",
        },
        {
            "question": f"What keeps a {t} workflow reliable offline?",
            "options": ["Local fallbacks & caching", "Assuming zero latency", "Hardcoded secrets", "No timeouts"],
            "answer": "Local fallbacks & caching",
            "note": "Graceful fallbacks prevent hard failures when network drops.",
        },
    ]
    return bank[: max(1, min(len(bank), int(num_questions)))]


async def generate_quiz_questions(
    topic: str,
    num_questions: int = 4,
    router: Any | None = None,
) -> list[dict[str, Any]]:
    """Generate multiple-choice quiz questions using the active LLM router with offline fallback."""
    count = max(1, min(6, int(num_questions)))
    if router is None:
        return _fallback_quiz_questions(topic, count)
    try:
        from seyal_ai.llm.providers.base import LLMMessage, ModelTier

        prompt = (
            f"Create exactly {count} short multiple-choice quiz questions about '{topic}'. "
            "Return STRICT JSON array only (no markdown fences), each item having: "
            '{"question": str, "options": [4 short strings], "answer": exact string from options, "note": 1 short sentence}.'
        )
        res = await router.generate(
            messages=[LLMMessage(role="user", content=prompt)],
            tier=ModelTier.FAST,
            temperature=0.4,
        )
        raw = str(getattr(res, "content", "") or "").strip()
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.IGNORECASE | re.DOTALL).strip()
        parsed = json.loads(raw)
        if not isinstance(parsed, list):
            return _fallback_quiz_questions(topic, count)
        clean: list[dict[str, Any]] = []
        for q in parsed[:count]:
            if not isinstance(q, dict):
                continue
            qt = str(q.get("question") or "").strip()
            opts = [str(o).strip() for o in (q.get("options") or []) if str(o).strip()]
            ans = str(q.get("answer") or (opts[0] if opts else "")).strip()
            note = str(q.get("note") or "").strip()
            if qt and len(opts) >= 2:
                if ans not in opts:
                    ans = opts[0]
                clean.append({"question": qt, "options": opts[:4], "answer": ans, "note": note})
        return clean if clean else _fallback_quiz_questions(topic, count)
    except Exception as exc:
        log.debug("Quiz LLM generation fallback for '%s': %s", topic, exc)
        return _fallback_quiz_questions(topic, count)


class HudOverlayService:
    """In-memory state store for the active in-cockpit overlay panel."""

    def __init__(self) -> None:
        self._active: dict[str, Any] | None = None
        self._version: int = 0
        self._last_quiz_result: dict[str, Any] | None = None

    def _set_active(self, payload: dict[str, Any]) -> dict[str, Any]:
        self._version += 1
        payload["id"] = payload.get("id") or f"hud_{int(time.time())}_{uuid.uuid4().hex[:6]}"
        payload["version"] = self._version
        payload["created_at"] = time.time()
        payload["timestamp"] = datetime.datetime.now().strftime("%H:%M:%S")
        self._active = payload
        return self.get_state()

    def show_news(self, topic: str, items: list[dict[str, str]]) -> dict[str, Any]:
        return self._set_active({
            "kind": "news",
            "title": (topic or "Top World News").strip(),
            "items": list(items),
        })

    def show_video(
        self,
        title: str,
        video_url: str,
        youtube_id: str | None = None,
        query: str = "",
    ) -> dict[str, Any]:
        return self._set_active({
            "kind": "video",
            "title": (title or query or "Video Player").strip(),
            "video_url": video_url,
            "youtube_id": youtube_id,
            "query": query,
        })

    def show_quiz(self, topic: str, questions: list[dict[str, Any]]) -> dict[str, Any]:
        return self._set_active({
            "kind": "quiz",
            "title": (topic or "Quick Quiz").strip(),
            "questions": list(questions),
        })

    def show_content(
        self,
        title: str,
        body: str,
        subtitle: str = "",
        findings: list[dict[str, str]] | None = None,
    ) -> dict[str, Any]:
        return self._set_active({
            "kind": "content",
            "title": (title or "Review").strip(),
            "subtitle": subtitle.strip(),
            "body": body.strip(),
            "findings": list(findings or []),
        })

    def dismiss(self, overlay_id: str | None = None) -> dict[str, Any]:
        if overlay_id and self._active and self._active.get("id") != overlay_id:
            return self.get_state()
        if self._active is not None:
            self._active = None
            self._version += 1
        return self.get_state()

    def record_quiz_result(self, overlay_id: str, score: int, total: int) -> dict[str, Any]:
        result = {
            "overlay_id": overlay_id,
            "score": int(score),
            "total": int(total),
            "submitted_at": time.time(),
        }
        self._last_quiz_result = result
        return {"success": True, "result": result}

    def get_state(self) -> dict[str, Any]:
        return {
            "active": self._active,
            "version": self._version,
            "last_quiz_result": self._last_quiz_result,
        }


_hud_overlay_service: HudOverlayService | None = None


def get_hud_overlay_service() -> HudOverlayService:
    """Return the process-wide HudOverlayService singleton."""
    global _hud_overlay_service
    if _hud_overlay_service is None:
        _hud_overlay_service = HudOverlayService()
    return _hud_overlay_service
