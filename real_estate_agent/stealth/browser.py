"""Stealth Playwright browser/context factory.

Playwright needs glibc and won't import on native Termux (Bionic libc) — it's
meant to run inside the proot-distro Ubuntu chroot described in the repo
README. Optional-import guarded so the rest of the package (DB, criteria,
bandit, report) stays importable/testable without Playwright installed at all.
"""
from __future__ import annotations

import random
from pathlib import Path
from typing import Optional

try:
    from playwright.async_api import Browser, BrowserContext, Page, async_playwright
    HAS_PLAYWRIGHT = True
except ImportError:  # pragma: no cover - exercised only where playwright isn't installed
    HAS_PLAYWRIGHT = False
    Browser = BrowserContext = Page = object  # type: ignore

try:
    from playwright_stealth import Stealth
    HAS_STEALTH = True
except ImportError:  # pragma: no cover
    HAS_STEALTH = False

from stealth.user_agents import random_user_agent

BASE_DIR = Path(__file__).resolve().parent.parent
STATE_DIR = BASE_DIR / "data" / "browser_state"

_VIEWPORTS = [
    {"width": 1920, "height": 1080},
    {"width": 1536, "height": 864},
    {"width": 1440, "height": 900},
    {"width": 1366, "height": 768},
    {"width": 1280, "height": 800},
]


def storage_state_path(session_key: str) -> Path:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    return STATE_DIR / f"{session_key}.json"


class StealthBrowserSession:
    """Async context manager wrapping a persistent, stealth-patched Playwright context.

    Usage:
        async with StealthBrowserSession("yad2", locale="he-IL", tz="Asia/Jerusalem") as session:
            page = await session.new_page()
            ...
    """

    def __init__(
        self,
        session_key: str,
        locale: str = "he-IL",
        timezone_id: str = "Asia/Jerusalem",
        headless: bool = True,
    ) -> None:
        if not HAS_PLAYWRIGHT:
            raise RuntimeError(
                "playwright is not installed. This runs inside the proot-distro Ubuntu "
                "chroot (see real_estate_agent/README.md) — native Termux can't launch "
                "Playwright's Chromium build (glibc vs Bionic libc)."
            )
        self.session_key = session_key
        self.locale = locale
        self.timezone_id = timezone_id
        self.headless = headless
        self._playwright = None
        self._browser: Optional[Browser] = None
        self._context: Optional[BrowserContext] = None
        self.user_agent = random_user_agent()

    async def __aenter__(self) -> "StealthBrowserSession":
        self._playwright = await async_playwright().start()
        self._browser = await self._playwright.chromium.launch(
            headless=self.headless,
            args=["--disable-blink-features=AutomationControlled"],
        )
        state_path = storage_state_path(self.session_key)
        storage_state = str(state_path) if state_path.exists() else None
        self._context = await self._browser.new_context(
            storage_state=storage_state,
            user_agent=self.user_agent,
            locale=self.locale,
            timezone_id=self.timezone_id,
            viewport=random.choice(_VIEWPORTS),
        )
        return self

    async def new_page(self) -> Page:
        page = await self._context.new_page()
        if HAS_STEALTH:
            await Stealth().apply_stealth_async(page)
        return page

    async def save_state(self) -> None:
        if self._context is not None:
            await self._context.storage_state(path=str(storage_state_path(self.session_key)))

    async def force_new_fingerprint(self) -> None:
        """Drop the saved session (UA + cookies) so the next run gets a fresh identity.
        Called by the meta-controller after repeated blocks (rl/adapters.py)."""
        path = storage_state_path(self.session_key)
        if path.exists():
            path.unlink()

    async def __aexit__(self, exc_type, exc, tb) -> None:
        try:
            if self._context is not None:
                await self.save_state()
                await self._context.close()
        finally:
            if self._browser is not None:
                await self._browser.close()
            if self._playwright is not None:
                await self._playwright.stop()


BLOCK_TEXT_MARKERS = (
    "captcha", "recaptcha", "hcaptcha", "אימות אנוש", "access denied",
    "unusual traffic", "verify you are human", "בעיה זמנית",
)


def detect_block_signals(status_code: Optional[int], html: str) -> bool:
    if status_code in (403, 429, 503):
        return True
    lowered = (html or "").lower()
    return any(marker.lower() in lowered for marker in BLOCK_TEXT_MARKERS)
