"""One call = one scouting episode: scrape active sources (priority-ordered by
the bandit), match/persist listings, run source discovery, compute rewards,
apply meta-controller adaptations, and write the HTML report.

    python3 -m orchestrator.run_episode
"""
from __future__ import annotations

import asyncio
import sys
import time
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.criteria import evaluate  # noqa: E402
from core.models import Source  # noqa: E402
from db import repository  # noqa: E402
from db.connection import DEFAULT_DB_PATH, connect  # noqa: E402
from discovery.search import run_discovery_pass  # noqa: E402
from discovery.trial import run_pending_trials  # noqa: E402
from report import generator as report_generator  # noqa: E402
from rl import bandit, policy_store  # noqa: E402
from rl import reward as reward_mod  # noqa: E402
from rl.adapters import apply_meta_adaptations  # noqa: E402
from scrapers.facebook import FacebookGroupScraper  # noqa: E402
from scrapers.generic_html import GenericTrialScraper  # noqa: E402
from scrapers.madlan import MadlanScraper  # noqa: E402
from scrapers.telegram import TelegramChannelScraper  # noqa: E402
from scrapers.yad2 import Yad2Scraper  # noqa: E402
from settings import load_config  # noqa: E402


def get_scraper(source: Source, cfg: dict):
    if source.kind == "facebook_group":
        return FacebookGroupScraper(source, cfg)
    if source.kind == "telegram_channel":
        return TelegramChannelScraper(source, cfg)
    if "yad2.co.il" in source.url_or_handle:
        return Yad2Scraper(source, cfg)
    if "madlan.co.il" in source.url_or_handle:
        return MadlanScraper(source, cfg)
    return GenericTrialScraper(source, cfg)  # discovered generic sites


def _update_cadence_status(conn, cfg: dict) -> None:
    rl_cfg = cfg.get("rl", {})
    min_pulls = rl_cfg.get("reduced_cadence_min_pulls", 5)
    sources = repository.get_active_sources(conn)
    arms = policy_store.load_arm_stats(conn, sources)
    arms_by_id = {a.source_id: a for a in arms}
    for source in sources:
        arm = arms_by_id[source.id]
        should_reduce = bandit.is_bottom_quartile(arm, arms, min_pulls)
        if should_reduce and source.status != "reduced_cadence":
            repository.set_source_status(conn, source.id, "reduced_cadence")
        elif not should_reduce and source.status == "reduced_cadence":
            repository.set_source_status(conn, source.id, "active")


async def run_episode(db_path: Path | str = DEFAULT_DB_PATH) -> Path:
    cfg = load_config()
    time_budget_s = cfg.get("run", {}).get("time_budget_s", 900)
    start = time.monotonic()

    with connect(db_path) as conn:
        criteria = repository.get_criteria_state(conn)
        run_id = repository.create_run(conn, criteria_snapshot=asdict(criteria))

        sources = repository.get_active_sources(conn)
        ordered = policy_store.order_sources_by_priority(conn, sources, c=cfg["rl"]["ucb1_c"])

        cadence_n = cfg["rl"].get("reduced_cadence_every_n_runs", 3)
        to_visit = [
            s for s in ordered
            if s.status != "reduced_cadence" or run_id % cadence_n == 0
        ]

        counters = {
            "sources_attempted": 0, "sources_succeeded": 0, "listings_found_total": 0,
            "listings_new": 0, "listings_matching": 0, "new_sources_discovered": 0,
            "block_events": 0,
        }
        freshness_flags: list[float] = []
        per_source_budget = time_budget_s / max(len(to_visit), 1)

        for source in to_visit:
            if time.monotonic() - start > time_budget_s:
                break

            scraper = get_scraper(source, cfg)
            result = await scraper.fetch_listings(criteria)

            counters["sources_attempted"] += 1
            success = result.status == "success"
            blocked = result.status == "blocked"
            if success or result.status == "partial":
                counters["sources_succeeded"] += 1
            if blocked:
                counters["block_events"] += 1

            listings_new = 0
            listings_matching = 0
            for listing in result.listings:
                is_match, score = evaluate(listing, criteria)
                listing.is_match = is_match
                listing.match_score = score
                is_new = repository.upsert_listing(conn, listing)
                if is_new:
                    listings_new += 1
                    counters["listings_new"] += 1
                if is_match:
                    listings_matching += 1
                    counters["listings_matching"] += 1
                    if is_new:
                        repository.record_match_event(conn, listing, run_id)
                if listing.posted_utc:
                    freshness_flags.append(1.0)
                else:
                    freshness_flags.append(0.0)
            counters["listings_found_total"] += len(result.listings)

            visit_reward = reward_mod.compute_visit_reward(
                result, per_source_budget, cfg["rl"]["reward_weights"]["per_visit"]
            )
            repository.record_source_visit(
                conn, run_id, source.id, result.status, len(result.listings),
                listings_new, listings_matching, result.response_time_ms,
                result.delay_used_s, result.user_agent, visit_reward, result.error_message,
            )
            repository.mark_source_scrape_result(conn, source.id, success=success, blocked=blocked)
            policy_store.update(conn, source.id, visit_reward)

        await run_discovery_pass(conn, cfg)
        trial_summary = await run_pending_trials(conn, cfg)
        counters["new_sources_discovered"] = len(trial_summary.get("promoted", []))

        _update_cadence_status(conn, cfg)

        duration_s = time.monotonic() - start
        freshness_avg = sum(freshness_flags) / len(freshness_flags) if freshness_flags else 0.0
        reward_total, breakdown = reward_mod.compute_run_reward(
            counters["listings_matching"], freshness_avg, counters["block_events"],
            counters["sources_attempted"], counters["new_sources_discovered"], duration_s,
            time_budget_s, cfg["rl"]["reward_weights"]["per_run"],
        )
        repository.finalize_run(conn, run_id, duration_s, counters, reward_total, breakdown)

        apply_meta_adaptations(conn, run_id, cfg)

        context = report_generator.build_context(conn, run_id)
        html = report_generator.render(context)
        report_path = report_generator.write(html, run_id, cfg["report"]["output_dir"])

    return report_path


def main() -> None:
    report_path = asyncio.run(run_episode())
    print(f"Episode complete. Report: {report_path}")


if __name__ == "__main__":
    main()
