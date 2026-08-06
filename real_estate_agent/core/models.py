"""Plain dataclasses shared across the scouting agent."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class Listing:
    source_id: int
    url: str
    external_id: Optional[str] = None
    title: str = ""
    price_ils: Optional[int] = None
    rooms: Optional[float] = None
    floor: Optional[str] = None
    is_penthouse: bool = False
    has_garden: bool = False
    is_ground_floor: bool = False
    town: Optional[str] = None
    neighborhood: Optional[str] = None
    sqm: Optional[float] = None
    condition: str = "unknown"          # 'new' | 'renovated' | 'other' | 'unknown'
    description: str = ""
    image_urls: list[str] = field(default_factory=list)
    posted_utc: Optional[str] = None
    raw: dict = field(default_factory=dict)

    # populated by core.criteria.evaluate()
    is_match: bool = False
    match_score: float = 0.0

    @property
    def id(self) -> str:
        key = f"{self.source_id}:{self.external_id or self.url}"
        return hashlib.sha256(key.encode("utf-8")).hexdigest()


@dataclass
class Source:
    id: int
    name: str
    kind: str                 # 'site' | 'facebook_group' | 'telegram_channel'
    url_or_handle: str
    status: str = "active"    # 'trial' | 'active' | 'reduced_cadence' | 'dropped'
    discovered_via: str = "seed"
    consecutive_failures: int = 0
    block_signal_count_trailing: int = 0


@dataclass
class CriteriaState:
    price_min: int
    price_max: int
    rooms_min: float
    rooms_max: float
    delay_min_s: float
    delay_max_s: float


@dataclass
class SourceVisitResult:
    source_id: int
    status: str                 # 'success' | 'partial' | 'blocked' | 'error' | 'timeout'
    listings: list[Listing] = field(default_factory=list)
    listings_new: int = 0
    listings_matching: int = 0
    response_time_ms: Optional[int] = None
    delay_used_s: Optional[float] = None
    user_agent: Optional[str] = None
    error_message: Optional[str] = None
