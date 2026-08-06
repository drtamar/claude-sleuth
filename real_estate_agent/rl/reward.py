"""Reward computation — the signal the whole feedback loop runs on.

Per-visit reward updates the bandit (rl/bandit.py) and feeds the per-source
detection/efficiency read that rl/adapters.py reacts to. Per-run reward is
the headline number shown in the report's trend chart.
"""
from __future__ import annotations

from core.models import SourceVisitResult


def clip(x: float, lo: float = -1.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def compute_visit_reward(
    result: SourceVisitResult,
    time_budget_s: float,
    weights: dict[str, float],
) -> float:
    new_matching = sum(1 for l in result.listings if l.is_match)
    match_component = min(new_matching / 2, 1.0)

    fresh_listings = [l for l in result.listings if l.posted_utc]
    if result.listings:
        # freshness proxy: fraction of found listings carrying a posted_utc at all
        # (a real "posted in last 48h" check happens in core.criteria.freshness_score
        # per-listing; here we just want a cheap per-visit signal)
        freshness_component = len(fresh_listings) / len(result.listings)
    else:
        freshness_component = 0.0

    if result.status == "success":
        detection_component = 1.0
    elif result.status in ("partial",):
        detection_component = 0.0
    else:  # blocked, error, timeout
        detection_component = -1.0

    visit_time_s = (result.response_time_ms or 0) / 1000.0
    efficiency_component = 1.0 - min(visit_time_s / max(time_budget_s, 1.0), 1.0)

    reward = (
        weights.get("match", 0.5) * match_component
        + weights.get("freshness", 0.2) * freshness_component
        + weights.get("detection", 0.2) * detection_component
        + weights.get("efficiency", 0.1) * efficiency_component
    )
    return clip(reward)


def compute_run_reward(
    listings_matching: int,
    freshness_avg: float,
    block_events: int,
    sources_attempted: int,
    new_sources_discovered: int,
    duration_s: float,
    target_duration_s: float,
    weights: dict[str, float],
) -> tuple[float, dict[str, float]]:
    matches_norm = min(listings_matching / 5, 1.0)
    block_avoidance = 1.0 - (block_events / sources_attempted if sources_attempted else 0.0)
    new_sources_norm = min(new_sources_discovered / 3, 1.0)
    efficiency = 1.0 - min(duration_s / max(target_duration_s, 1.0), 1.0)

    breakdown = {
        "matches": weights.get("matches", 0.35) * matches_norm,
        "freshness": weights.get("freshness", 0.20) * freshness_avg,
        "block_avoidance": weights.get("block_avoidance", 0.20) * block_avoidance,
        "new_sources": weights.get("new_sources", 0.10) * new_sources_norm,
        "efficiency": weights.get("efficiency", 0.15) * efficiency,
    }
    total = clip(sum(breakdown.values()), 0.0, 1.0)
    return total, breakdown
