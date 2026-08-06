"""Gamma-Poisson estimate of "probability of at least one new matching
listing within the next N days", derived from this agent's own history of
match_events. Self-correcting as runs accumulate; explicitly labeled with a
confidence tag so a thin first-week history doesn't read as a precise number.
"""
from __future__ import annotations

import math
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

from db import repository

PRIOR_ALPHA = 1.0   # Gamma(1, 14) prior: weak belief in "about one match per 2 weeks"
PRIOR_BETA = 14.0


@dataclass
class ProbabilityEstimate:
    lambda_per_day: float
    probability: float
    horizon_days: int
    confidence: str
    matches_observed: int
    days_observed: int


def _history_days(conn: sqlite3.Connection) -> float:
    """How many days since the agent's very first run — used to (a) cap how
    many days of the match-event window are actually meaningful, since the
    window can't contain more history than the agent has been running, and
    (b) tag confidence honestly low for a brand-new install."""
    first_run = repository.first_run_timestamp(conn)
    if not first_run:
        return 0.0
    first_dt = datetime.fromisoformat(first_run.replace("Z", "+00:00"))
    if first_dt.tzinfo is None:
        first_dt = first_dt.replace(tzinfo=timezone.utc)
    return max((datetime.now(timezone.utc) - first_dt).total_seconds() / 86400, 0.0)


def estimate_match_probability(
    conn: sqlite3.Connection,
    window_days: int = 30,
    horizon_days: int = 14,
    town: Optional[str] = None,
) -> ProbabilityEstimate:
    events = repository.match_events_in_window(conn, window_days, town=town)
    matches = len(events)
    history_days = _history_days(conn)
    days_observed = min(window_days, history_days)

    alpha = PRIOR_ALPHA + matches
    beta = PRIOR_BETA + days_observed
    lam = alpha / beta
    p = 1.0 - math.exp(-lam * horizon_days)

    if history_days < 14:
        confidence = "low"
    elif history_days < 60:
        confidence = "moderate"
    else:
        confidence = "high"

    return ProbabilityEstimate(
        lambda_per_day=lam, probability=p, horizon_days=horizon_days,
        confidence=confidence, matches_observed=matches, days_observed=round(days_observed, 2),
    )
