"""Loads config/config.yaml + .env into a plain dict. Single source of truth
for runtime configuration across the package."""
from __future__ import annotations

from pathlib import Path

import yaml
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config" / "config.yaml"


def load_config() -> dict:
    load_dotenv(BASE_DIR / ".env")
    with open(CONFIG_PATH, encoding="utf-8") as f:
        return yaml.safe_load(f)
