from datetime import datetime, timedelta, timezone

from core.models import Listing
from db import repository
from db.connection import init_db
from report.probability import estimate_match_probability


def make_conn():
    return init_db(":memory:")


def seed_run(conn, days_ago: float):
    started = (datetime.now(timezone.utc) - timedelta(days=days_ago)).isoformat(timespec="seconds")
    cur = conn.execute(
        "INSERT INTO runs (started_utc, status) VALUES (?, 'complete')", (started,)
    )
    conn.commit()
    return cur.lastrowid


def seed_match_event(conn, run_id: int, town: str, days_ago: float, seq: int):
    source_id = repository.upsert_source(conn, "TestSource", "site", "https://example.com/src")
    listing = Listing(
        source_id=source_id, url=f"https://example.com/listing-{town}-{seq}",
        price_ils=6000, rooms=4.5, town=town,
    )
    repository.upsert_listing(conn, listing)
    detected = (datetime.now(timezone.utc) - timedelta(days=days_ago)).isoformat(timespec="seconds")
    conn.execute(
        "INSERT INTO match_events (listing_id, run_id, detected_utc, match_score, town) VALUES (?, ?, ?, ?, ?)",
        (listing.id, run_id, detected, 0.9, town),
    )
    conn.commit()


def test_no_history_gives_low_confidence_and_nonzero_probability():
    conn = make_conn()
    seed_run(conn, days_ago=0)  # agent just started, no matches yet
    est = estimate_match_probability(conn)
    assert est.matches_observed == 0
    assert est.confidence == "low"
    assert 0.0 < est.probability < 1.0  # prior alone still yields a nonzero estimate


def test_more_matches_increase_probability():
    conn = make_conn()
    run_id = seed_run(conn, days_ago=20)
    est_before = estimate_match_probability(conn)

    for i in range(5):
        seed_match_event(conn, run_id, town="Pardes Hanna", days_ago=i, seq=i)
    est_after = estimate_match_probability(conn)

    assert est_after.probability > est_before.probability
    assert est_after.matches_observed == 5


def test_confidence_improves_with_longer_history():
    conn = make_conn()
    seed_run(conn, days_ago=90)
    est = estimate_match_probability(conn)
    assert est.confidence == "high"


def test_town_filter_isolates_events():
    conn = make_conn()
    run_id = seed_run(conn, days_ago=20)
    seed_match_event(conn, run_id, town="Harish", days_ago=1, seq=1)

    ph_est = estimate_match_probability(conn, town="Pardes Hanna")
    harish_est = estimate_match_probability(conn, town="Harish")

    assert ph_est.matches_observed == 0
    assert harish_est.matches_observed == 1


def test_probability_bounded_zero_to_one():
    conn = make_conn()
    run_id = seed_run(conn, days_ago=25)
    for i in range(50):
        seed_match_event(conn, run_id, town="Pardes Hanna", days_ago=i % 25, seq=i)
    est = estimate_match_probability(conn)
    assert 0.0 <= est.probability <= 1.0
