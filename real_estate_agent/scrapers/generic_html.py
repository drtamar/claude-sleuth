"""Generic fetch+heuristic-parse used to trial newly discovered candidate sources
(discovery/trial.py) — we don't have a site-specific parser for an unknown
domain, so this just answers "does this page look like it has real-estate
listings on it" via the same price/rooms heuristic used as yad2/madlan's
fallback path.
"""
from __future__ import annotations

from bs4 import BeautifulSoup

from core.models import CriteriaState, Listing
from scrapers.base import BaseScraper
from scrapers.parsing_utils import extract_price, extract_rooms, extract_sqm


class GenericTrialScraper(BaseScraper):
    """`self.source.url_or_handle` is the single candidate URL to trial."""

    source_kind = "site"

    def search_urls(self, criteria: CriteriaState) -> list[str]:
        return [self.source.url_or_handle]

    def parse_listings(self, html: str, page_url: str) -> list[Listing]:
        soup = BeautifulSoup(html, "lxml")
        out: list[Listing] = []
        for i, block in enumerate(soup.find_all(["div", "li", "article"])):
            text = block.get_text(" ", strip=True)
            price = extract_price(text)
            rooms = extract_rooms(text)
            if price is None or rooms is None:
                continue
            link = block.find("a", href=True)
            url = link["href"] if link else page_url
            out.append(Listing(
                source_id=self.source.id,
                url=url,
                external_id=f"trial-{i}",
                title=text[:120],
                price_ils=price,
                rooms=rooms,
                sqm=extract_sqm(text),
                description=text,
            ))
        return out
