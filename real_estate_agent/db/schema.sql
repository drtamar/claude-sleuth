-- Real Estate Scouting Agent -- local SQLite schema.
-- One file, applied idempotently via db/connection.py:init_db().

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS sources (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  kind TEXT NOT NULL CHECK(kind IN ('site', 'facebook_group', 'telegram_channel')),
  url_or_handle TEXT NOT NULL UNIQUE,
  status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('trial', 'active', 'reduced_cadence', 'dropped')),
  discovered_via TEXT NOT NULL DEFAULT 'seed',   -- 'seed' | 'discovery'
  consecutive_failures INTEGER NOT NULL DEFAULT 0,
  block_signal_count_trailing INTEGER NOT NULL DEFAULT 0,
  added_utc TEXT NOT NULL,
  last_scraped_utc TEXT,
  last_success_utc TEXT,
  notes TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS bandit_state (
  source_id INTEGER PRIMARY KEY REFERENCES sources(id) ON DELETE CASCADE,
  pulls INTEGER NOT NULL DEFAULT 0,
  reward_sum REAL NOT NULL DEFAULT 0.0,
  reward_sq_sum REAL NOT NULL DEFAULT 0.0,
  last_updated_utc TEXT
);

CREATE TABLE IF NOT EXISTS runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  started_utc TEXT NOT NULL,
  finished_utc TEXT,
  duration_s REAL,
  sources_attempted INTEGER NOT NULL DEFAULT 0,
  sources_succeeded INTEGER NOT NULL DEFAULT 0,
  listings_found_total INTEGER NOT NULL DEFAULT 0,
  listings_new INTEGER NOT NULL DEFAULT 0,
  listings_matching INTEGER NOT NULL DEFAULT 0,
  new_sources_discovered INTEGER NOT NULL DEFAULT 0,
  block_events INTEGER NOT NULL DEFAULT 0,
  reward_total REAL,
  reward_breakdown_json TEXT,
  criteria_snapshot_json TEXT,
  status TEXT NOT NULL DEFAULT 'in_progress' CHECK(status IN ('in_progress', 'complete', 'failed'))
);

CREATE TABLE IF NOT EXISTS source_visits (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
  source_id INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
  started_utc TEXT NOT NULL,
  finished_utc TEXT,
  status TEXT CHECK(status IN ('success', 'partial', 'blocked', 'error', 'timeout')),
  listings_found INTEGER NOT NULL DEFAULT 0,
  listings_new INTEGER NOT NULL DEFAULT 0,
  listings_matching INTEGER NOT NULL DEFAULT 0,
  response_time_ms INTEGER,
  delay_used_s REAL,
  user_agent TEXT,
  reward REAL,
  error_message TEXT
);

CREATE TABLE IF NOT EXISTS listings (
  id TEXT PRIMARY KEY,                 -- sha256(source_id || external_id or normalized url)
  source_id INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
  external_id TEXT,
  url TEXT NOT NULL,
  title TEXT,
  price_ils INTEGER,
  rooms REAL,
  floor TEXT,
  is_penthouse INTEGER NOT NULL DEFAULT 0,
  has_garden INTEGER NOT NULL DEFAULT 0,
  is_ground_floor INTEGER NOT NULL DEFAULT 0,
  town TEXT,
  neighborhood TEXT,
  sqm REAL,
  condition TEXT,                       -- 'new' | 'renovated' | 'other' | 'unknown'
  description TEXT,
  image_urls_json TEXT NOT NULL DEFAULT '[]',
  posted_utc TEXT,
  first_seen_utc TEXT NOT NULL,
  last_seen_utc TEXT NOT NULL,
  is_match INTEGER NOT NULL DEFAULT 0,
  match_score REAL NOT NULL DEFAULT 0.0,
  status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active', 'expired', 'removed')),
  raw_json TEXT
);

CREATE INDEX IF NOT EXISTS idx_listings_source ON listings(source_id);
CREATE INDEX IF NOT EXISTS idx_listings_is_match ON listings(is_match);
CREATE INDEX IF NOT EXISTS idx_listings_town ON listings(town);

CREATE TABLE IF NOT EXISTS match_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  listing_id TEXT NOT NULL REFERENCES listings(id) ON DELETE CASCADE,
  run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
  detected_utc TEXT NOT NULL,
  match_score REAL,
  town TEXT
);

CREATE INDEX IF NOT EXISTS idx_match_events_detected ON match_events(detected_utc);
CREATE INDEX IF NOT EXISTS idx_match_events_town ON match_events(town);

CREATE TABLE IF NOT EXISTS criteria_state (
  id INTEGER PRIMARY KEY CHECK (id = 1),   -- singleton row
  price_min INTEGER NOT NULL,
  price_max INTEGER NOT NULL,
  rooms_min REAL NOT NULL,
  rooms_max REAL NOT NULL,
  delay_min_s REAL NOT NULL,
  delay_max_s REAL NOT NULL,
  updated_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS discovery_candidates (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  domain_or_handle TEXT NOT NULL UNIQUE,
  url TEXT NOT NULL,
  kind TEXT NOT NULL CHECK(kind IN ('site', 'facebook_group', 'telegram_channel')),
  discovered_utc TEXT NOT NULL,
  discovery_query TEXT,
  trial_status TEXT NOT NULL DEFAULT 'pending' CHECK(trial_status IN ('pending', 'trialing', 'promoted', 'rejected')),
  trial_visits INTEGER NOT NULL DEFAULT 0,
  trial_relevant_listings INTEGER NOT NULL DEFAULT 0,
  trial_result_json TEXT,
  rejected_reason TEXT
);

CREATE TABLE IF NOT EXISTS adaptation_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
  timestamp_utc TEXT NOT NULL,
  adaptation_type TEXT NOT NULL,   -- 'delay_range' | 'price_band' | 'source_drop' | 'ua_rotation'
  old_value TEXT,
  new_value TEXT,
  reason TEXT
);

CREATE TABLE IF NOT EXISTS discovery_state (
  id INTEGER PRIMARY KEY CHECK (id = 1),   -- singleton row
  last_discovery_run_utc TEXT
);
