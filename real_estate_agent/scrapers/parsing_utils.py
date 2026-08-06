"""Shared parsing helpers: price/rooms extraction from free text, and a
generic recursive JSON-blob scanner for Next.js-style embedded page data
(many Israeli listing sites, including Yad2, hydrate from a
`<script id="__NEXT_DATA__" type="application/json">` blob rather than
server-rendering plain HTML tables).

Site DOM/JSON shapes drift over time and can't be verified live from this
sandbox — every extractor here is defensive (returns None/[] rather than
raising) and layered with an HTML-heuristic fallback so a structural change
degrades parsing quality instead of crashing a whole run.
"""
from __future__ import annotations

import json
import re
from typing import Any, Iterator, Optional

PRICE_RE = re.compile(r'₪\s?([\d,]{3,7})|([\d,]{3,7})\s?ש"ח')
ROOMS_RE = re.compile(r'(\d+(?:\.\d+)?)\s*חדרים')
SQM_RE = re.compile(r'(\d{2,4})\s*מ"ר')

_LISTING_KEY_HINTS = {"price", "rooms", "roomscount", "room_num", "floor", "address", "city"}


def extract_price(text: str) -> Optional[int]:
    if not text:
        return None
    m = PRICE_RE.search(text)
    if not m:
        return None
    digits = (m.group(1) or m.group(2) or "").replace(",", "")
    return int(digits) if digits.isdigit() else None


def extract_rooms(text: str) -> Optional[float]:
    if not text:
        return None
    m = ROOMS_RE.search(text)
    return float(m.group(1)) if m else None


def extract_sqm(text: str) -> Optional[float]:
    if not text:
        return None
    m = SQM_RE.search(text)
    return float(m.group(1)) if m else None


def find_next_data_json(html: str) -> Optional[dict]:
    """Extract and parse a Next.js `__NEXT_DATA__` (or similarly-shaped) JSON blob."""
    m = re.search(
        r'<script[^>]+id=["\']__NEXT_DATA__["\'][^>]*>(.*?)</script>', html, re.DOTALL
    )
    if not m:
        return None
    try:
        return json.loads(m.group(1))
    except (json.JSONDecodeError, ValueError):
        return None


def find_all_json_ld(html: str) -> list[dict]:
    blobs = []
    for m in re.finditer(
        r'<script[^>]+type=["\']application/(?:ld\+json|json)["\'][^>]*>(.*?)</script>',
        html, re.DOTALL,
    ):
        try:
            data = json.loads(m.group(1))
        except (json.JSONDecodeError, ValueError):
            continue
        blobs.append(data)
    return blobs


def iter_listing_like_dicts(obj: Any, max_depth: int = 12) -> Iterator[dict]:
    """Recursively walk a parsed JSON structure, yielding dicts that look like
    a single listing record (loosely: has 2+ of the hinted keys, case-insensitive)."""
    stack: list[tuple[Any, int]] = [(obj, 0)]
    while stack:
        node, depth = stack.pop()
        if depth > max_depth:
            continue
        if isinstance(node, dict):
            lowered_keys = {str(k).lower() for k in node.keys()}
            if len(lowered_keys & _LISTING_KEY_HINTS) >= 2:
                yield node
            for v in node.values():
                stack.append((v, depth + 1))
        elif isinstance(node, list):
            for item in node:
                stack.append((item, depth + 1))
