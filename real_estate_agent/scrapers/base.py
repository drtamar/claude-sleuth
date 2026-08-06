"""Shared scraper interface.

Parsing (`parse_listings`) is a pure function of HTML text so it can be unit
tested against recorded fixtures without Playwright/network access. Fetching
(`fetch_listings`) is the async orchestration layer that drives the stealth
browser, human-like pacing, and block detection — it's only exercised on a
real device / with Playwright installed.
"""
from __future__ import annotations

import time
from abc import ABC, abstractmethod
from typing import Optional

from core.models import CriteriaState, Listing, SourceVisitResult, Source
from stealth.browser import StealthBrowserSession, detect_block_signals
from stealth.human_behavior import act_human, human_delay, sample_delay


class BaseScraper(ABC):
    """One instance per (source, run). Subclasses implement the site-specific bits."""

    source_kind: str = "site"

    def __init__(self, source: Source, config: dict):
        self.source = source
        self.config = config

    @abstractmethod
    def search_urls(self, criteria: CriteriaState) -> list[str]:
        """Search-result page URLs to visit for this source, given current criteria."""

    @abstractmethod
    def parse_listings(self, html: str, page_url: str) -> list[Listing]:
        """Pure HTML -> Listing parsing. No I/O. Must not raise on malformed HTML."""

    def session_key(self) -> str:
        return f"{self.source_kind}_{self.source.id}"

    async def fetch_listings(self, criteria: CriteriaState) -> SourceVisitResult:
        stealth_cfg = self.config.get("stealth", {})
        delay_range = tuple(stealth_cfg.get("delay_range_s", [8, 30]))
        max_pages = stealth_cfg.get("max_pages_per_source_per_run", 5)
        urls = self.search_urls(criteria)[:max_pages]

        listings: list[Listing] = []
        blocked = False
        error_message: Optional[str] = None
        start = time.monotonic()
        user_agent = None

        try:
            async with StealthBrowserSession(
                self.session_key(),
                locale=stealth_cfg.get("locale", "he-IL"),
                timezone_id=stealth_cfg.get("timezone_id", "Asia/Jerusalem"),
            ) as session:
                user_agent = session.user_agent
                for i, url in enumerate(urls):
                    if i > 0:
                        await human_delay(delay_range)
                    page = await session.new_page()
                    try:
                        response = await page.goto(url, wait_until="networkidle", timeout=30000)
                        await act_human(page)
                        html = await page.content()
                        status_code = response.status if response else None
                        if detect_block_signals(status_code, html):
                            blocked = True
                            break
                        listings.extend(self.parse_listings(html, url))
                    finally:
                        await page.close()
        except Exception as exc:  # network/timeout/browser errors — recorded, not raised
            error_message = str(exc)

        elapsed_ms = int((time.monotonic() - start) * 1000)
        status = "blocked" if blocked else ("error" if error_message else "success")
        return SourceVisitResult(
            source_id=self.source.id,
            status=status,
            listings=listings,
            response_time_ms=elapsed_ms,
            delay_used_s=sample_delay(delay_range),
            user_agent=user_agent,
            error_message=error_message,
        )
