"""Rule-based meta-controller.

Deliberately separate from the bandit's math: this adjusts *shared* state
(price band, delay range, source health) from trailing reward/outcome
trends, rather than folding everything into one opaque scoring function.
Every change is logged to adaptation_log so the report's "recommendations"
section and future debugging can see exactly what changed and why.
"""
from __future__ import annotations

import sqlite3
from statistics import mean

from db import repository

PRICE_TARGET = 6000
PRICE_CEILING = int(PRICE_TARGET * 1.5)  # never widen past this


def apply_meta_adaptations(conn: sqlite3.Connection, run_id: int, cfg: dict) -> dict:
    """Call once per run, after the run's own reward is computed. Returns a
    dict of flags (e.g. {"force_ua_rotation": True}) the orchestrator can act
    on immediately (mid-run adaptations apply starting next run)."""
    rl_cfg = cfg.get("rl", {})
    trailing_n = rl_cfg.get("meta_controller_trailing_runs", 5)
    runs = repository.recent_runs(conn, limit=trailing_n)
    criteria = repository.get_criteria_state(conn)
    flags: dict = {}

    if runs:
        avg_matches = mean(r["listings_matching"] for r in runs)
        block_events_recent = sum(r["block_events"] for r in runs)
        sources_attempted_recent = sum(r["sources_attempted"] for r in runs) or 1
    else:
        avg_matches = 0.0
        block_events_recent = 0
        sources_attempted_recent = 1

    # --- price band ---
    if avg_matches < 1 and criteria.price_max < PRICE_CEILING:
        new_max = min(int(criteria.price_max * 1.10), PRICE_CEILING)
        if new_max != criteria.price_max:
            repository.update_criteria_state(conn, price_max=new_max)
            repository.log_adaptation(
                conn, run_id, "price_band", criteria.price_max, new_max,
                f"avg {avg_matches:.1f} matches over last {len(runs)} runs — widening price ceiling",
            )
    elif avg_matches > 8:
        new_max = max(int(criteria.price_max * 0.95), PRICE_TARGET)
        if new_max != criteria.price_max:
            repository.update_criteria_state(conn, price_max=new_max)
            repository.log_adaptation(
                conn, run_id, "price_band", criteria.price_max, new_max,
                f"avg {avg_matches:.1f} matches over last {len(runs)} runs — tightening, too loose",
            )

    # --- delay range ---
    block_rate = block_events_recent / sources_attempted_recent
    already_widened_recently = any(
        a["adaptation_type"] == "delay_range" for a in repository.adaptations_since(
            conn, max(run_id - trailing_n, 1)
        )
    )
    if block_events_recent >= 3:
        new_min = criteria.delay_min_s + 5
        new_max = criteria.delay_max_s + 10
        repository.update_criteria_state(conn, delay_min_s=new_min, delay_max_s=new_max)
        repository.log_adaptation(
            conn, run_id, "delay_range", f"{criteria.delay_min_s}-{criteria.delay_max_s}",
            f"{new_min}-{new_max}", f"{block_events_recent} block events in last {len(runs)} runs",
        )
        if already_widened_recently:
            flags["force_ua_rotation"] = True
            repository.log_adaptation(
                conn, run_id, "ua_rotation", "session-persistent", "forced-fresh",
                "blocks persisted after a prior delay widening",
            )

    # --- per-source health ---
    dropped: list[str] = []
    for source in repository.get_all_sources(conn):
        if source.status == "dropped":
            continue
        too_many_failures = source.consecutive_failures >= rl_cfg.get("demotion_consecutive_failures", 5)
        too_many_blocks = source.block_signal_count_trailing >= rl_cfg.get(
            "demotion_block_signals_trailing10", 3
        )
        if too_many_failures or too_many_blocks:
            repository.set_source_status(conn, source.id, "dropped")
            reason = (
                f"{source.consecutive_failures} consecutive failures"
                if too_many_failures else
                f"{source.block_signal_count_trailing} block signals in trailing window"
            )
            repository.log_adaptation(conn, run_id, "source_drop", source.status, "dropped", reason)
            dropped.append(source.name)

    if dropped:
        flags["dropped_sources"] = dropped
    return flags
