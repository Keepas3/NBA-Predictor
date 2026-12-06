"""Rate-limited, disk-cached client for ESPN's public NBA API (site.api.espn.com).

Undocumented and keyless. Checked 2026-12-03:
- /scoreboard?dates=YYYYMMDD: one ET day of games (past or future). A date range
  returns HTTP 400, so it is one call per day. `leagues[0].calendar` lists every
  game date of that season.
- /summary?event=ID: box score (per-player minutes, starter, didNotPlay, +/-) once
  played; before tip it has `injuries`, ESPN BPI in `predictor` and DraftKings
  lines in `pickcenter`. No pre-game starting lineups.
- /injuries: league-wide injury list. /teams/{id}/roster: current roster.
- apis/v2/.../standings: conference standings.
- Responses carry `Access-Control-Allow-Origin: *`, which is why the website can
  poll live scores straight from the browser.

The rate limiter and cache are the soccer-predictor's ESPN client, cut down.
Summaries are slimmed before caching (play-by-play, news and video links are
~90% of a 400 KB response and nothing here reads them).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import threading
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path

from nba_predictor import config
from nba_predictor.ingest import http_session

BASE_URL = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba"
STANDINGS_URL = "https://site.api.espn.com/apis/v2/sports/basketball/nba"
DEFAULT_MAX_PER_MINUTE = 90  # self-imposed courtesy limit; ESPN publishes none
HARD_MAX_PER_MINUTE = 150

# Cache lifetimes by game state: a finished game's box score never changes.
FOREVER = None
SUMMARY_TTL = {"post": FOREVER, "in": 30, "pre": 300}


def _max_per_minute() -> int:
    try:
        value = int(os.environ.get("ESPN_MAX_REQUESTS_PER_MINUTE", DEFAULT_MAX_PER_MINUTE))
    except ValueError:
        return DEFAULT_MAX_PER_MINUTE
    return max(1, min(HARD_MAX_PER_MINUTE, value))


class RateLimiter:
    """Blocks just long enough to stay under N requests per rolling minute (thread-safe)."""

    def __init__(self, max_per_minute: int):
        self.max_per_minute = max_per_minute
        self._stamps: deque[float] = deque()
        self._lock = threading.Lock()

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            while self._stamps and now - self._stamps[0] > 60:
                self._stamps.popleft()
            if len(self._stamps) >= self.max_per_minute:
                time.sleep(max(60 - (now - self._stamps[0]) + 0.05, 0))
            self._stamps.append(time.monotonic())


_limiter = RateLimiter(_max_per_minute())


def _cache_file(url: str, params: dict, tag: str) -> Path:
    key = hashlib.sha256(f"{url}?{sorted(params.items())}|{tag}".encode()).hexdigest()[:40]
    return config.CACHE_DIR / "espn" / key[:2] / f"{key}.json"


def get(
    url: str,
    params: dict | None = None,
    ttl_seconds: float | None = 300,
    transform: Callable[[dict], dict] | None = None,
    tag: str = "",
) -> dict:
    """GET `url` as JSON, served from disk while younger than `ttl_seconds` (None = forever).

    `transform` slims the response before it is cached and returned; `tag` must
    change whenever the transform does, so old slim copies are not reused.
    """
    params = params or {}
    path = _cache_file(url, params, tag)
    if path.exists() and (ttl_seconds is None or time.time() - path.stat().st_mtime < ttl_seconds):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass  # a half-written file from an interrupted run: fetch again
    _limiter.wait()
    response = http_session.get(url, params=params, timeout=20)
    response.raise_for_status()
    data = response.json()
    if transform is not None:
        data = transform(data)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    tmp.replace(path)
    return data


def scoreboard(day: dt.date, ttl_seconds: float | None = 300) -> dict:
    return get(f"{BASE_URL}/scoreboard", {"dates": day.strftime("%Y%m%d")}, ttl_seconds, _slim_scoreboard, "sb1")


def summary(event_id: str, ttl_seconds: float | None = 300) -> dict:
    return get(f"{BASE_URL}/summary", {"event": str(event_id)}, ttl_seconds, slim_summary, "sum1")


def injuries(ttl_seconds: float = 600) -> dict:
    return get(f"{BASE_URL}/injuries", None, ttl_seconds, _slim_injuries, "inj2")


def roster(team_id: str, ttl_seconds: float = 6 * 3600) -> dict:
    return get(f"{BASE_URL}/teams/{team_id}/roster", None, ttl_seconds, _slim_roster, "ros2")


def standings(ttl_seconds: float | None = 1800, season: int | None = None) -> dict:
    """This season's conference standings, or a past season's final ones (season = its ending year)."""
    return get(f"{STANDINGS_URL}/standings", {"season": season} if season else None, ttl_seconds)


# --- slimming ---------------------------------------------------------------------------


_LINK_ID = re.compile(r"/id/(\d+)")
_UID_ID = re.compile(r"(?<![A-Za-z])a:(\d+)")  # the athlete part of "s:40~l:46~a:4873201"


def athlete_id(a: dict | None) -> str | None:
    """ESPN's athlete id. The league-wide injury list leaves out `id`; there it is only in
    the player-card links (`.../player/_/id/4873201/...`) and sometimes the `uid` (`a:4873201`)."""
    a = a or {}
    if a.get("id"):
        return str(a["id"])
    match = _UID_ID.search(a.get("uid") or "")
    if match:
        return match.group(1)
    for link in a.get("links") or []:
        match = _LINK_ID.search(link.get("href") or "") or _UID_ID.search(link.get("href") or "")
        if match:
            return match.group(1)
    return None


def _athlete(a: dict | None) -> dict:
    a = a or {}
    return {
        "id": athlete_id(a),
        "displayName": a.get("displayName"),
        "shortName": a.get("shortName"),
        "position": {"abbreviation": (a.get("position") or {}).get("abbreviation")},
        "jersey": a.get("jersey"),
    }


def _slim_scoreboard(data: dict) -> dict:
    leagues = data.get("leagues") or [{}]
    league = leagues[0]
    events = []
    for e in data.get("events", []):
        comps = []
        for c in e.get("competitions", []):
            comps.append(
                {
                    "id": c.get("id"),
                    "date": c.get("date"),
                    "type": c.get("type"),
                    "neutralSite": c.get("neutralSite"),
                    "venue": c.get("venue"),
                    "notes": c.get("notes"),
                    "status": c.get("status"),
                    "competitors": [
                        {
                            "id": t.get("id"),
                            "homeAway": t.get("homeAway"),
                            "winner": t.get("winner"),
                            "score": t.get("score"),
                            "team": {k: (t.get("team") or {}).get(k) for k in ("id", "abbreviation", "displayName")},
                            "records": t.get("records"),
                            "linescores": t.get("linescores"),
                        }
                        for t in c.get("competitors", [])
                    ],
                }
            )
        events.append(
            {
                "id": e.get("id"),
                "date": e.get("date"),
                "name": e.get("name"),
                "shortName": e.get("shortName"),
                "season": e.get("season"),
                "status": e.get("status"),
                "competitions": comps,
            }
        )
    return {
        "leagues": [{"season": league.get("season"), "calendar": league.get("calendar")}],
        "day": data.get("day"),
        "events": events,
    }


def slim_summary(data: dict) -> dict:
    box = data.get("boxscore") or {}
    teams = [
        {"team": {"id": (t.get("team") or {}).get("id")}, "statistics": t.get("statistics", [])}
        for t in box.get("teams", [])
    ]
    players = []
    for side in box.get("players", []):
        groups = []
        for g in side.get("statistics", []):
            groups.append(
                {
                    "keys": g.get("keys"),
                    "labels": g.get("labels"),
                    "athletes": [
                        {
                            "athlete": _athlete(a.get("athlete")),
                            "starter": a.get("starter"),
                            "didNotPlay": a.get("didNotPlay"),
                            "reason": a.get("reason"),
                            "active": a.get("active"),
                            "ejected": a.get("ejected"),
                            "stats": a.get("stats"),
                        }
                        for a in g.get("athletes", [])
                    ],
                }
            )
        players.append({"team": {"id": (side.get("team") or {}).get("id")}, "statistics": groups})
    injuries = [
        {
            "team": {"id": (t.get("team") or {}).get("id")},
            "injuries": [
                {
                    "status": i.get("status"),
                    "date": i.get("date"),
                    "athlete": _athlete(i.get("athlete")),
                    "type": i.get("type"),
                    "details": i.get("details"),
                }
                for i in t.get("injuries", [])
            ],
        }
        for t in data.get("injuries", []) or []
    ]
    header = data.get("header") or {}
    comps = header.get("competitions") or [{}]
    return {
        "header": {
            "id": header.get("id"),
            "season": header.get("season"),
            "competitions": [
                {
                    "date": comps[0].get("date"),
                    "neutralSite": comps[0].get("neutralSite"),
                    "status": comps[0].get("status"),
                    "competitors": [
                        {
                            "id": c.get("id"),
                            "homeAway": c.get("homeAway"),
                            "score": c.get("score"),
                            "winner": c.get("winner"),
                            "linescores": c.get("linescores"),
                            "record": c.get("record"),
                        }
                        for c in comps[0].get("competitors", [])
                    ],
                }
            ],
        },
        "boxscore": {"teams": teams, "players": players},
        "injuries": injuries,
        "predictor": data.get("predictor"),
        "pickcenter": [
            {
                k: p.get(k)
                for k in ("provider", "details", "overUnder", "spread", "homeTeamOdds", "awayTeamOdds")
            }
            for p in (data.get("pickcenter") or [])
        ],
        "gameInfo": {"venue": ((data.get("gameInfo") or {}).get("venue") or {}).get("fullName")},
    }


def _slim_injuries(data: dict) -> dict:
    return {
        "timestamp": data.get("timestamp"),
        "injuries": [
            {
                "id": t.get("id"),
                "displayName": t.get("displayName"),
                "injuries": [
                    {
                        "id": i.get("id"),
                        "status": i.get("status"),
                        "date": i.get("date"),
                        "shortComment": i.get("shortComment"),
                        "athlete": _athlete(i.get("athlete")),
                        "type": i.get("type"),
                        "details": i.get("details"),
                    }
                    for i in t.get("injuries", [])
                ],
            }
            for t in data.get("injuries", [])
        ],
    }


def _slim_roster(data: dict) -> dict:
    return {
        "team": {"id": (data.get("team") or {}).get("id")},
        "athletes": [
            {
                **_athlete(a),
                # bio for the player pages
                "age": a.get("age"),
                "height": a.get("displayHeight"),
                "weight": a.get("displayWeight"),
                "experience": (a.get("experience") or {}).get("years"),
                "college": (a.get("college") or {}).get("shortName") or (a.get("college") or {}).get("name"),
                "headshot": bool((a.get("headshot") or {}).get("href")),
                "status": (a.get("status") or {}).get("type"),
                "injuries": [{"status": i.get("status"), "date": i.get("date")} for i in a.get("injuries", [])],
            }
            for a in data.get("athletes", [])
        ],
    }
