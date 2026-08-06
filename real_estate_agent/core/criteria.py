"""Apartment matching + scoring logic.

Hard filters decide is_match; a soft score ranks matches against each other
and feeds the per-visit/per-run reward (rl/reward.py).
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Optional

from core.models import CriteriaState, Listing

# Town normalization: map known spelling variants (Hebrew + transliterated) to
# a canonical town name, then look up a preference weight. Unknown towns are
# dropped (weight 0 => not a match) since the user only cares about these two.
_TOWN_ALIASES: dict[str, str] = {
    "פרדס חנה": "Pardes Hanna",
    "פרדס חנה כרכור": "Pardes Hanna",
    "פרדס חנה-כרכור": "Pardes Hanna",
    "כרכור": "Pardes Hanna",
    "pardes hana": "Pardes Hanna",
    "pardes hanna": "Pardes Hanna",
    "pardes hana-karkur": "Pardes Hanna",
    "karkur": "Pardes Hanna",
    "חריש": "Harish",
    "harish": "Harish",
}

TOWN_WEIGHTS: dict[str, float] = {
    "Pardes Hanna": 1.0,
    "Harish": 0.6,
}

_PENTHOUSE_KEYWORDS = ("פנטהאוז", "penthouse")
_GARDEN_KEYWORDS = ("גינה", "דירת גן", "garden")
_GROUND_FLOOR_KEYWORDS = ("קרקע", "ground floor")
_NEW_KEYWORDS = ("חדש", "חדשה", "new", "בבניה", "יד ראשונה")
_RENOVATED_KEYWORDS = ("משופצת", "משופץ", "renovated", "שופצה")


def normalize_town(raw: Optional[str]) -> Optional[str]:
    if not raw:
        return None
    key = raw.strip().lower()
    # try exact (case/space-insensitive) match against aliases (Hebrew keys are
    # compared as-is since .lower() is a no-op on Hebrew characters)
    for alias, canonical in _TOWN_ALIASES.items():
        if alias.lower() == key or alias in raw:
            return canonical
    return None


def _contains_any(text: str, keywords: tuple[str, ...]) -> bool:
    return any(kw in text for kw in keywords)


def infer_layout_flags(listing: Listing) -> None:
    """Fill is_penthouse/has_garden/is_ground_floor from structured fields,
    falling back to keyword detection in title/description/floor."""
    text = " ".join(filter(None, [listing.title, listing.description, listing.floor or ""]))

    if not listing.is_penthouse:
        listing.is_penthouse = _contains_any(text, _PENTHOUSE_KEYWORDS)
    if not listing.has_garden:
        listing.has_garden = _contains_any(text, _GARDEN_KEYWORDS)
    if not listing.is_ground_floor:
        floor_text = (listing.floor or "").strip()
        listing.is_ground_floor = (
            floor_text in ("0", "קרקע") or _contains_any(text, _GROUND_FLOOR_KEYWORDS)
        )


def infer_condition(listing: Listing) -> str:
    if listing.condition in ("new", "renovated"):
        return listing.condition
    text = " ".join(filter(None, [listing.title, listing.description]))
    if _contains_any(text, _NEW_KEYWORDS):
        return "new"
    if _contains_any(text, _RENOVATED_KEYWORDS):
        return "renovated"
    return "unknown"


def freshness_score(posted_utc: Optional[str]) -> float:
    """1.0 if posted <=2 days ago, linearly decaying to 0 by 30 days, 0 if unknown."""
    if not posted_utc:
        return 0.0
    try:
        posted = datetime.fromisoformat(posted_utc.replace("Z", "+00:00"))
    except ValueError:
        return 0.0
    if posted.tzinfo is None:
        posted = posted.replace(tzinfo=timezone.utc)
    age_days = (datetime.now(timezone.utc) - posted).total_seconds() / 86400
    if age_days <= 2:
        return 1.0
    if age_days >= 30:
        return 0.0
    return max(0.0, 1.0 - (age_days - 2) / 28)


def evaluate(listing: Listing, criteria: CriteriaState) -> tuple[bool, float]:
    """Return (is_match, match_score). Mutates listing's inferred fields in place."""
    listing.town = normalize_town(listing.town) or listing.town
    infer_layout_flags(listing)
    listing.condition = infer_condition(listing)

    if listing.rooms is None or not (criteria.rooms_min <= listing.rooms <= criteria.rooms_max):
        return False, 0.0
    if listing.price_ils is None or not (criteria.price_min <= listing.price_ils <= criteria.price_max):
        return False, 0.0

    layout_ok = listing.is_penthouse or (listing.is_ground_floor and listing.has_garden)
    if not layout_ok:
        return False, 0.0

    if listing.condition not in ("new", "renovated"):
        return False, 0.0

    town_weight = TOWN_WEIGHTS.get(listing.town or "", 0.0)
    if town_weight <= 0.0:
        return False, 0.0

    freshness = freshness_score(listing.posted_utc)
    price_span = max(criteria.price_max - criteria.price_min, 1)
    price_fit = max(0.0, 1.0 - abs(listing.price_ils - 6000) / price_span)

    match_score = round(0.5 * town_weight + 0.3 * freshness + 0.2 * price_fit, 4)
    return True, match_score
