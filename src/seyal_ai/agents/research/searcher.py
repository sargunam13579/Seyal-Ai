"""Seyal AI — Autonomous Research Agent: Multi-Source Searcher & Scraper."""

from __future__ import annotations

import asyncio
import re
import urllib.parse
from typing import TYPE_CHECKING, Any

import httpx

from seyal_ai.utils.logging import get_logger

if TYPE_CHECKING:
    from seyal_ai.tools.browser.web_tools.navigation import WebSearchBrowserTool

log = get_logger("agents.research.searcher")

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/128.0.0.0 Safari/537.36"
)


def _unwrap_ddg_url(raw_href: str) -> str:
    """Resolve DuckDuckGo redirect URLs (uddg=...) back to their real destination URL."""
    href = (raw_href or "").strip()
    if href.startswith("//"):
        href = f"https:{href}"
    if "duckduckgo.com/l/" in href or "uddg=" in href:
        parsed = urllib.parse.urlparse(href)
        qs = urllib.parse.parse_qs(parsed.query)
        target = qs.get("uddg", [""])[0]
        if target:
            return urllib.parse.unquote(target)
    return href


def parse_ddg_results_html(html: str, max_results: int = 3) -> list[dict[str, str]]:
    """Parse DuckDuckGo HTML search results page into title/url/snippet items."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    results: list[dict[str, str]] = []
    for block in soup.select(".result"):
        link_el = block.select_one("a.result__a")
        if link_el is None:
            continue
        raw_href = str(link_el.get("href") or "")
        url = _unwrap_ddg_url(raw_href)
        if not url.startswith(("http://", "https://")):
            continue
        title = link_el.get_text(" ", strip=True)
        snip_el = block.select_one(".result__snippet")
        snippet = snip_el.get_text(" ", strip=True) if snip_el else ""
        results.append({"title": title or url, "url": url, "snippet": snippet})
        if len(results) >= max_results:
            break
    return results


def extract_readable_html_text(html: str, max_chars: int = 1500) -> str:
    """Strip scripts/styles/nav/footer and return clean readable body text."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    for tag in soup.select("script, style, noscript, nav, footer, header, aside, svg"):
        tag.decompose()
    text = soup.get_text(" ", strip=True)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:max_chars]


