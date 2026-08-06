# Real Estate Scouting Agent

A local, self-evolving agent that scouts Israeli rental listings for a specific
apartment profile, runs twice daily via Termux + cron on Android, and gets
better at it over time using a reward-driven feedback loop over its own run
history. Separate and unrelated to the `claude-sleuth` OSINT skill elsewhere
in this repo — its own dependencies, its own local SQLite database, no shared
code beyond living in the same git repo.

**Default search profile** (edit in `config/config.yaml`): 4–5 room apartments,
new or renovated, penthouse OR ground-floor-with-garden, ~6000 ILS/month,
strongly preferring Pardes Hanna over Harish.

## How it works

1. **Scrape**, in priority order decided by a per-source [UCB1 bandit](rl/bandit.py)
   (`sources` table) — Yad2 and Madlan out of the box; Facebook groups and
   Telegram channels once you complete their one-time logins (see below).
2. **Match** each listing against current criteria (`core/criteria.py`) and
   persist everything to a local SQLite DB (`data/agent.db`).
3. **Score** the run: a per-visit reward feeds the bandit, a per-run reward
   feeds the report's trend chart and a rule-based meta-controller
   (`rl/adapters.py`) that widens/tightens the price band, widens scrape
   delays after blocks, and drops chronically-failing sources.
4. **Discover** new sources periodically (`discovery/`): searches the web for
   Israeli real-estate sources near Pardes Hanna/Harish, trials candidates,
   promotes ones that look like real listings pages, and surfaces
   login-gated candidates (Facebook groups, Telegram channels) for you to add
   manually.
5. **Report**: writes `data/reports/latest.html` — current matches, reward
   trend, newly discovered sources, a statistical estimate of match
   probability within 2 weeks, and recommendations.

Each of the above is documented in more depth in the module docstrings
(`core/criteria.py`, `rl/bandit.py`, `rl/reward.py`, `rl/adapters.py`,
`discovery/search.py`, `report/probability.py`).

## Why proot-distro / Ubuntu chroot?

