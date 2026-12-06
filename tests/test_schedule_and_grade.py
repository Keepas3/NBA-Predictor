import datetime as dt

import pandas as pd

from nba_predictor import config
from nba_predictor.model.schedule import ScheduleState, game_place, haversine_km
from nba_predictor.tracking import grade

T = {t.abbr: t.id for t in config.teams().values()}


def test_haversine_la_to_boston():
    assert 4100 < haversine_km(34.04, -118.27, 42.37, -71.06) < 4250


def test_back_to_back_travel_and_altitude():
    s = ScheduleState()
    d0 = dt.date(2026, 12, 1)
    s.record(T["LAL"], d0, game_place(T["LAL"], False, None))  # Lakers at home
    s.record(T["DEN"], d0 - dt.timedelta(days=2), game_place(T["DEN"], False, None))  # Nuggets rested
    f = s.game_features(T["DEN"], T["LAL"], d0 + dt.timedelta(days=1), False, None)  # Lakers at Denver next night
    assert f["away"]["b2b"] == 1.0 and f["home"]["b2b"] == 0.0
    assert f["away"]["travel_1000km"] > 1.2
    assert f["away"]["tz_shift"] == 1.0
    assert f["diff"]["altitude_visitor"] == 1.0
    assert f["diff"]["b2b"] == -1.0


def test_neutral_site_uses_city():
    place = game_place(T["LAL"], True, "Las Vegas")
    assert abs(place.lat - 36.1) < 0.1


def test_market_probability_removes_vig():
    p = grade.market_home_prob({"ml_home": -467, "ml_away": 360})
    assert 0.76 < p < 0.80


def test_graded_rows_prefer_final_lock():
    games = pd.DataFrame([{"game_id": "1", "state": "post", "completed": True, "home_pts": 110, "away_pts": 100}])
    base = {"game_id": "1", "date": "2026-12-03", "tip_utc": "2026-12-04T00:30:00+00:00", "home_id": T["MIA"],
            "away_id": T["WSH"], "home_pts": 112, "away_pts": 104, "margin": 8, "total": 216, "benchmarks": {}}
    rows = grade.graded_rows([base | {"basis": "early", "locked_at": "a", "p_home": 0.6},
                              base | {"basis": "final", "locked_at": "b", "p_home": 0.7}], games)
    assert len(rows) == 1
    r = rows.iloc[0]
    assert r["basis"] == "final" and r["p_home"] == 0.7 and bool(r["correct"])
    summary = grade.summarize(rows, [])
    assert summary["model"]["accuracy"] == 1.0
