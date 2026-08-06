# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- New `real_estate_agent/` subsystem — a local, self-evolving real-estate scouting agent for Israel, designed to run twice daily via Termux + cron on Android. Scrapes Yad2 and Madlan (Facebook/Telegram scrapers included, pending on-device login setup), scores listings against a configurable criteria profile (rooms, price, penthouse/garden layout, condition, town preference), and persists every run to a local SQLite database.
- Reinforcement-learning-style feedback loop: a per-source UCB1 bandit prioritizes which sources get scraped first/most often, a reward function scores each run on match quality/freshness/block-avoidance/efficiency, and a rule-based meta-controller adapts the price band, scrape delays, and source health from accumulated reward history.
- Source discovery pipeline that periodically searches for new Israeli real-estate sources, trials candidates, and promotes/demotes them based on results.
- Playwright + stealth anti-detection layer: persistent browser contexts, UA/fingerprint rotation, randomized human-like delays and scrolling/mouse behavior.
- HTML report generated each run: current matches, newly discovered sources, reward score + trend, a statistical estimate of match probability within 2 weeks, and recommendations.

## [1.0.0] — 2026-04-07

### Added
- Initial release of Claude Sleuth — OSINT skill for journalists and investigators
- Core dependency stack: `requests`, `httpx`, `aiohttp`, `beautifulsoup4`, `pandas`, `rich`
- Optional dependency groups: `identity`, `social`, `network`, `corporate`, `sanctions`, `geo`, `nlp`, `graph`, `archiving`, `documents`, `reporting`, `entity_resolution`
- CLI entry points: `sleuth-setup`, `sleuth-task`, `sleuth-template`
- MCP server integration via `server/` module
- Skill definitions via `skills/` module
- Full `pyproject.toml` build configuration with `setuptools`
- MIT License
- README with architecture diagram, installation guide, and tool inventory
