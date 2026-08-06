"""Yad2 (yad2.co.il) real-estate rental scraper.

Yad2 is a Next.js app: the page mostly hydrates from a
`<script id="__NEXT_DATA__">` JSON blob rather than server-rendered listing
markup, so that's the primary extraction path (see parsing_utils). A regex/
HTML-heuristic fallback covers the case where that blob is absent, renamed,
or reshaped.

NOTE ON URL PARAMETERS: Yad2's query-param names for city/area filtering are
not something this sandbox can verify against the live site. `search_urls()`
builds URLs from generic, well-established params (`rooms`, `price`) and
deliberately does NOT try to hard-filter by city server-side — every parsed
listing is still run through core.criteria.evaluate() client-side, which is
the actual town/price/rooms/layout filter. On first real run, open
data/reports/latest.html and, if Pardes Hanna/Harish results look thin,
visit yad2.co.il manually, run the same search, and copy the resulting
`city`/`area` query params into config.yaml's `sources.yad2.extra_params` —
search_urls() merges those in automatically.
"""
from __future__ import annotations

from urllib.parse import urlencode

from bs4 import BeautifulSoup

from core.models import CriteriaState, Listing
from scrapers.base import BaseScraper
from scrapers.parsing_utils import (
    extract_price, extract_rooms, extract_sqm, find_next_data_json,
    iter_listing_like_dicts,
)

BASE_URL = "https://www.yad2.co.il/realestate/rent"


class Yad2Scraper(BaseScraper):
    source_kind = "site"

    def search_urls(self, criteria: CriteriaState) -> list[str]:
        extra_params = self.config.get("sources", {}).get("yad2", {}).get("extra_params", {})
        params = {
            "rooms": f"{criteria.rooms_min:g}-{criteria.rooms_max:g}",
            "price": f"{criteria.price_min}-{criteria.price_max}",
            **extra_params,
        }
        return [f"{BASE_URL}?{urlencode(params)}"]

    def parse_listings(self, html: str, page_url: str) -> list[Listing]:
        listings = self._parse_from_next_data(html, page_url)
        if listings:
            return listings
        return self._parse_from_html_heuristic(html, page_url)

    def _parse_from_next_data(self, html: str, page_url: str) -> list[Listing]:
        data = find_next_data_json(html)
        if not data:
            return []
        out: list[Listing] = []
        seen_ids: set[str] = set()
        for item in iter_listing_like_dicts(data):
            try:
                listing = self._listing_from_dict(item, page_url)
            except Exception:
                continue
            if listing is None:
                continue
            key = listing.external_id or listing.url
            if key in seen_ids:
                continue
            seen_ids.add(key)
            out.append(listing)
        return out

    def _listing_from_dict(self, item: dict, page_url: str) -> Listing | None:
        lowered = {str(k).lower(): v for k, v in item.items()}
        price = lowered.get("price")
        if isinstance(price, dict):
            price = price.get("value") or price.get("text")
        if isinstance(price, str):
            price = extract_price(price)
        rooms = lowered.get("rooms") or lowered.get("roomscount") or lowered.get("room_num")
        try:
            rooms = float(rooms) if rooms is not None else None
        except (TypeError, ValueError):
            rooms = None
        if price is None or rooms is None:
            return None

        address = lowered.get("address")
        city = None
        if isinstance(address, dict):
            city = (address.get("city") or {}).get("text") if isinstance(address.get("city"), dict) else address.get("city")
        city = city or lowered.get("city") or lowered.get("cityname")

        external_id = str(lowered.get("id") or lowered.get("token") or lowered.get("adnumber") or "")
        token = lowered.get("token") or external_id
        url = f"https://www.yad2.co.il/realestate/item/{token}" if token else page_url

        floor = lowered.get("floor")
        if isinstance(floor, dict):
            floor = floor.get("text") or floor.get("value")

        title = lowered.get("title") or lowered.get("title1") or ""
        description = lowered.get("description") or lowered.get("text") or ""

        return Listing(
            source_id=self.source.id,
            url=url,
            external_id=external_id or None,
            title=str(title),
            price_ils=int(price) if price else None,
            rooms=rooms,
            floor=str(floor) if floor is not None else None,
            town=str(city) if city else None,
            sqm=extract_sqm(str(item)),
            description=str(description),
            raw=item if isinstance(item, dict) else {},
        )

    def _parse_from_html_heuristic(self, html: str, page_url: str) -> list[Listing]:
        """Fallback: scan repeated card-like blocks for price+rooms text patterns."""
        soup = BeautifulSoup(html, "lxml")
        out: list[Listing] = []
        candidates = soup.find_all(["div", "li", "article"])
        for i, block in enumerate(candidates):
            text = block.get_text(" ", strip=True)
            price = extract_price(text)
            rooms = extract_rooms(text)
            if price is None or rooms is None:
                continue
            link = block.find("a", href=True)
            url = link["href"] if link else page_url
            if url.startswith("/"):
                url = f"https://www.yad2.co.il{url}"
            out.append(Listing(
                source_id=self.source.id,
                url=url,
                external_id=f"heuristic-{i}",
                title=text[:120],
                price_ils=price,
                rooms=rooms,
                sqm=extract_sqm(text),
                description=text,
            ))
        return out
