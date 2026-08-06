"""Telegram channel/group scraper — uses the official Telegram API (Telethon),
not a web scrape. This reads recent messages from channels/groups the user is
already a member of, using a session created ONE TIME via
scripts/telegram_login_setup.py (API ID/hash from my.telegram.org + phone +
login code). Legitimate API use, not automation-evasion — Telegram's rate
limits are respected via the same inter-request delay config as the other
scrapers.

Overrides fetch_listings() entirely since Telethon, not Playwright, does the
fetching here — parse_listings()/search_urls() still exist (pure text
parsing) so message-parsing logic stays unit-testable, but the base class's
browser orchestration is bypassed.
"""
from __future__ import annotations

import os
import time
from pathlib import Path

from core.models import CriteriaState, Listing, SourceVisitResult
from scrapers.base import BaseScraper
from scrapers.parsing_utils import extract_price, extract_rooms, extract_sqm
from stealth.human_behavior import human_delay

try:
    from telethon import TelegramClient
    HAS_TELETHON = True
except ImportError:  # pragma: no cover
    HAS_TELETHON = False

BASE_DIR = Path(__file__).resolve().parent.parent
SESSION_PATH = BASE_DIR / "data" / "telegram_session"
MESSAGE_LOOKBACK = 100


class TelegramChannelScraper(BaseScraper):
    source_kind = "telegram_channel"

    def search_urls(self, criteria: CriteriaState) -> list[str]:
        return [self.source.url_or_handle]

    def parse_listings(self, html: str, page_url: str) -> list[Listing]:
        """`html` here is actually a single message's plain text — kept as the
        same method name as other scrapers for interface consistency."""
        text = html
        price = extract_price(text)
        rooms = extract_rooms(text)
        if price is None or rooms is None:
            return []
        return [Listing(
            source_id=self.source.id,
            url=page_url,
            title=text[:120],
            price_ils=price,
            rooms=rooms,
            sqm=extract_sqm(text),
            description=text,
        )]

    async def fetch_listings(self, criteria: CriteriaState) -> SourceVisitResult:
        if not HAS_TELETHON:
            return SourceVisitResult(
                source_id=self.source.id, status="error",
                error_message="telethon is not installed (pip install -r requirements.txt)",
            )
        api_id = os.environ.get("TELEGRAM_API_ID")
        api_hash = os.environ.get("TELEGRAM_API_HASH")
        if not api_id or not api_hash:
            return SourceVisitResult(
                source_id=self.source.id, status="error",
                error_message="TELEGRAM_API_ID/TELEGRAM_API_HASH not set — run scripts/telegram_login_setup.py",
            )
        if not SESSION_PATH.with_suffix(".session").exists():
            return SourceVisitResult(
                source_id=self.source.id, status="error",
                error_message="No Telegram session found — run scripts/telegram_login_setup.py once",
            )

        stealth_cfg = self.config.get("stealth", {})
        delay_range = tuple(stealth_cfg.get("delay_range_s", [8, 30]))
        start = time.monotonic()
        listings: list[Listing] = []
        error_message = None

        client = TelegramClient(str(SESSION_PATH), int(api_id), api_hash)
        try:
            await client.connect()
            if not await client.is_user_authorized():
                error_message = "Telegram session not authorized — re-run scripts/telegram_login_setup.py"
            else:
                channel = self.source.url_or_handle
                async for message in client.iter_messages(channel, limit=MESSAGE_LOOKBACK):
                    if not message.text:
                        continue
                    listings.extend(self.parse_listings(message.text, f"{channel}/{message.id}"))
                    await human_delay((delay_range[0] / 4, delay_range[1] / 4))
        except Exception as exc:  # rate limits, flood-wait, network errors
            error_message = str(exc)
        finally:
            await client.disconnect()

        elapsed_ms = int((time.monotonic() - start) * 1000)
        status = "error" if error_message else "success"
        return SourceVisitResult(
            source_id=self.source.id,
            status=status,
            listings=listings,
            response_time_ms=elapsed_ms,
            error_message=error_message,
        )
