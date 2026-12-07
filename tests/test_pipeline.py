"""End to end on a small synthetic league: replay -> forecasts -> locks -> export, no network."""

import datetime as dt
import json

import numpy as np
import pandas as pd

from nba_predictor import config, store
from nba_predictor.export import site
from nba_predictor.ingest import espn
from nba_predictor.live import Availability, forecast_upcoming, record_unreplayed
from nba_predictor.model.engine import finished_games, replay
from nba_predictor.model.predict import ModelParams
from nba_predictor.store import BOX_COLUMNS, GAME_COLUMNS

TEAMS = sorted(config.teams())[:6]


def _league(rng, days=40):
    games, box = [], []
    start = dt.date(2026, 10, 21)
    gid = 1000
    for d in range(days):
        day = start + dt.timedelta(days=d)
        order = rng.permutation(TEAMS)
        for h, a in ((order[0], order[1]), (order[2], order[3])):
            gid += 1
            hp, ap = int(rng.normal(115, 10)), int(rng.normal(110, 10))
            if hp == ap:
                hp += 1
            row = {c: None for c in GAME_COLUMNS}
            row.update(game_id=str(gid), season=2027, season_type=2, date=day.isoformat(),
                       tip_utc=f"{(day + dt.timedelta(days=1)).isoformat()}T00:30:00+00:00", state="post", completed=True,
                       home_id=h, away_id=a, home_pts=hp, away_pts=ap, periods=4, neutral=False, has_box=True)
            for side in ("h", "a"):
                row.update({f"{side}_fga": 88, f"{side}_oreb": 10, f"{side}_tov": 13, f"{side}_fta": 22, f"{side}_fgm": 42,
                            f"{side}_ftm": 17, f"{side}_tpa": 35, f"{side}_tpm": 13})
            games.append(row)
            for team, pts, margin in ((h, hp, hp - ap), (a, ap, ap - hp)):
                for i in range(8):
                    star = i == 0
                    box.append({"game_id": str(gid), "date": day.isoformat(), "team_id": team, "athlete_id": f"{team}-{i}",
                                "name": f"P{team}-{i}", "pos": "G", "starter": i < 5, "dnp": False, "reason": None,
                                "min": 36.0 if star else 204 / 7, "pts": pts * (0.3 if star else 0.1), "fgm": 8, "fga": 16,
                                "tpm": 2, "tpa": 6, "ftm": 3, "fta": 4, "oreb": 1, "dreb": 4, "ast": 4, "stl": 1, "blk": 0,
                                "tov": 2, "pf": 2, "pm": margin / 2})
    # tomorrow's games, not started
    day = start + dt.timedelta(days=days)
    for i, (h, a) in enumerate(((TEAMS[0], TEAMS[1]), (TEAMS[2], TEAMS[3]))):
        row = {c: None for c in GAME_COLUMNS}
        row.update(game_id=f"up{i}", season=2027, season_type=2, date=day.isoformat(), tip_utc=f"{(day + dt.timedelta(days=1)).isoformat()}T00:30:00+00:00",
                   state="pre", completed=False, home_id=h, away_id=a, neutral=False, has_box=False)
        games.append(row)
    return pd.DataFrame(games)[GAME_COLUMNS], pd.DataFrame(box)[BOX_COLUMNS], day


