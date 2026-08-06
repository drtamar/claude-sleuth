"""Typed data-access functions over the SQLite schema.

All functions take an open sqlite3.Connection (see db/connection.py) so callers
control transaction boundaries via `with connect() as conn:`.
"""
from __future__ import annotations

import json
import sqlite3
from typing import Any, Optional

from core.models import CriteriaState, Listing, Source, utcnow_iso

# ---------------------------------------------------------------------------
# sources
# ---------------------------------------------------------------------------

def upsert_source(
    conn: sqlite3.Connection,
    name: str,
    kind: str,
    url_or_handle: str,
    status: str = "active",
    discovered_via: str = "seed",
) -> int:
    row = conn.execute(
        "SELECT id FROM sources WHERE url_or_handle = ?", (url_or_handle,)
    ).fetchone()
    if row:
        return row["id"]
    cur = conn.execute(
        """INSERT INTO sources (name, kind, url_or_handle, status, discovered_via, added_utc)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (name, kind, url_or_handle, status, discovered_via, utcnow_iso()),
    )
    source_id = cur.lastrowid
    conn.execute(
        "INSERT OR IGNORE INTO bandit_state (source_id, last_updated_utc) VALUES (?, ?)",
        (source_id, utcnow_iso()),
    )
    return source_id


def get_active_sources(conn: sqlite3.Connection) -> list[Source]:
    rows = conn.execute(
        "SELECT * FROM sources WHERE status IN ('active', 'reduced_cadence') ORDER BY id"
    ).fetchall()
    return [
        Source(
            id=r["id"], name=r["name"], kind=r["kind"], url_or_handle=r["url_or_handle"],
            status=r["status"], discovered_via=r["discovered_via"],
            consecutive_failures=r["consecutive_failures"],
            block_signal_count_trailing=r["block_signal_count_trailing"],
        )
        for r in rows
    ]


def get_all_sources(conn: sqlite3.Connection) -> list[Source]:
    rows = conn.execute("SELECT * FROM sources ORDER BY id").fetchall()
    return [
        Source(
            id=r["id"], name=r["name"], kind=r["kind"], url_or_handle=r["url_or_handle"],
            status=r["status"], discovered_via=r["discovered_via"],
            consecutive_failures=r["consecutive_failures"],
            block_signal_count_trailing=r["block_signal_count_trailing"],
        )
        for r in rows
    ]


def mark_source_scrape_result(
    conn: sqlite3.Connection, source_id: int, success: bool, blocked: bool
) -> None:
    now = utcnow_iso()
    if success:
        conn.execute(
            """UPDATE sources SET last_scraped_utc = ?, last_success_utc = ?,
               consecutive_failures = 0 WHERE id = ?""",
            (now, now, source_id),
        )
    else:
        conn.execute(
            """UPDATE sources SET last_scraped_utc = ?, consecutive_failures = consecutive_failures + 1
               WHERE id = ?""",
            (now, source_id),
        )
    if blocked:
        row = conn.execute(
            "SELECT block_signal_count_trailing FROM sources WHERE id = ?", (source_id,)
        ).fetchone()
        trailing = min((row["block_signal_count_trailing"] or 0) + 1, 10)
        conn.execute(
            "UPDATE sources SET block_signal_count_trailing = ? WHERE id = ?",
            (trailing, source_id),
        )
    else:
        conn.execute(
            """UPDATE sources SET block_signal_count_trailing = MAX(block_signal_count_trailing - 1, 0)
               WHERE id = ?""",
            (source_id,),
        )


def set_source_status(conn: sqlite3.Connection, source_id: int, status: str) -> None:
    conn.execute("UPDATE sources SET status = ? WHERE id = ?", (status, source_id))


# ---------------------------------------------------------------------------
# bandit_state
# ---------------------------------------------------------------------------

def get_bandit_state(conn: sqlite3.Connection, source_id: int) -> tuple[int, float, float]:
    row = conn.execute(
        "SELECT pulls, reward_sum, reward_sq_sum FROM bandit_state WHERE source_id = ?",
        (source_id,),
    ).fetchone()
    if row is None:
        conn.execute(
            "INSERT INTO bandit_state (source_id, last_updated_utc) VALUES (?, ?)",
            (source_id, utcnow_iso()),
        )
        return 0, 0.0, 0.0
    return row["pulls"], row["reward_sum"], row["reward_sq_sum"]


def update_bandit_state(conn: sqlite3.Connection, source_id: int, reward: float) -> None:
    pulls, reward_sum, reward_sq_sum = get_bandit_state(conn, source_id)
    conn.execute(
        """UPDATE bandit_state SET pulls = ?, reward_sum = ?, reward_sq_sum = ?, last_updated_utc = ?
           WHERE source_id = ?""",
        (pulls + 1, reward_sum + reward, reward_sq_sum + reward ** 2, utcnow_iso(), source_id),
    )


def total_pulls(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT COALESCE(SUM(pulls), 0) AS total FROM bandit_state").fetchone()
    return row["total"]


# ---------------------------------------------------------------------------
# runs
# ---------------------------------------------------------------------------

def create_run(conn: sqlite3.Connection, criteria_snapshot: dict) -> int:
    cur = conn.execute(
        """INSERT INTO runs (started_utc, status, criteria_snapshot_json)
           VALUES (?, 'in_progress', ?)""",
        (utcnow_iso(), json.dumps(criteria_snapshot)),
    )
    return cur.lastrowid


def finalize_run(
    conn: sqlite3.Connection,
    run_id: int,
    duration_s: float,
    counters: dict[str, int],
    reward_total: float,
    reward_breakdown: dict[str, float],
) -> None:
    conn.execute(
        """UPDATE runs SET finished_utc = ?, duration_s = ?, sources_attempted = ?,
           sources_succeeded = ?, listings_found_total = ?, listings_new = ?,
           listings_matching = ?, new_sources_discovered = ?, block_events = ?,
           reward_total = ?, reward_breakdown_json = ?, status = 'complete'
           WHERE id = ?""",
        (
            utcnow_iso(), duration_s,
            counters.get("sources_attempted", 0), counters.get("sources_succeeded", 0),
            counters.get("listings_found_total", 0), counters.get("listings_new", 0),
            counters.get("listings_matching", 0), counters.get("new_sources_discovered", 0),
            counters.get("block_events", 0),
            reward_total, json.dumps(reward_breakdown), run_id,
        ),
    )


def recent_runs(conn: sqlite3.Connection, limit: int = 14) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM runs WHERE status = 'complete' ORDER BY id DESC LIMIT ?", (limit,)
    ).fetchall()


def first_run_timestamp(conn: sqlite3.Connection) -> Optional[str]:
    row = conn.execute("SELECT MIN(started_utc) AS first FROM runs").fetchone()
    return row["first"] if row else None


# ---------------------------------------------------------------------------
# source_visits
# ---------------------------------------------------------------------------

def record_source_visit(
    conn: sqlite3.Connection,
    run_id: int,
    source_id: int,
    status: str,
    listings_found: int,
    listings_new: int,
    listings_matching: int,
    response_time_ms: Optional[int],
    delay_used_s: Optional[float],
    user_agent: Optional[str],
    reward: float,
    error_message: Optional[str] = None,
) -> int:
    cur = conn.execute(
        """INSERT INTO source_visits
           (run_id, source_id, started_utc, finished_utc, status, listings_found,
            listings_new, listings_matching, response_time_ms, delay_used_s,
            user_agent, reward, error_message)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            run_id, source_id, utcnow_iso(), utcnow_iso(), status, listings_found,
            listings_new, listings_matching, response_time_ms, delay_used_s,
            user_agent, reward, error_message,
        ),
    )
    return cur.lastrowid


