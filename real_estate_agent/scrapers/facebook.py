"""Facebook group scraper — reads posts from groups the user is already a
member of, using a persistent browser session the user logs into manually
ONE TIME via scripts/facebook_login_setup.py. This module never automates
login, 2FA, or any credential entry — it only reuses the saved
`storage_state` cookie/session file, same as a human reopening their browser.

`self.source.url_or_handle` is the group URL (e.g. https://www.facebook.com/groups/<id>).
Posts have no structured price/rooms fields, so parsing is a free-text
heuristic (same price/rooms patterns as the other scrapers) applied to each
post's text — this needs on-device validation since it can't be exercised
against real Facebook markup from this sandbox, and Facebook's DOM/anti-bot
posture changes often.
"""
from __future__ import annotations

from bs4 import BeautifulSoup

from core.models import CriteriaState, Listing
from scrapers.base import BaseScraper
from scrapers.parsing_utils import extract_price, extract_rooms, extract_sqm

LOGIN_WALL_MARKERS = ("log in to facebook", "log into facebook", "התחבר/י לפייסבוק", "כניסה לפייסבוק")


class FacebookGroupScraper(BaseScraper):
    source_kind = "facebook_group"

    def session_key(self) -> str:
        # Shared session across all groups: one logged-in account, one cookie jar.
        return "facebook"

    def search_urls(self, criteria: CriteriaState) -> list[str]:
        return [self.source.url_or_handle]

    def parse_listings(self, html: str, page_url: str) -> list[Listing]:
        lowered = html.lower()
        if any(marker in lowered for marker in LOGIN_WALL_MARKERS):
            # Session expired/missing — surfaced as a parse-time signal; the
            # visit itself is still recorded, but zero listings come back and
            # the report should prompt re-running facebook_login_setup.py.
            return []

        soup = BeautifulSoup(html, "lxml")
        out: list[Listing] = []
        posts = soup.find_all(attrs={"role": "article"}) or soup.find_all(["div", "article"])
        for i, post in enumerate(posts):
            text = post.get_text(" ", strip=True)
            price = extract_price(text)
            rooms = extract_rooms(text)
            if price is None or rooms is None:
                continue
            link = post.find("a", href=True)
            url = link["href"] if link else page_url
            out.append(Listing(
                source_id=self.source.id,
                url=url,
                external_id=f"fb-{self.source.id}-{i}",
                title=text[:120],
                price_ils=price,
                rooms=rooms,
                sqm=extract_sqm(text),
                description=text,
            ))
        return out