class ResearchSearcher:
    """Executes multi-query web searches and extracts readable content from top sources."""

    def __init__(
        self,
        search_tool: WebSearchBrowserTool | None = None,
        *,
        ddg_search_url: str = "https://html.duckduckgo.com/html/",
    ) -> None:
        self._custom_search_tool = search_tool
        self._ddg_search_url = ddg_search_url

    async def _search_duckduckgo_html(
        self, client: httpx.AsyncClient, query: str, max_results: int
    ) -> list[dict[str, str]]:
        resp = await client.post(
            self._ddg_search_url,
            data={"q": query},
            headers={"User-Agent": _USER_AGENT},
            timeout=10.0,
        )
        if resp.status_code != 200 or not resp.text:
            return []
        return parse_ddg_results_html(resp.text, max_results=max_results)

    async def _search_wikipedia_fallback(
        self, client: httpx.AsyncClient, query: str, max_results: int
    ) -> list[dict[str, str]]:
        url = (
            "https://en.wikipedia.org/w/api.php?action=opensearch&format=json"
            f"&limit={max(1, max_results)}&search={urllib.parse.quote_plus(query)}"
        )
        resp = await client.get(url, headers={"User-Agent": _USER_AGENT}, timeout=8.0)
        if resp.status_code != 200:
            return []
        payload = resp.json()
        if not isinstance(payload, list) or len(payload) < 4:
            return []
        titles, descs, urls = payload[1], payload[2], payload[3]
        out: list[dict[str, str]] = []
        for title, desc, link in zip(titles, descs, urls, strict=False):
            if not str(link).startswith("http"):
                continue
            snippet = str(desc or "").strip()
            if not snippet:
                try:
                    slug = urllib.parse.quote(str(title).replace(" ", "_"))
                    s_resp = await client.get(
                        f"https://en.wikipedia.org/api/rest_v1/page/summary/{slug}",
                        headers={"User-Agent": _USER_AGENT},
                        timeout=6.0,
                    )
                    if s_resp.status_code == 200:
                        snippet = str(s_resp.json().get("extract") or "").strip()[:400]
                except Exception:
                    pass
            out.append({"title": str(title), "url": str(link), "snippet": snippet})
        return out

    async def _fetch_page_excerpt(
        self, client: httpx.AsyncClient, url: str, max_chars: int = 1500
    ) -> str:
        try:
            resp = await client.get(
                url,
                headers={"User-Agent": _USER_AGENT},
                follow_redirects=True,
                timeout=8.0,
            )
            ctype = resp.headers.get("content-type", "").lower()
            if resp.status_code != 200 or ("html" not in ctype and "text/plain" not in ctype):
                return ""
            if "html" in ctype:
                return extract_readable_html_text(resp.text, max_chars=max_chars)
            return re.sub(r"\s+", " ", resp.text).strip()[:max_chars]
        except Exception as exc:
            log.debug("Page excerpt fetch skipped for %s: %s", url, exc)
            return ""

    async def search_and_extract(
        self,
        queries: list[str],
        max_results_per_query: int = 3,
        max_total_excerpts: int = 6,
    ) -> list[dict[str, Any]]:
        """Run multi-query web search, deduplicate URLs, and scrape readable page excerpts."""
        # Preserve compatibility when callers explicitly inject a mocked WebSearchBrowserTool
        if self._custom_search_tool is not None:
            sources: list[dict[str, Any]] = []
            seen_urls: set[str] = set()
            for query in queries:
                try:
                    res = await self._custom_search_tool.execute(query=query)
                    if res.success:
                        url = str(res.data.get("url") or f"https://duckduckgo.com/?q={query}")
                        title = str(res.data.get("title") or query)
                        if url not in seen_urls:
                            seen_urls.add(url)
                            sources.append(
                                {
                                    "title": title,
                                    "url": url,
                                    "snippet": res.output,
                                    "excerpt": res.output,
                                    "query": query,
                                }
                            )
                except Exception as exc:
                    log.warning("Custom search query '%s' failed: %s", query, exc)
            return sources

        gathered: list[dict[str, Any]] = []
        seen_urls = set()

        async with httpx.AsyncClient(follow_redirects=True) as client:
            for query in queries:
                clean_q = (query or "").strip()
                if not clean_q:
                    continue
                hits: list[dict[str, str]] = []
                try:
                    hits = await self._search_duckduckgo_html(client, clean_q, max_results_per_query)
                except Exception as exc:
                    log.debug("DuckDuckGo HTML search failed for '%s': %s", clean_q, exc)

                if not hits:
                    try:
                        hits = await self._search_wikipedia_fallback(
                            client, clean_q, max_results_per_query
                        )
                    except Exception as exc:
                        log.debug("Wikipedia fallback failed for '%s': %s", clean_q, exc)

                for hit in hits:
                    u = hit["url"]
                    if u in seen_urls:
                        continue
                    seen_urls.add(u)
                    gathered.append(
                        {
                            "title": hit["title"],
                            "url": u,
                            "snippet": hit["snippet"],
                            "excerpt": "",
                            "query": clean_q,
                        }
                    )

            # Concurrently scrape excerpts for the top unique URLs
            targets = gathered[:max_total_excerpts]
            if targets:
                excerpts = await asyncio.gather(
                    *(self._fetch_page_excerpt(client, item["url"]) for item in targets),
                    return_exceptions=True,
                )
                for item, exc_res in zip(targets, excerpts, strict=False):
                    if isinstance(exc_res, str) and exc_res:
                        item["excerpt"] = exc_res

        return gathered