# ---------------------------------------------------------------------------
# listings
# ---------------------------------------------------------------------------

def upsert_listing(conn: sqlite3.Connection, listing: Listing) -> bool:
    """Insert or refresh a listing. Returns True if this is a newly-seen listing."""
    now = utcnow_iso()
    existing = conn.execute("SELECT id FROM listings WHERE id = ?", (listing.id,)).fetchone()
    if existing:
        conn.execute(
            """UPDATE listings SET last_seen_utc = ?, price_ils = ?, is_match = ?, match_score = ?,
               status = 'active' WHERE id = ?""",
            (now, listing.price_ils, int(listing.is_match), listing.match_score, listing.id),
        )
        return False

    conn.execute(
        """INSERT INTO listings (
            id, source_id, external_id, url, title, price_ils, rooms, floor,
            is_penthouse, has_garden, is_ground_floor, town, neighborhood, sqm,
            condition, description, image_urls_json, posted_utc, first_seen_utc,
            last_seen_utc, is_match, match_score, status, raw_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?)""",
        (
            listing.id, listing.source_id, listing.external_id, listing.url, listing.title,
            listing.price_ils, listing.rooms, listing.floor, int(listing.is_penthouse),
            int(listing.has_garden), int(listing.is_ground_floor), listing.town,
            listing.neighborhood, listing.sqm, listing.condition, listing.description,
            json.dumps(listing.image_urls), listing.posted_utc, now, now,
            int(listing.is_match), listing.match_score, json.dumps(listing.raw, default=str),
        ),
    )
    return True


