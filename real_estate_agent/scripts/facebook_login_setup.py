#!/usr/bin/env python3
"""One-time, manual Facebook login. Opens a real (headed) Chromium window,
you log in (and complete 2FA if prompted) by hand, then this script saves
the resulting session cookies to data/browser_state/facebook.json so
scrapers/facebook.py can reuse it on every cron run without logging in again.

This script does NOT accept or store a Facebook password anywhere, and does
not attempt to script the login form — it only drives the browser window and
waits for you to finish.

Run this on-device, inside the proot-distro Ubuntu chroot, with a display
available (e.g. via the termux-x11 app — see real_estate_agent/README.md).
If a headed browser isn't practical on your device, see the README's
"cookie import" fallback instead.

Usage:
    DISPLAY=:0 python3 scripts/facebook_login_setup.py
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from stealth.browser import HAS_PLAYWRIGHT, storage_state_path  # noqa: E402

SESSION_KEY = "facebook"


async def main() -> None:
    if not HAS_PLAYWRIGHT:
        print("playwright is not installed in this environment. Run this inside the "
              "proot-distro Ubuntu chroot after `pip install -r requirements.txt` and "
              "`playwright install --with-deps chromium`.")
        raise SystemExit(1)

    from playwright.async_api import async_playwright

    print("Opening a browser window. Log in to Facebook manually (complete 2FA if asked),")
    print("then return to this terminal and press Enter.")

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False)
        context = await browser.new_context()
        page = await context.new_page()
        await page.goto("https://www.facebook.com/login")

        await asyncio.get_event_loop().run_in_executor(None, input, "\nPress Enter once you're logged in... ")

        path = storage_state_path(SESSION_KEY)
        await context.storage_state(path=str(path))
        print(f"Session saved to {path}")
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