def test_replay_forecast_lock_export(tmp_path, monkeypatch, no_network):
    rng = np.random.default_rng(3)
    games, box, game_day = _league(rng)
    params = ModelParams(k_box=0.5, k_onoff=0.3, sched_margin={"b2b": -1.5})
    history = {}
    state, records = replay(games, box, params.rating, params.player, history=history, history_season=2027)
    assert len(records) > 50 and history
    upcoming = games[games["state"] == "pre"]
    record_unreplayed(state, games, set(finished_games(games)["game_id"]) | set(upcoming["game_id"]), game_day)
    # the home team's star is out tonight
    rosters = {t: [{"id": f"{t}-{i}", "displayName": f"P{t}-{i}"} for i in range(8)] for t in TEAMS}
    injuries = {f"{TEAMS[0]}-0": {"team_id": TEAMS[0], "athlete_id": f"{TEAMS[0]}-0", "status": "Out", "name": "Star"}}
    forecasts = forecast_upcoming(state, upcoming, Availability(injuries=injuries, rosters=rosters), params)
    f = forecasts["up0"]
    assert 0 < f["p_home"] < 1
    assert abs(sum(s["margin"] for s in f["steps"]) - f["margin"]) < 0.05  # the breakdown adds up
    assert abs(f["home_pts"] - f["away_pts"] - f["margin"]) < 0.11
    injury_step = next(s for s in f["steps"] if s["label"] == "Injuries & roster")
    assert injury_step["margin"] < 0  # losing the star hurts the home side
    assert any(p["status"] == "Out" for p in f["teams"]["home"]["players"])

    home_abbr = config.teams()[TEAMS[0]].abbr
    monkeypatch.setattr(espn, "standings", lambda: {"children": [{"name": "East", "standings": {"entries": [
        {"team": {"abbreviation": home_abbr, "displayName": "Home Team"}, "stats": [{"name": "playoffSeed", "displayValue": "1"}]}]}}]})
    now = dt.datetime.fromisoformat(f["tip_utc"]) - dt.timedelta(hours=3)
    store.append_jsonl("predictions.jsonl", [{**{k: f[k] for k in ("game_id", "tip_utc", "date", "season", "home_id", "away_id",
                                                                    "p_home", "home_pts", "away_pts", "margin", "total", "steps")},
                                               "basis": "early", "locked_at": now.isoformat(), "players": {"home": [], "away": []},
                                               "benchmarks": {}, "model_version": "t"}])
    # a game called off tonight: ESPN marks it final, not completed, 0-0
    off = {c: None for c in GAME_COLUMNS}
    off.update(game_id="pp1", season=2027, season_type=2, date=game_day.isoformat(), tip_utc=f["tip_utc"], state="post",
               completed=False, status_detail="Postponed", home_id=TEAMS[4], away_id=TEAMS[5], home_pts=0, away_pts=0,
               neutral=False, has_box=False)
    games = pd.concat([games, pd.DataFrame([off])[GAME_COLUMNS]], ignore_index=True)
    out = tmp_path / "site"
    rosters[TEAMS[0]].append({"id": "new1", "displayName": "Just Signed", "age": 21, "headshot": True})
    later = dt.date.fromisoformat(games["date"].max()) + dt.timedelta(days=40)
    digest = site.export(games, state, forecasts, store.read_jsonl("predictions.jsonl"), params,
                         Availability(injuries=injuries, rosters=rosters), history, now, out_dir=out, box=box,
                         schedule=[later])
    assert digest
    # the calendar: dates past the weekly window are listed without games
    index = json.loads((out / "days" / "index.json").read_text())
    assert index["days"][-1] == {"date": later.isoformat(), "games": None}
    assert all(isinstance(d["games"], int) for d in index["days"][:-1])
    # players: a list with season averages and a page each
    players = json.loads((out / "players.json").read_text(encoding="utf-8"))["players"]
    assert "new1" in json.loads((out / "players.json").read_text(encoding="utf-8"))["page_ids"]
    star = next(p for p in players if p["id"] == f"{TEAMS[0]}-0")
    assert star["gp"] > 0 and star["pts"] > 0 and star["status"] == "Out" and star["team"] == config.teams()[TEAMS[0]].abbr
    assert [p["pts"] for p in players if p["gp"]] == sorted((p["pts"] for p in players if p["gp"]), reverse=True)
    page = json.loads((out / "players" / f"{TEAMS[0]}-0.json").read_text(encoding="utf-8"))
    assert len(page["log"]) == star["gp"] and page["log"][0]["date"] >= page["log"][-1]["date"]  # newest first
    assert page["log"][0]["result"] in ("W", "L") and "-" in page["log"][0]["fg"]
    assert page["seasons"][0]["label"] == "2026-27" and page["injury"]["status"] == "Out" and page["value"]
    assert page["playoffs"] == [] and page["all_playoffs"] is None  # no playoff games in this league yet
    assert page["log_seasons"] == [] and "_past_logs" not in page  # one season only; nothing private leaks out
    assert page["log"][0]["type"] == 2
    signed = json.loads((out / "players" / "new1.json").read_text(encoding="utf-8"))
    assert signed["averages"] == {"gp": 0} and signed["log"] == [] and signed["age"] == 21 and signed["on_roster"]
    day_file = json.loads((out / "days" / f"{game_day.isoformat()}.json").read_text(encoding="utf-8"))
    card = next(g for g in day_file["games"] if g["id"] == "up0")
    assert card["forecast"]["source"] == "live" and card["lock"] == "early"
    called_off = next(g for g in day_file["games"] if g["id"] == "pp1")
    assert called_off["postponed"] and called_off["home_pts"] is None and "forecast" not in called_off
    detail = json.loads((out / "games" / "up0.json").read_text(encoding="utf-8"))
    assert detail["current"]["game_id"] == "up0" and "early" in detail["locks"]
    row = json.loads((out / "standings.json").read_text(encoding="utf-8"))["conferences"][0]["teams"][0]
    assert len(row["form"]) == 5 and all(f["result"] in ("W", "L") for f in row["form"])
    assert row["form"][-1]["date"] <= row["next"]["date"]  # oldest first, newest last
    assert row["next"]["id"] == "up0" and row["next"]["home"] and 0 < row["next"]["p_win"] < 1 and row["next"]["has_page"]
    meta = json.loads((out / "meta.json").read_text(encoding="utf-8"))
    assert meta["season"] == 2027 and meta["content_hash"] == digest
    team = config.teams()[TEAMS[0]].abbr
    assert json.loads((out / "teams" / f"{team}.json").read_text(encoding="utf-8"))["roster"]
    # exporting the same thing again gives the same hash (no needless redeploys)
    assert site.export(games, state, forecasts, store.read_jsonl("predictions.jsonl"), params,
                       Availability(injuries=injuries, rosters=rosters), history, now + dt.timedelta(minutes=5), out_dir=out, box=box,
                       schedule=[later]) == digest