def record_match_event(conn: sqlite3.Connection, listing: Listing, run_id: int) -> None:
    conn.execute(
        "INSERT INTO match_events (listing_id, run_id, detected_utc, match_score, town) VALUES (?, ?, ?, ?, ?)",
        (listing.id, run_id, utcnow_iso(), listing.match_score, listing.town),
    )


def current_matching_listings(conn: sqlite3.Connection, limit: int = 50) -> list[sqlite3.Row]:
    return conn.execute(
        """SELECT l.*, s.name AS source_name FROM listings l
           JOIN sources s ON s.id = l.source_id
           WHERE l.is_match = 1 AND l.status = 'active'
           ORDER BY l.match_score DESC, l.first_seen_utc DESC LIMIT ?""",
        (limit,),
    ).fetchall()


def match_events_in_window(
    conn: sqlite3.Connection, days: int, town: Optional[str] = None
) -> list[sqlite3.Row]:
    query = """SELECT * FROM match_events
               WHERE detected_utc >= datetime('now', ?)"""
    params: list[Any] = [f"-{days} days"]
    if town:
        query += " AND town = ?"
        params.append(town)
    return conn.execute(query, params).fetchall()


# ---------------------------------------------------------------------------
# criteria_state
# ---------------------------------------------------------------------------

def get_criteria_state(conn: sqlite3.Connection) -> CriteriaState:
    row = conn.execute("SELECT * FROM criteria_state WHERE id = 1").fetchone()
    if row is None:
        raise RuntimeError("criteria_state not seeded; call seed_criteria_state() first")
    return CriteriaState(
        price_min=row["price_min"], price_max=row["price_max"],
        rooms_min=row["rooms_min"], rooms_max=row["rooms_max"],
        delay_min_s=row["delay_min_s"], delay_max_s=row["delay_max_s"],
    )


def seed_criteria_state(conn: sqlite3.Connection, criteria: CriteriaState) -> None:
    row = conn.execute("SELECT id FROM criteria_state WHERE id = 1").fetchone()
    if row:
        return
    conn.execute(
        """INSERT INTO criteria_state (id, price_min, price_max, rooms_min, rooms_max,
           delay_min_s, delay_max_s, updated_utc) VALUES (1, ?, ?, ?, ?, ?, ?, ?)""",
        (
            criteria.price_min, criteria.price_max, criteria.rooms_min, criteria.rooms_max,
            criteria.delay_min_s, criteria.delay_max_s, utcnow_iso(),
        ),
    )


