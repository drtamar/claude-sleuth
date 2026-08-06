"""Assembles and renders the per-run HTML report.

`build_context()` is kept separate from `render()`/`write()` on purpose: a
future notifier (Telegram push, email) can reuse the same context dict
without re-deriving report data from the DB.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from db import repository
from report.probability import estimate_match_probability

BASE_DIR = Path(__file__).resolve().parent.parent
TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"

_env = Environment(
    loader=FileSystemLoader(str(TEMPLATES_DIR)),
    autoescape=select_autoescape(["html"]),
)


def _svg_sparkline(values: list[float], width: int = 280, height: int = 60) -> str:
    if not values:
        return ""
    if len(values) == 1:
        values = values * 2
    lo, hi = min(values), max(values)
    span = (hi - lo) or 1.0
    n = len(values)
    step = width / max(n - 1, 1)
    points = []
    for i, v in enumerate(values):
        x = i * step
        y = height - ((v - lo) / span) * (height - 4) - 2
        points.append(f"{x:.1f},{y:.1f}")
    polyline = " ".join(points)
    return (
        f'<svg viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
        f'xmlns="http://www.w3.org/2000/svg" role="img" aria-label="reward trend">'
        f'<polyline points="{polyline}" fill="none" stroke="currentColor" stroke-width="2" '
        f'stroke-linecap="round" stroke-linejoin="round" />'
        f'</svg>'
    )


def _recommendations(conn: sqlite3.Connection, run_id: int, matching_count: int) -> list[str]:
    recs: list[str] = []
    since_run_id = max(run_id - 5, 1)
    for a in repository.adaptations_since(conn, since_run_id):
        recs.append(f"[{a['adaptation_type']}] {a['reason']} ({a['old_value']} -> {a['new_value']})")

    if matching_count == 0:
        recs.append(
            "No current matches — consider widening the price band or condition "
            "keywords once a few more runs of history accumulate."
        )

    harish_events = repository.match_events_in_window(conn, 60, town="Harish")
    ph_events = repository.match_events_in_window(conn, 60, town="Pardes Hanna")
    if len(harish_events) > 0 and len(ph_events) == 0:
        recs.append(
            "Matches have only come from Harish so far, none from Pardes Hanna — "
            "the source mix may be under-covering Pardes Hanna; consider running "
            "source discovery again or adding sources manually."
        )
    return recs


def build_context(conn: sqlite3.Connection, run_id: int) -> dict:
    run = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
    matching = repository.current_matching_listings(conn)
    recent_runs = list(reversed(repository.recent_runs(conn, limit=14)))  # oldest -> newest
    reward_values = [r["reward_total"] or 0.0 for r in recent_runs]

    since_run_id = max(run_id - 5, 1)
    candidates = repository.candidates_since(conn, since_run_id)
    promoted = [c for c in candidates if c["trial_status"] == "promoted"]
    rejected = [c for c in candidates if c["trial_status"] == "rejected"]
    pending_manual = [
        c for c in candidates
        if c["kind"] in ("facebook_group", "telegram_channel") and c["trial_status"] == "pending"
    ]

    overall_prob = estimate_match_probability(conn)
    ph_prob = estimate_match_probability(conn, town="Pardes Hanna")
    harish_prob = estimate_match_probability(conn, town="Harish")

    return {
        "run": run,
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "matching_listings": matching,
        "reward_history": recent_runs,
        "reward_sparkline_svg": _svg_sparkline(reward_values),
        "promoted_sources": promoted,
        "rejected_sources": rejected,
        "pending_manual_sources": pending_manual,
        "overall_probability": overall_prob,
        "ph_probability": ph_prob,
        "harish_probability": harish_prob,
        "recommendations": _recommendations(conn, run_id, len(matching)),
    }


def render(context: dict) -> str:
    template = _env.get_template("report.html.j2")
    return template.render(**context)


def write(html: str, run_id: int, output_dir: str = "data/reports") -> Path:
    out_dir = BASE_DIR / output_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    path = out_dir / f"report_{timestamp}_run{run_id}.html"
    path.write_text(html, encoding="utf-8")
    latest = out_dir / "latest.html"
    latest.write_text(html, encoding="utf-8")
    return path
