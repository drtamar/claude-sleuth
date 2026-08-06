#!/usr/bin/env python3
"""Seeds the starter sources (Yad2, Madlan, and any Telegram/Facebook targets
configured in .env) plus the initial criteria_state row. Run once after
install, and again any time you add TELEGRAM_TARGETS/FACEBOOK_GROUP_URLS.

Usage:
    python3 scripts/seed_sources.py
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.models import CriteriaState  # noqa: E402
from db import repository  # noqa: E402
from db.connection import connect  # noqa: E402
from settings import load_config  # noqa: E402


def main() -> None:
    cfg = load_config()
    with connect() as conn:
        repository.upsert_source(conn, "Yad2", "site", "https://www.yad2.co.il/realestate/rent")
        repository.upsert_source(conn, "Madlan", "site", "https://www.madlan.co.il/for-rent")

        criteria_cfg = cfg["criteria"]
        target = criteria_cfg["price_target_ils"]
        tolerance = criteria_cfg["price_tolerance_pct"] / 100
        criteria = CriteriaState(
            price_min=int(target * (1 - tolerance)),
            price_max=int(target * (1 + tolerance)),
            rooms_min=criteria_cfg["rooms_min"],
            rooms_max=criteria_cfg["rooms_max"],
            delay_min_s=cfg["stealth"]["delay_range_s"][0],
            delay_max_s=cfg["stealth"]["delay_range_s"][1],
        )
        repository.seed_criteria_state(conn, criteria)

        targets = os.environ.get("TELEGRAM_TARGETS", "")
        for handle in filter(None, (t.strip() for t in targets.split(","))):
            repository.upsert_source(conn, handle, "telegram_channel", handle)

        fb_groups = os.environ.get("FACEBOOK_GROUP_URLS", "")
        for url in filter(None, (u.strip() for u in fb_groups.split(","))):
            repository.upsert_source(conn, url, "facebook_group", url)

    print("Seeded sources (Yad2, Madlan, + any configured Telegram/Facebook targets) and criteria_state.")


if __name__ == "__main__":
    main()
