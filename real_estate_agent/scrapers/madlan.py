"""Madlan (madlan.co.il) rental scraper.

Same caveat as yad2.py: exact URL/city-slug conventions can't be verified
live from this sandbox. `search_urls()` builds from `config.yaml`'s
`sources.madlan.city_slugs` (one search page per configured town slug,
defaulting to plain town names as a best-effort fallback) plus generic
rooms/price params; client-side filtering via core.criteria.evaluate() is
the real safety net regardless of how well the site-side filter works.
Parsing tries an embedded JSON blob first, then falls back to an HTML
price/rooms heuristic — see scrapers/parsing_utils.py.
"""
from __future__ import annotations

from urllib.parse import urlencode

from bs4 import BeautifulSoup

from core.models import CriteriaState, Listing
from scrapers.base import BaseScraper
from scrapers.parsing_utils import (
    extract_price, extract_rooms, extract_sqm, find_next_data_json, find_all_json_ld,
    iter_listing_like_dicts,
)

BASE_URL = "https://www.madlan.co.il/for-rent"
DEFAULT_SLUGS = ["פרדס-חנה-כרכור-ישראל", "חריש-ישראל"]


class MadlanScraper(BaseScraper):
    source_kind = "site"

    def search_urls(self, criteria: CriteriaState) -> list[str]:
        madlan_cfg = self.config.get("sources", {}).get("madlan", {})
        slugs = madlan_cfg.get("city_slugs") or DEFAULT_SLUGS
        extra_params = madlan_cfg.get("extra_params", {})
        params = {
            "rooms": f"{criteria.rooms_min:g}-{criteria.rooms_max:g}",
            "price": f"{criteria.price_min}-{criteria.price_max}",
            **extra_params,
        }
        query = urlencode(params)
        return [f"{BASE_URL}/{slug}?{query}" for slug in slugs]

    def parse_listings(self, html: str, page_url: str) -> list[Listing]:
        listings = self._parse_from_json(html, page_url)
        if listings:
            return listings
        return self._parse_from_html_heuristic(html, page_url)

    def _parse_from_json(self, html: str, page_url: str) -> list[Listing]:
        blobs: list[dict] = []
        next_data = find_next_data_json(html)
        if next_data:
            blobs.append(next_data)
        blobs.extend(find_all_json_ld(html))

        out: list[Listing] = []
        seen: set[str] = set()
        for blob in blobs:
            for item in iter_listing_like_dicts(blob):
                listing = self._listing_from_dict(item, page_url)
                if listing is None:
                    continue
                key = listing.external_id or listing.url
                if key in seen:
                    continue
                seen.add(key)
                out.append(listing)
        return out

    def _listing_from_dict(self, item: dict, page_url: str) -> Listing | None:
        lowered = {str(k).lower(): v for k, v in item.items()}
        price = lowered.get("price")
        if isinstance(price, str):
            price = extract_price(price)
        rooms = lowered.get("rooms") or lowered.get("roomscount")
        try:
            rooms = float(rooms) if rooms is not None else None
        except (TypeError, ValueError):
            rooms = None
        if price is None or rooms is None:
            return None

        city = lowered.get("city") or lowered.get("cityname") or lowered.get("address")
        if isinstance(city, dict):
            city = city.get("city") or city.get("text")

        external_id = str(lowered.get("id") or lowered.get("listingid") or "") or None
        url = lowered.get("url") or lowered.get("link") or page_url
        if isinstance(url, str) and url.startswith("/"):
            url = f"https://www.madlan.co.il{url}"

        return Listing(
            source_id=self.source.id,
            url=str(url),
            external_id=external_id,
            title=str(lowered.get("title") or ""),
            price_ils=int(price) if price else None,
            rooms=rooms,
            floor=str(lowered.get("floor")) if lowered.get("floor") is not None else None,
            town=str(city) if city else None,
            sqm=extract_sqm(str(item)),
            description=str(lowered.get("description") or ""),
            raw=item if isinstance(item, dict) else {},
        )

    def _parse_from_html_heuristic(self, html: str, page_url: str) -> list[Listing]:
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
            if url.startswith("/"):
                url = f"https://www.madlan.co.il{url}"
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
