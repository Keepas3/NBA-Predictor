"""Past seasons: playoff finishes, final standings fetched once, and the seasons/ export."""

import json

import pandas as pd

from nba_predictor import config, store
from nba_predictor.export import site
from nba_predictor.ingest import espn, sync
from nba_predictor.store import GAME_COLUMNS

TEAMS = sorted(config.teams())


def _game(gid, date, season_type, home, away, home_pts, away_pts, season=2025):
    row = {c: None for c in GAME_COLUMNS}
    row.update(game_id=gid, season=season, season_type=season_type, date=date, tip_utc=f"{date}T23:00:00+00:00", state="post",
               completed=True, home_id=home, away_id=away, home_pts=home_pts, away_pts=away_pts, periods=4, neutral=False, has_box=True)
    return row


def _playoffs() -> pd.DataFrame:
    """Team 0 sweeps four rounds; team 1 wins a play-in game and goes out in round 1; team 9 loses its play-in game."""
    champ, rows, n = TEAMS[0], [], 0
    for rnd, opp in enumerate(TEAMS[1:5]):
        for k in range(4):
            n += 1
            rows.append(_game(f"p{n}", f"2025-05-{rnd * 5 + k + 1:02d}", 3, champ, opp, 110, 100))
    rows.append(_game("pi1", "2025-04-15", 5, TEAMS[1], TEAMS[9], 105, 99))
    rows.append(_game("r1", "2025-04-01", 2, TEAMS[0], TEAMS[9], 120, 90))
    return pd.DataFrame(rows)[GAME_COLUMNS]


def test_playoff_finish():
    finish = site._playoff_finish(_playoffs())
    abbr = lambda i: config.teams()[TEAMS[i]].abbr  # noqa: E731
    assert finish[abbr(0)] == "Champion"
    assert finish[abbr(1)] == "Lost 1st round"  # the play-in winner's playoff exit wins over the play-in
    assert finish[abbr(9)] == "Lost play-in"
    assert abbr(20) not in finish  # missed everything


def _standings_feed(n_east=15, n_west=15):
    def conf(name, n):
        return {"name": name, "standings": {"entries": [
            {"team": {"abbreviation": f"{name[0]}{i}", "displayName": f"{name} {i}"},
             "stats": [{"name": "playoffSeed", "displayValue": str(n - i)}, {"name": "wins", "displayValue": str(50 - i)}]}
            for i in range(n)]}}
    return {"children": [conf("East", n_east), conf("West", n_west)]}


def test_past_standings_are_fetched_once(monkeypatch):
    calls = []
    monkeypatch.setattr(espn, "standings", lambda ttl_seconds=None, season=None: calls.append(season) or _standings_feed())
    first = sync.sync_past_standings([2024, 2025])
    assert calls == [2024, 2025] and store.standings_path(2025).exists()
    assert first[2025][0]["teams"][0]["seed"] == "1"  # best seed first
    again = sync.sync_past_standings([2024, 2025])
    assert calls == [2024, 2025] and again == first  # served from the state folder


def test_incomplete_standings_are_not_stored(monkeypatch):
    monkeypatch.setattr(espn, "standings", lambda ttl_seconds=None, season=None: _standings_feed(15, 9))
    assert sync.sync_past_standings([2024]) == {}
    assert not store.standings_path(2024).exists()


def test_archive_export(tmp_path):
    games = _playoffs()
    page = {"id": "a1", "name": "Some Player", "pos": "G",
            "seasons": [{"season": 2025, "label": "2024-25", "teams": ["BOS", "LAL"], "gp": 10, "pts": 12.5}],
            "playoffs": [{"season": 2025, "label": "2024-25", "teams": ["LAL"], "gp": 5, "pts": 15.0}]}
    conferences = [{"name": "East", "teams": [{"abbr": config.teams()[TEAMS[0]].abbr, "seed": "1"}]}]
    site._archive(tmp_path, games, 2027, {"a1": page}, {2025: conferences})
    index = json.loads((tmp_path / "seasons" / "index.json").read_text())
    assert index["current"] == 2027 and index["seasons"][0]["label"] == "2024-25" and index["seasons"][0]["playoffs"]
    played = json.loads((tmp_path / "seasons" / "2025" / "games.json").read_text())["games"]
    assert len(played) == len(games) and played[0]["date"] <= played[-1]["date"]
    assert played[0]["tip"] == f"{played[0]['date']}T23:00:00+00:00"  # the tip-off time, for the day pages
    row = json.loads((tmp_path / "seasons" / "2025" / "standings.json").read_text())["conferences"][0]["teams"][0]
    assert row["playoffs"] == "Champion" and row["next"] is None and row["form"][-1]["result"] == "W"
    players = json.loads((tmp_path / "seasons" / "2025" / "players.json").read_text())["players"]
    assert players == [{"id": "a1", "name": "Some Player", "team": "LAL", "teams": ["BOS", "LAL"], "pos": "G", "gp": 10, "pts": 12.5}]
    playoffs = json.loads((tmp_path / "seasons" / "2025" / "playoffs.json").read_text())["players"]
    assert playoffs == [{"id": "a1", "name": "Some Player", "team": "LAL", "teams": ["LAL"], "pos": "G", "gp": 5, "pts": 15.0}]


def test_compact_log_rows():
    played = {"id": "g1", "date": "2025-01-02", "opp": "BOS", "home": True, "result": "W", "score": "110-100", "starter": False,
              "type": 2, "playoffs": False, "has_page": False, "min": 31, "pts": 22, "reb": 5, "ast": 7, "stl": 1, "blk": 0,
              "tov": 3, "pf": 2, "fg": "8-15", "tp": "2-6", "ft": "4-4", "pm": -3}
    row = site._compact_log_row(played)
    assert len(row) == len(site.LOG_COLUMNS) and dict(zip(site.LOG_COLUMNS, row))["pts"] == 22
    assert row[3] == 1 and row[6] == 0  # home and starter as 1/0
    sat = {k: played[k] for k in ("id", "date", "opp", "home", "result", "score", "starter", "type")} | {"dnp": "Rest"}
    assert site._compact_log_row(sat) == ["g1", "2025-01-02", "BOS", 1, "W", "110-100", 0, 2, "Rest"]