Playwright's bundled Chromium is built against glibc. Termux runs on
Android's Bionic libc, so Playwright can't launch it directly. The fix is
[proot-distro](https://github.com/termux/proot-distro): a lightweight
Debian/Ubuntu userland installed inside Termux, glibc included. All of the
Python/Playwright environment lives inside that chroot; Termux itself just
hosts `cron` and shells into the chroot to run each episode.

## Setup (on your Android phone, in Termux)

```bash
git clone <this-repo-url> ~/claude-sleuth
cd ~/claude-sleuth
bash real_estate_agent/scripts/setup_termux.sh
```

That installs `proot-distro`, `cronie`, `termux-services`, `termux-api`, and
an Ubuntu chroot. Then, **inside** the chroot:

```bash
proot-distro login ubuntu
bash ~/claude-sleuth/real_estate_agent/scripts/install_ubuntu_deps.sh ~/claude-sleuth
```

This installs Python, Playwright's shared-lib dependencies, creates a
venv, `pip install`s `requirements.txt`, and runs
`playwright install --with-deps chromium` (the actual glibc Chromium build —
this step is *why* the chroot exists).

```bash
cd ~/claude-sleuth/real_estate_agent
source .venv/bin/activate
cp .env.example .env        # fill in Telegram API creds / group URLs if using them
python3 scripts/seed_sources.py
python3 -m orchestrator.run_episode   # first run — check data/reports/latest.html
```

### Facebook (optional, one-time manual login)

Facebook groups need an authenticated session. This agent **never** automates
the login itself — you log in by hand, once, and the session cookies get
reused on every cron run:

```bash
pkg install x11-repo -y   # or install the termux-x11 companion app from F-Droid/GitHub
DISPLAY=:0 python3 scripts/facebook_login_setup.py
```

This opens a real Chromium window on-device. Log in (complete 2FA if asked),
press Enter in the terminal, done. Termux's GUI/X11 support varies by device
and Android version — if a headed browser proves unreliable, the fallback is
exporting cookies from your phone's normal mobile browser into a
Playwright-compatible `storage_state.json` at
`data/browser_state/facebook.json` (format: Playwright's
[`storage_state`](https://playwright.dev/python/docs/api/class-browsercontext#browser-context-storage-state)
schema) — validate this path on your own device, it hasn't been exercised
end-to-end here.

Then add your group URLs to `.env` (`FACEBOOK_GROUP_URLS=...`) and re-run
`scripts/seed_sources.py`.

### Telegram (optional, one-time API login)

Create an app at [my.telegram.org](https://my.telegram.org) → API development
tools, then:

```bash
python3 scripts/telegram_login_setup.py
```

Enter the API ID/hash, your phone number, and the login code Telegram texts
you. Add `TELEGRAM_API_ID` / `TELEGRAM_API_HASH` / `TELEGRAM_PHONE` /
`TELEGRAM_TARGETS` (comma-separated channel/group usernames you're already a
member of) to `.env`, then re-run `scripts/seed_sources.py`.

## Cron (twice daily)

Back in **Termux** (not the chroot):

```bash
chmod +x real_estate_agent/scripts/cron_wrapper.sh
crontab -e
```

Add:

```
0 7,19 * * * /data/data/com.termux/files/home/claude-sleuth/real_estate_agent/scripts/cron_wrapper.sh
```

`cron_wrapper.sh` shells into the chroot and runs one episode; logs go to
`~/re_agent_cron.log`. Edit the `REPO_DIR_IN_CHROOT` variable in that script
if you cloned somewhere other than `/root/claude-sleuth` inside the chroot.

**Android Doze/battery optimization can delay or skip cron runs.** If runs
are unreliable: disable battery optimization for Termux in Android Settings,
keep Termux's notification pinned (prevents the OS from killing the
background service), and/or use `termux-wake-lock`/`termux-wake-unlock`
(already wrapped into `cron_wrapper.sh`). `termux-job-scheduler` is a
documented alternative to `crond` if timing remains unreliable on your
device.

## Configuration

- `config/config.yaml` — search criteria, delay ranges, RL weights, discovery
  cadence, proxy stub (unused in v1 — see below).
- `config/discovery_queries.yaml` — search query templates + domain denylist
  for source discovery.
- `.env` (from `.env.example`) — Telegram API credentials, Facebook group
  URLs, Telegram targets.

No residential proxy support in v1 — `config.yaml`'s `proxy.enabled: false`
is a pluggable seam for later, not wired to any rotation logic. Anti-detection
currently relies on stealth patches (`playwright-stealth`), UA/fingerprint
rotation, persistent sessions, and randomized human-like delays/behavior —
see `stealth/browser.py` and `stealth/human_behavior.py`.

## What's implemented vs. what needs on-device validation

Implemented and unit-tested without needing a live browser: SQLite schema/
repository, matching logic, the UCB1 bandit, reward formulas, the
meta-controller, and the Gamma-Poisson probability estimator (`pytest tests/`).

Implemented but **not** exercised against the real internet from this
sandbox (no live browser, no real Termux/Android, no Facebook/Telegram
credentials available here) — validate these on your device:
- Live scraping against Yad2/Madlan's actual current markup (`scrapers/yad2.py`,
  `scrapers/madlan.py` — both parse an embedded JSON blob first, with an
  HTML-heuristic fallback, since exact DOM/JSON shapes can't be confirmed
  from this sandbox and do drift over time). If Pardes Hanna/Harish results
  look thin after a real run, check `sources.yad2.extra_params` /
  `sources.madlan.city_slugs` in `config.yaml` against what the live sites
  actually expect.
- The Facebook/Telegram scrapers and their login-setup scripts.
- proot-distro + Playwright installation on your specific device.
- Cron timing under Android's Doze/battery management.

## Out of scope for this version

X/Reddit/forum scrapers, real proxy rotation, notification channels beyond
the local HTML report (Telegram/email push), LLM-assisted extraction for
oddly-structured discovered sites, richer contextual bandit variants.

## Tests

```bash
cd real_estate_agent
pip install -r requirements.txt   # or just: pip install pytest pyyaml python-dateutil
pytest tests/
```
