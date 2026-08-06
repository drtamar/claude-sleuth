#!/usr/bin/env python3
"""One-time Telegram login via the official API (Telethon). Prompts for your
API ID/hash (from https://my.telegram.org -> API development tools), phone
number, and the login code Telegram sends you, then saves an authorized
session to data/telegram_session.session so scrapers/telegram.py can read
channels/groups on every cron run without logging in again.

Usage:
    python3 scripts/telegram_login_setup.py
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    from telethon import TelegramClient
    HAS_TELETHON = True
except ImportError:
    HAS_TELETHON = False

from scrapers.telegram import SESSION_PATH  # noqa: E402


async def main() -> None:
    if not HAS_TELETHON:
        print("telethon is not installed. Run: pip install -r requirements.txt")
        raise SystemExit(1)

    api_id = input("API ID (from my.telegram.org): ").strip()
    api_hash = input("API hash: ").strip()
    phone = input("Phone number (with country code, e.g. +9725...): ").strip()

    client = TelegramClient(str(SESSION_PATH), int(api_id), api_hash)
    await client.start(phone=phone)
    me = await client.get_me()
    print(f"Logged in as {me.first_name} ({me.phone}). Session saved to {SESSION_PATH}.session")
    print("\nAdd TELEGRAM_API_ID / TELEGRAM_API_HASH / TELEGRAM_PHONE to your .env "
          "(see .env.example), then add TELEGRAM_TARGETS (comma-separated channel/group "
          "usernames or links you're a member of) and re-run scripts/seed_sources.py.")
    await client.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
