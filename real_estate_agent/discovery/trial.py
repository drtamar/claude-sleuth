"""Trials a small budget of pending discovery candidates each run.

Facebook groups and Telegram channels are never auto-trialed here — both
require an authenticated session (a real login), and per the project's
anti-automation stance we never script that login. They're left `pending`
and surfaced in the report for the user to add manually (see report/generator.py).
"""
from __future__ import annotations

import sqlite3

from core.models import Source
from db import repository
from discovery.reputation import decide
from scrapers.generic_html import GenericTrialScraper
from stealth.browser import HAS_PLAYWRIGHT


async def run_pending_trials(conn: sqlite3.Connection, cfg: dict) -> dict:
    discovery_cfg = cfg.get("discovery", {})
    budget = discovery_cfg.get("trial_budget_per_run", 2)
    min_relevant = discovery_cfg.get("min_relevant_listings_to_promote", 3)
    max_trials = discovery_cfg.get("max_trials_before_reject", 3)

    candidates = repository.pending_discovery_candidates(conn, budget)
    summary = {"trialed": 0, "promoted": [], "rejected": []}

    for candidate in candidates:
        if candidate["kind"] in ("facebook_group", "telegram_channel"):
            continue  # left pending for manual review — see report

        if not HAS_PLAYWRIGHT:
            break  # can't trial without a browser; leave pending for a run that has one

        pseudo_source = Source(
            id=-candidate["id"],  # negative sentinel id, never persisted as a real source row
            name=candidate["domain_or_handle"],
            kind="site",
            url_or_handle=candidate["url"],
        )
        scraper = GenericTrialScraper(pseudo_source, cfg)
        result = await scraper.fetch_listings(repository.get_criteria_state(conn))
        summary["trialed"] += 1

        relevant = len(result.listings)
        hard_block = result.status == "blocked"
        repository.record_trial_result(
            conn, candidate["id"], relevant,
            {"status": result.status, "listings_found": relevant},
        )

        updated = conn.execute(
            "SELECT trial_visits, trial_relevant_listings FROM discovery_candidates WHERE id = ?",
            (candidate["id"],),
        ).fetchone()
        decision = decide(
            trial_visits=updated["trial_visits"],
            trial_relevant_listings=updated["trial_relevant_listings"],
            hard_block_on_first_attempt=hard_block,
            min_relevant_to_promote=min_relevant,
            max_trials_before_reject=max_trials,
        )

        if decision.action == "promote":
            repository.finalize_candidate(conn, candidate["id"], "promoted")
            repository.upsert_source(
                conn, name=candidate["domain_or_handle"], kind=candidate["kind"],
                url_or_handle=candidate["url"], status="active", discovered_via="discovery",
            )
            summary["promoted"].append(candidate["domain_or_handle"])
        elif decision.action == "reject":
            repository.finalize_candidate(conn, candidate["id"], "rejected", decision.reason)
            summary["rejected"].append(candidate["domain_or_handle"])
        # 'continue' leaves trial_status as 'trialing', picked up again next run

    return summary
