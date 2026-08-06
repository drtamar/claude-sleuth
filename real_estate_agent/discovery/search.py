"""Source discovery: periodically search for new Israeli real-estate sources
and register them as trial candidates. Actual trialing happens in
discovery/trial.py — this module is just query generation + candidate intake.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import tldextract
import yaml

from core.models import utcnow_iso
from db import repository
from discovery.search_backends import get_backend

CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"


def load_discovery_queries() -> dict:
    with open(CONFIG_DIR / "discovery_queries.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def build_queries(queries_cfg: dict) -> list[str]:
    towns = queries_cfg.get("towns", [])
    intents = queries_cfg.get("intents", [])
    return [f"{town} {intent}" for town in towns for intent in intents]


def classify_kind(url: str) -> str:
    if "facebook.com/groups" in url:
        return "facebook_group"
    if "t.me/" in url or "telegram.me/" in url:
        return "telegram_channel"
    return "site"


def is_due(conn: sqlite3.Connection, interval_days: int) -> bool:
    last = repository.get_discovery_state(conn)
    if not last:
        return True
    try:
        last_dt = datetime.fromisoformat(last.replace("Z", "+00:00"))
    except ValueError:
        return True
    return datetime.now(timezone.utc) - last_dt >= timedelta(days=interval_days)


async def run_discovery_pass(conn: sqlite3.Connection, cfg: dict) -> int:
    """Returns the number of new candidates inserted. No-ops if not yet due."""
    discovery_cfg = cfg.get("discovery", {})
    interval_days = discovery_cfg.get("interval_days", 7)
    if not is_due(conn, interval_days):
        return 0

    queries_cfg = load_discovery_queries()
    denylist = {d.lower() for d in queries_cfg.get("denylist_domains", [])}
    backend = get_backend(discovery_cfg.get("search_backend", "duckduckgo_html"))

    known_domains: set[str] = set()
    for source in repository.get_all_sources(conn):
        ext = tldextract.extract(source.url_or_handle)
        if ext.registered_domain:
            known_domains.add(ext.registered_domain.lower())

    inserted = 0
    for query in build_queries(queries_cfg):
        try:
            results = await backend.search(query, max_results=10)
        except Exception:
            continue  # discovery is best-effort; one failed query shouldn't kill the pass
        for result in results:
            ext = tldextract.extract(result.url)
            domain = ext.registered_domain.lower() if ext.registered_domain else ""
            if not domain or domain in denylist or domain in known_domains:
                continue
            kind = classify_kind(result.url)
            candidate_id = repository.insert_discovery_candidate(
                conn, domain_or_handle=domain, url=result.url, kind=kind, query=query,
            )
            if candidate_id is not None:
                known_domains.add(domain)
                inserted += 1

    repository.set_discovery_state(conn, utcnow_iso())
    return inserted
