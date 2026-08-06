"""Bridges the bandit's pure math (rl/bandit.py) to SQLite persistence
(db/repository.py) so the orchestrator doesn't need to know about either
layer's internals directly.
"""
from __future__ import annotations

import sqlite3

from core.models import Source
from db import repository
from rl.bandit import ArmStats, rank_sources


def load_arm_stats(conn: sqlite3.Connection, sources: list[Source]) -> list[ArmStats]:
    arms = []
    for source in sources:
        pulls, reward_sum, _ = repository.get_bandit_state(conn, source.id)
        arms.append(ArmStats(source_id=source.id, pulls=pulls, reward_sum=reward_sum))
    return arms


def order_sources_by_priority(
    conn: sqlite3.Connection, sources: list[Source], c: float = 1.4
) -> list[Source]:
    arms = load_arm_stats(conn, sources)
    total = repository.total_pulls(conn)
    ranked = rank_sources(arms, total, c)
    by_id = {s.id: s for s in sources}
    return [by_id[a.source_id] for a in ranked]


def update(conn: sqlite3.Connection, source_id: int, reward: float) -> None:
    repository.update_bandit_state(conn, source_id, reward)
