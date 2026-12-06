"""Bring the state files up to date from ESPN: scoreboards, then box scores of finished games."""

from __future__ import annotations

import datetime as dt
import logging
import os
from collections import defaultdict
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

from nba_predictor import config, store
from nba_predictor.ingest import espn, parse

log = logging.getLogger(__name__)
WORKERS = int(os.environ.get("ESPN_WORKERS", 8))  # requests in flight; the rate limiter still caps the total


def _scoreboard_ttl(day: dt.date, today: dt.date) -> float | None:
    if day < today - dt.timedelta(days=2):
        return espn.FOREVER  # long finished
    if day <= today + dt.timedelta(days=1):
        return 90  # live or about to be
    return 3600


def season_calendar(season: int, today: dt.date) -> list[dt.date]:
    """All game dates of a season, from the calendar on a mid-season scoreboard."""
    probe = dt.date(season, 1, 15)
    ttl = espn.FOREVER if season < config.today_et().year or probe < today - dt.timedelta(days=200) else 86400
    return parse.calendar_dates(espn.scoreboard(probe, ttl_seconds=ttl))


def sync_days(games: pd.DataFrame, days: Iterable[dt.date], today: dt.date | None = None) -> pd.DataFrame:
    today = today or config.today_et()
    days = sorted(set(days))

    def fetch(day: dt.date) -> list[dict]:
        try:
            return parse.parse_scoreboard(espn.scoreboard(day, _scoreboard_ttl(day, today)), day)
        except Exception as exc:  # one bad day must not stop the rest
            log.warning("scoreboard %s failed: %s", day, exc)
            return []

    with ThreadPoolExecutor(WORKERS) as pool:
        results = list(pool.map(fetch, days))
    rows = [r for day_rows in results for r in day_rows]
    return store.upsert_games(games, rows)


def fetch_missing_boxes(games: pd.DataFrame, seasons: Iterable[int] | None = None, limit: int | None = None,
                        since: dt.date | None = None) -> int:
    """Download box scores for finished games that don't have one yet, updating `games`
    in place and appending to box/{season}.csv. Returns the number of games filled.
    `since` skips older games: a few historical games never get a box score from ESPN,
    and the tick shouldn't ask for them again on every run."""
    todo = games[(games["state"] == "post") & games["completed"] & ~games["has_box"]]
    if since is not None:
        todo = todo[todo["date"] >= since.isoformat()]
    if seasons is not None:
        todo = todo[todo["season"].astype(int).isin(list(seasons))]
    todo = todo.sort_values("date")
    if limit is not None:
        todo = todo.head(limit)
    if todo.empty:
        return 0

    def fetch(row) -> tuple[str, dict | None]:
        try:
            return row.game_id, espn.summary(row.game_id, ttl_seconds=espn.SUMMARY_TTL["post"])
        except Exception as exc:
            log.warning("summary %s failed: %s", row.game_id, exc)
            return row.game_id, None

    by_season: dict[int, list[dict]] = defaultdict(list)
    filled = 0
    rows = list(todo.itertuples(index=False))
    with ThreadPoolExecutor(WORKERS) as pool:
        for (game_id, summary), row in zip(pool.map(fetch, rows), rows):
            if not summary:
                continue
            teams = parse.parse_team_box(summary)
            players = parse.parse_player_box(summary, game_id, row.date)
            home, away = teams.get(str(row.home_id)), teams.get(str(row.away_id))
            if not home or not away or not players:
                log.warning("summary %s has no box score yet", game_id)
                continue
            store.set_team_box(games, game_id, home, away)
            by_season[int(row.season)].extend(players)
            filled += 1
    for season, season_rows in by_season.items():
        store.append_box(season, season_rows)
    return filled


def sync_past_standings(seasons: Iterable[int]) -> dict[int, list[dict]]:
    """Final standings of finished seasons: stored after the first fetch, so ESPN is asked once per season."""
    out = {}
    for season in seasons:
        stored = store.load_past_standings(season)
        if stored is None:
            try:
                stored = parse.parse_standings(espn.standings(ttl_seconds=None, season=season))
            except Exception as exc:  # a missing table must not stop the tick
                log.warning("standings for %s failed: %s", season, exc)
                continue
            if sorted(len(c["teams"]) for c in stored) != [15, 15]:
                log.warning("standings for %s look incomplete; not stored", season)
                continue
            store.save_past_standings(season, stored)
        out[season] = stored
    return out
