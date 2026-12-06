import datetime as dt

from conftest import load_fixture

from nba_predictor.ingest import espn, parse
from nba_predictor.model.ratings import possessions


def test_scoreboard_rows_from_a_finished_day():
    rows = parse.parse_scoreboard(load_fixture("scoreboard_2025-01-15.json"), dt.date(2025, 1, 15))
    assert len(rows) == 11
    knicks_sixers = next(r for r in rows if r["game_id"] == "401705127")
    assert knicks_sixers["home_id"] == "20" and knicks_sixers["away_id"] == "18"
    assert (knicks_sixers["home_pts"], knicks_sixers["away_pts"]) == (119.0, 125.0)
    assert knicks_sixers["state"] == "post" and knicks_sixers["completed"]
    assert knicks_sixers["periods"] == 5  # went to overtime
    assert knicks_sixers["season"] == 2025 and knicks_sixers["season_type"] == 2
    assert knicks_sixers["tip_utc"] == "2025-01-16T00:00:00+00:00"
    assert knicks_sixers["date"] == "2025-01-15"


def test_scoreboard_upcoming_games_have_no_score():
    rows = parse.parse_scoreboard(load_fixture("scoreboard_2026-12-03.json"), dt.date(2026, 12, 3))
    assert rows and all(r["state"] == "pre" and r["home_pts"] is None for r in rows)


def test_calendar_dates():
    days = parse.calendar_dates(load_fixture("scoreboard_2025-01-15.json"))
    assert dt.date(2025, 1, 15) in days
    assert days == sorted(days)


def test_team_box_gives_possession_inputs():
    teams = parse.parse_team_box(load_fixture("summary_final_401705127.json"))
    assert set(teams) == {"18", "20"}
    phi = teams["20"]
    for key in ("fga", "oreb", "tov", "fta"):
        assert phi[key] is not None
    assert 85 < possessions(phi["fga"], phi["oreb"], phi["tov"], phi["fta"]) < 120


def test_player_box_includes_dnps():
    rows = parse.parse_player_box(load_fixture("summary_final_401705127.json"), "401705127", "2025-01-15")
    played = [r for r in rows if not r["dnp"]]
    dnps = [r for r in rows if r["dnp"]]
    assert played and dnps
    assert all(r["min"] > 0 for r in played)
    assert all(r["min"] == 0 and r["reason"] for r in dnps)
    brunson = next(r for r in rows if r["name"] == "Jalen Brunson")
    assert brunson["pts"] == 38 and brunson["starter"] and brunson["reason"] is None
    # minutes add up to a full overtime game per team (5 players x 53 min)
    by_team = {}
    for r in played:
        by_team[r["team_id"]] = by_team.get(r["team_id"], 0) + r["min"]
    assert all(260 <= m <= 270 for m in by_team.values())


def test_pregame_benchmarks():
    pre = parse.parse_pregame(load_fixture("summary_pre_401910086.json"))
    assert pre["bpi_home"] == 0.76
    assert pre["market_spread_home"] == -10.5
    assert pre["market_total"] == 231.5
    assert pre["ml_home"] < 0 < pre["ml_away"]


def test_injury_rows():
    rows = parse.parse_injury_list(load_fixture("injuries.json"))
    assert rows
    assert all(r["team_id"] and r["status"] for r in rows)
    assert all(isinstance(r["athlete_id"], str) and r["athlete_id"].isdigit() for r in rows)


def test_athlete_id_when_espn_leaves_it_out():
    # the league-wide injury list has no athlete id; it is only in the player-card links
    raw = load_fixture("injury_athlete_raw.json")
    assert "id" not in raw
    assert espn.athlete_id(raw) == "4873201"
    assert espn.athlete_id({"uid": "s:40~l:46~a:3975"}) == "3975"
    assert espn.athlete_id({"id": 42}) == "42"
    assert espn.athlete_id({"displayName": "Nobody"}) is None
    row = parse.parse_injury_list({"injuries": [{"id": "1", "injuries": [{"status": "Out", "athlete": {"displayName": "X"}}]}]})[0]
    assert row["athlete_id"] is None  # never the string "None"
