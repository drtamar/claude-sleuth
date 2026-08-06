"""Delay sampling + human-like mouse/scroll simulation for Playwright pages.

Kept dependency-free (no numpy) since this needs to run inside a Termux
proot-distro chroot with a minimal install footprint.
"""
from __future__ import annotations

import asyncio
import random


def sample_delay(delay_range_s: tuple[float, float]) -> float:
    """Random delay within range, biased toward the middle (triangular)."""
    lo, hi = delay_range_s
    return random.triangular(lo, hi, (lo + hi) / 2)


def sample_micro_delay(micro_range_s: tuple[float, float] = (0.3, 1.5)) -> float:
    return random.uniform(*micro_range_s)


async def human_delay(delay_range_s: tuple[float, float]) -> None:
    await asyncio.sleep(sample_delay(delay_range_s))


async def simulate_mouse_movement(page, steps: int = 3) -> None:
    """Move the mouse through a few random waypoints before interacting."""
    try:
        viewport = page.viewport_size or {"width": 1280, "height": 800}
        for _ in range(steps):
            x = random.randint(0, max(viewport["width"] - 1, 1))
            y = random.randint(0, max(viewport["height"] - 1, 1))
            await page.mouse.move(x, y, steps=random.randint(5, 20))
            await asyncio.sleep(sample_micro_delay())
    except Exception:
        pass  # best-effort; never fail a scrape over cosmetic behavior


async def simulate_scroll(page, passes: int = 4) -> None:
    """Incremental scroll with pauses, occasional scroll-back-up."""
    try:
        for i in range(passes):
            delta = random.randint(200, 700)
            if i > 0 and random.random() < 0.2:
                delta = -delta // 2  # occasional scroll-up
            await page.mouse.wheel(0, delta)
            await asyncio.sleep(sample_micro_delay())
    except Exception:
        pass


async def act_human(page) -> None:
    """Convenience bundle: mouse movement + scrolling + a dwell pause."""
    await simulate_mouse_movement(page)
    await simulate_scroll(page)
    await asyncio.sleep(sample_micro_delay((0.5, 2.0)))