def test_record_unreplayed_marks_tonights_game_for_tomorrows_rest():
    rng = np.random.default_rng(4)
    games, box, game_day = _league(rng, days=3)
    games.loc[games["state"] == "pre", "state"] = "in"  # under way right now
    state, _ = replay(games, box, ModelParams().rating, None)
    n = record_unreplayed(state, games, set(finished_games(games)["game_id"]), game_day)
    assert n == 2
    f = state.schedule.game_features(TEAMS[0], TEAMS[4], game_day + dt.timedelta(days=1), False, None)
    assert f["home"]["b2b"] == 1.0


def test_injury_lookup_by_id_then_name_and_never_for_another_team():
    from nba_predictor.live import name_key
    a, b = TEAMS[0], TEAMS[1]
    injuries = {
        "77": {"team_id": a, "athlete_id": "77", "status": "Out", "name": "Ann Id"},
        name_key(a, "Jamir Watkins"): {"team_id": a, "athlete_id": None, "status": "Out", "name": "Jamir Watkins"},
        "88": {"team_id": b, "athlete_id": "88", "status": "Out", "name": "Traded Guy"},
    }
    rosters = {a: [{"id": "77", "displayName": "Ann Id"}, {"id": "4606840", "displayName": "Jamir  Watkins"},
                   {"id": "88", "displayName": "Traded Guy"}, {"id": "99", "displayName": "Healthy"}]}
    probs = Availability(injuries=injuries, rosters=rosters).team_probs(a, ModelParams())
    assert probs["77"] == 0.0  # by id
    assert probs["4606840"] == 0.0  # no id in the feed: matched by name on the same team
    assert probs["88"] == ModelParams().not_listed_prob  # listed for his old team: ignored
    assert probs["99"] == ModelParams().not_listed_prob
