"""UCB1 multi-armed bandit over sources.

Each source is an "arm"; pulling it = scraping it in a given run; the reward
is the per-visit reward computed in rl/reward.py. UCB1 is a good fit here:
it's parameter-light, has no cold-start requirement beyond "try everything
once", and its exploration bonus naturally shrinks as history accumulates —
appropriate for a small (single-digit to low-tens) action space run twice a
day.
"""
from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass
class ArmStats:
    source_id: int
    pulls: int
    reward_sum: float

    @property
    def mean_reward(self) -> float:
        return self.reward_sum / self.pulls if self.pulls else 0.0


def ucb1_score(arm: ArmStats, total_pulls: int, c: float = 1.4) -> float:
    """Higher = visit sooner. Untried arms always sort first (infinite score)."""
    if arm.pulls == 0:
        return math.inf
    exploration = c * math.sqrt(math.log(total_pulls + 1) / arm.pulls)
    return arm.mean_reward + exploration


def rank_sources(arms: list[ArmStats], total_pulls: int, c: float = 1.4) -> list[ArmStats]:
    """Sort arms by UCB1 score, descending — this is the scrape order for a run."""
    return sorted(arms, key=lambda a: ucb1_score(a, total_pulls, c), reverse=True)


def is_bottom_quartile(arm: ArmStats, all_arms: list[ArmStats], min_pulls: int) -> bool:
    """True if `arm` has enough history and its mean reward sits in the bottom
    quartile among sources with equally-sufficient history — used by the
    orchestrator to move a source to 'reduced_cadence'."""
    eligible = [a for a in all_arms if a.pulls >= min_pulls]
    if len(eligible) < 4 or arm.pulls < min_pulls:
        return False
    sorted_means = sorted(a.mean_reward for a in eligible)
    cutoff_index = max(len(sorted_means) // 4 - 1, 0)
    cutoff = sorted_means[cutoff_index]
    return arm.mean_reward <= cutoff
