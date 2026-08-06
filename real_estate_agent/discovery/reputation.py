"""Promotion/demotion decision logic for discovery candidates."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class TrialDecision:
    action: str          # 'promote' | 'reject' | 'continue'
    reason: str


def decide(
    trial_visits: int,
    trial_relevant_listings: int,
    hard_block_on_first_attempt: bool,
    min_relevant_to_promote: int,
    max_trials_before_reject: int,
) -> TrialDecision:
    if hard_block_on_first_attempt and trial_visits <= 1:
        return TrialDecision("reject", "hard block on first trial visit")
    if trial_relevant_listings >= min_relevant_to_promote:
        return TrialDecision(
            "promote", f"{trial_relevant_listings} listing-like blocks found in {trial_visits} trial(s)"
        )
    if trial_visits >= max_trials_before_reject:
        return TrialDecision(
            "reject",
            f"only {trial_relevant_listings} listing-like blocks after {trial_visits} trials",
        )
    return TrialDecision("continue", "not enough evidence yet")
