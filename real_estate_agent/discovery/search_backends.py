"""Pluggable web-search interface for source discovery.

Default backend hits DuckDuckGo's HTML endpoint (no API key required —
appropriate for a solo local agent). Swap in a paid provider (Bing/SerpAPI)
later by implementing the same SearchBackend interface and pointing
config.yaml's `discovery.search_backend` at it.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from urllib.parse import urlencode

import httpx
from bs4 import BeautifulSoup


@dataclass
class SearchResult:
    title: str
    url: str
    snippet: str = ""


class SearchBackend(ABC):
    @abstractmethod
    async def search(self, query: str, max_results: int = 10) -> list[SearchResult]:
        ...


class DuckDuckGoHTMLBackend(SearchBackend):
    """Scrapes DuckDuckGo's no-JS HTML results page. No API key, low volume
    (discovery runs weekly, a handful of queries), so this stays well within
    what a plain, well-spaced httpx request can do without needing a browser."""

    ENDPOINT = "https://html.duckduckgo.com/html/"

    async def search(self, query: str, max_results: int = 10) -> list[SearchResult]:
        params = {"q": query}
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
            )
        }
        async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
            resp = await client.get(f"{self.ENDPOINT}?{urlencode(params)}", headers=headers)
        if resp.status_code != 200:
            return []
        soup = BeautifulSoup(resp.text, "lxml")
        results = []
        for link in soup.select("a.result__a")[:max_results]:
            href = link.get("href", "")
            title = link.get_text(strip=True)
            if not href:
                continue
            snippet_el = link.find_parent("div", class_="result")
            snippet = ""
            if snippet_el:
                snippet_tag = snippet_el.select_one(".result__snippet")
                snippet = snippet_tag.get_text(strip=True) if snippet_tag else ""
            results.append(SearchResult(title=title, url=href, snippet=snippet))
        return results


def get_backend(name: str) -> SearchBackend:
    backends = {
        "duckduckgo_html": DuckDuckGoHTMLBackend,
    }
    backend_cls = backends.get(name, DuckDuckGoHTMLBackend)
    return backend_cls()