def update_criteria_state(conn: sqlite3.Connection, **fields: Any) -> None:
    if not fields:
        return
    set_clause = ", ".join(f"{k} = ?" for k in fields)
    conn.execute(
        f"UPDATE criteria_state SET {set_clause}, updated_utc = ? WHERE id = 1",
        (*fields.values(), utcnow_iso()),
    )


# ---------------------------------------------------------------------------
# discovery_candidates
# ---------------------------------------------------------------------------

def insert_discovery_candidate(
    conn: sqlite3.Connection, domain_or_handle: str, url: str, kind: str, query: str
) -> Optional[int]:
    existing_source = conn.execute(
        "SELECT id FROM sources WHERE url_or_handle = ?", (url,)
    ).fetchone()
    if existing_source:
        return None
    existing = conn.execute(
        "SELECT id FROM discovery_candidates WHERE domain_or_handle = ?", (domain_or_handle,)
    ).fetchone()
    if existing:
        return None
    cur = conn.execute(
        """INSERT INTO discovery_candidates (domain_or_handle, url, kind, discovered_utc, discovery_query)
           VALUES (?, ?, ?, ?, ?)""",
        (domain_or_handle, url, kind, utcnow_iso(), query),
    )
    return cur.lastrowid


def pending_discovery_candidates(conn: sqlite3.Connection, limit: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM discovery_candidates WHERE trial_status = 'pending' ORDER BY id LIMIT ?",
        (limit,),
    ).fetchall()


def record_trial_result(
    conn: sqlite3.Connection, candidate_id: int, relevant_listings: int, result: dict
) -> None:
    conn.execute(
        """UPDATE discovery_candidates SET trial_status = 'trialing', trial_visits = trial_visits + 1,
           trial_relevant_listings = trial_relevant_listings + ?, trial_result_json = ?
           WHERE id = ?""",
        (relevant_listings, json.dumps(result), candidate_id),
    )


def finalize_candidate(
    conn: sqlite3.Connection, candidate_id: int, status: str, reason: Optional[str] = None
) -> None:
    conn.execute(
        "UPDATE discovery_candidates SET trial_status = ?, rejected_reason = ? WHERE id = ?",
        (status, reason, candidate_id),
    )


def candidates_since(conn: sqlite3.Connection, since_run_id: int) -> list[sqlite3.Row]:
    """Candidates touched at/after a given run — used by the report's 'newly discovered' section."""
    row = conn.execute("SELECT started_utc FROM runs WHERE id = ?", (since_run_id,)).fetchone()
    since_utc = row["started_utc"] if row else "1970-01-01"
    return conn.execute(
        "SELECT * FROM discovery_candidates WHERE discovered_utc >= ? ORDER BY id DESC",
        (since_utc,),
    ).fetchall()


def get_discovery_state(conn: sqlite3.Connection) -> Optional[str]:
    row = conn.execute("SELECT last_discovery_run_utc FROM discovery_state WHERE id = 1").fetchone()
    return row["last_discovery_run_utc"] if row else None


def set_discovery_state(conn: sqlite3.Connection, timestamp_utc: str) -> None:
    conn.execute(
        """INSERT INTO discovery_state (id, last_discovery_run_utc) VALUES (1, ?)
           ON CONFLICT(id) DO UPDATE SET last_discovery_run_utc = excluded.last_discovery_run_utc""",
        (timestamp_utc,),
    )


# ---------------------------------------------------------------------------
# adaptation_log
# ---------------------------------------------------------------------------

def log_adaptation(
    conn: sqlite3.Connection,
    run_id: int,
    adaptation_type: str,
    old_value: Any,
    new_value: Any,
    reason: str,
) -> None:
    conn.execute(
        """INSERT INTO adaptation_log (run_id, timestamp_utc, adaptation_type, old_value, new_value, reason)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (run_id, utcnow_iso(), adaptation_type, str(old_value), str(new_value), reason),
    )


def adaptations_since(conn: sqlite3.Connection, since_run_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM adaptation_log WHERE run_id >= ? ORDER BY id DESC", (since_run_id,)
    ).fetchall()
