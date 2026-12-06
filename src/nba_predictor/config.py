"""Paths, team table and tuned parameters.

Everything the pipeline reads or writes lives under four folders, each overridable
by an environment variable so GitHub Actions (and tests) can point them elsewhere:

- STATE_DIR: the `data` branch, checked out as a worktree. Append-only text files
  (games, box scores, injury snapshots, locked predictions). The record of truth.
- CACHE_DIR: raw/slimmed ESPN responses. Disposable; speeds up local backfills.
- SITE_DATA_DIR: JSON the website reads. Regenerated on every export.
- CONFIG_DIR: hand-written tables (teams/arenas) and tuned model parameters.
"""

from __future__ import annotations

import datetime as dt
import json
import os
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = ROOT / "config"
STATE_DIR = Path(os.environ.get("NBA_STATE_DIR", ROOT / "state"))
CACHE_DIR = Path(os.environ.get("NBA_CACHE_DIR", ROOT / "cache"))
SITE_DATA_DIR = Path(os.environ.get("NBA_SITE_DATA_DIR", ROOT / "web" / "public" / "data"))

# ESPN files NBA games under the US Eastern date, and so does everyone else.
ET = ZoneInfo("America/New_York")

# ESPN season year = the calendar year the season ends in (2026-27 -> 2027).
# 2020-21 (bubble, empty arenas) is deliberately not part of the history.
FIRST_SEASON = 2022


def season_label(season: int) -> str:
    return f"{season - 1}-{str(season)[-2:]}"


def today_et(now: dt.datetime | None = None) -> dt.date:
    now = now or dt.datetime.now(dt.UTC)
    return now.astimezone(ET).date()


@dataclass(frozen=True)
class Team:
    id: str
    abbr: str
    name: str
    short_name: str
    location: str
    color: str | None
    alt_color: str | None
    conference: str
    division: str
    lat: float
    lon: float
    altitude_m: float
    tz: str


@dataclass(frozen=True)
class Place:
    lat: float
    lon: float
    altitude_m: float
    tz: str


@cache
def _teams_doc() -> dict:
    return json.loads((CONFIG_DIR / "teams.json").read_text(encoding="utf-8"))


@cache
def teams() -> dict[str, Team]:
    """The 30 franchises keyed by ESPN team id (a string, as ESPN sends it)."""
    return {t["id"]: Team(**t) for t in _teams_doc()["teams"]}


@cache
def team_by_abbr() -> dict[str, Team]:
    return {t.abbr: t for t in teams().values()}


@cache
def neutral_cities() -> dict[str, Place]:
    return {name: Place(**p) for name, p in _teams_doc()["neutral_cities"].items()}


def is_franchise(team_id: str | int | None) -> bool:
    """False for All-Star/Rising Stars teams and anything else that isn't one of the 30."""
    return team_id is not None and str(team_id) in teams()


@cache
def params() -> dict:
    """Tuned model parameters (written by scripts/tune.py, reviewed by hand)."""
    return json.loads((CONFIG_DIR / "params.json").read_text(encoding="utf-8"))
