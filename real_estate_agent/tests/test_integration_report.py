"""End-to-end pipeline test: fixture HTML -> parse -> match -> persist -> run
-> report, without Playwright or live network. This is the sandbox's stand-in
for "run the orchestrator" (see real_estate_agent/README.md — live browser
scraping needs on-device validation, this exercises everything downstream of
it: DB writes, RL bookkeeping, and report rendering).
"""
from dataclasses import asdict
from pathlib import Path

from core.criteria import evaluate
from core.models import CriteriaState, Source
from db import repository
from db.connection import init_db
from report import generator as report_generator
from rl import policy_store
from rl import reward as reward_mod
from scrapers.yad2 import Yad2Scraper

FIXTURES = Path(__file__).parent / "fixtures"
REWARD_WEIGHTS = {
    "per_visit": {"match": 0.5, "freshness": 0.2, "detection": 0.2, "efficiency": 0.1},
    "per_run": {"matches": 0.35, "freshness": 0.20, "block_avoidance": 0.20, "new_sources": 0.10, "efficiency": 0.15},
}


def test_full_pipeline_produces_report_with_matches(tmp_path):
    conn = init_db(tmp_path / "test_agent.db")

    source_id = repository.upsert_source(conn, "Yad2", "site", "https://www.yad2.co.il/realestate/rent")
    criteria = CriteriaState(price_min=4800, price_max=7200, rooms_min=4.0, rooms_max=5.0, delay_min_s=8, delay_max_s=30)
    repository.seed_criteria_state(conn, criteria)

    run_id = repository.create_run(conn, criteria_snapshot=asdict(criteria))

    source = Source(id=source_id, name="Yad2", kind="site", url_or_handle="https://www.yad2.co.il/realestate/rent")
    scraper = Yad2Scraper(source, {})
    html = (FIXTURES / "yad2_sample.html").read_text(encoding="utf-8")
    listings = scraper.parse_listings(html, source.url_or_handle)

    listings_new = listings_matching = 0
    for listing in listings:
        is_match, score = evaluate(listing, criteria)
        listing.is_match = is_match
        listing.match_score = score
        is_new = repository.upsert_listing(conn, listing)
        if is_new:
            listings_new += 1
        if is_match:
            listings_matching += 1
            if is_new:
                repository.record_match_event(conn, listing, run_id)

    assert listings_matching >= 2  # abcd1 (PH penthouse) + abcd2 (PH ground+garden)

    visit_reward = reward_mod.compute_visit_reward(
        result=type("R", (), {"listings": listings, "status": "success", "response_time_ms": 500})(),
        time_budget_s=900, weights=REWARD_WEIGHTS["per_visit"],
    )
    repository.record_source_visit(
        conn, run_id, source_id, "success", len(listings), listings_new, listings_matching,
        500, 12.0, "test-agent", visit_reward,
    )
    repository.mark_source_scrape_result(conn, source_id, success=True, blocked=False)
    policy_store.update(conn, source_id, visit_reward)

    reward_total, breakdown = reward_mod.compute_run_reward(
        listings_matching=listings_matching, freshness_avg=0.5, block_events=0,
        sources_attempted=1, new_sources_discovered=0, duration_s=5.0,
        target_duration_s=900, weights=REWARD_WEIGHTS["per_run"],
    )
    counters = {
        "sources_attempted": 1, "sources_succeeded": 1, "listings_found_total": len(listings),
        "listings_new": listings_new, "listings_matching": listings_matching,
        "new_sources_discovered": 0, "block_events": 0,
    }
    repository.finalize_run(conn, run_id, 5.0, counters, reward_total, breakdown)

    context = report_generator.build_context(conn, run_id)
    assert len(context["matching_listings"]) == listings_matching
    assert context["overall_probability"].matches_observed == listings_matching

    html_report = report_generator.render(context)
    assert "Real Estate Scout" in html_report
    assert "פנטהאוז" in html_report or "דירת גן" in html_report  # Hebrew content renders through
    assert "Pardes Hanna" in html_report or "פרדס חנה" in html_report

    report_path = report_generator.write(html_report, run_id, output_dir=str(tmp_path / "reports"))
    assert report_path.exists()
    assert (tmp_path / "reports" / "latest.html").exists()

    conn.close()
