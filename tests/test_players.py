from dataclasses import dataclass

from nba_predictor.model.players import PlayerParams, PlayerState


@dataclass
class Row:
    athlete_id: str
    name: str
    min: float
    dnp: bool = False
    reason: str | None = None
    pts: float = 0.0
    fgm: float = 0.0
    fga: float = 0.0
    fta: float = 0.0
    ftm: float = 0.0
    oreb: float = 0.0
    dreb: float = 0.0
    stl: float = 0.0
    ast: float = 0.0
    blk: float = 0.0
    pf: float = 0.0
    tov: float = 0.0
    pm: float = 0.0


def star(minutes=36.0, dnp=False, reason=None):
    if dnp:
        return Row("star", "Star", 0.0, dnp=True, reason=reason)
    return Row("star", "Star", minutes, pts=32, fgm=12, fga=22, fta=8, ftm=7, dreb=7, ast=8, stl=1, tov=3, pm=10)


def role(i, minutes):
    return Row(f"r{i}", f"Role {i}", minutes, pts=8, fgm=3, fga=8, dreb=3, ast=1, pm=0)


def team_game(star_row, star_minutes=36.0):
    others = 240.0 - (0.0 if star_row.dnp else star_minutes)
    return [star_row] + [role(i, others / 8) for i in range(8)]


def _state():
    return PlayerState(params=PlayerParams(), rating_xi=0.01, rating_carry=0.6)


def test_missing_star_lowers_the_team():
    s = _state()
    for d in range(30):
        s.advance(d * 2, 2025)
        s.add_team_game("A", d * 2, team_game(star()), team_margin=5.0, game_minutes=48)
    full = {r.athlete_id: 1.0 for r in team_game(star())}
    without = dict(full, star=0.0)
    assert s.box_value("star") > s.box_value("r0")
    base = s.availability("A", full)
    out = s.availability("A", without)
    assert abs(base["box"]) < 0.5  # everyone available: close to how the ratings saw the team
    assert out["box"] < base["box"] - 1.0


def test_long_absence_is_not_counted_twice():
    s = _state()
    day = 0
    for _ in range(20):
        s.advance(day, 2025)
        s.add_team_game("A", day, team_game(star()), 5.0, 48)
        day += 2
    # the star then misses 60 games (injury): the ratings now describe the team without him
    for _ in range(60):
        s.advance(day, 2025)
        s.add_team_game("A", day, team_game(star(dnp=True, reason="INJURY/ILLNESS - KNEE")), -2.0, 48)
        day += 2
    still_out = {r.athlete_id: 1.0 for r in team_game(star())} | {"star": 0.0}
    back = {r.athlete_id: 1.0 for r in team_game(star())}
    out_effect = s.availability("A", still_out)["box"]
    back_effect = s.availability("A", back)["box"]
    # still out: only the small share of old games he played in remains in the ratings
    assert abs(out_effect) < (back_effect - out_effect) / 3
    assert back_effect > out_effect + 1.0  # his return is a real boost
    # his projected minutes come from when he played, not the injured stretch
    assert s.recent_minutes("star") > 30


def test_trade_moves_value_between_teams():
    s = _state()
    for d in range(30):
        s.advance(d * 2, 2025)
        s.add_team_game("A", d * 2, team_game(star()), 5.0, 48)
        s.add_team_game("B", d * 2, [role(10 + i, 30.0) for i in range(8)], -5.0, 48)
    a_now = {f"r{i}": 1.0 for i in range(8)}  # star gone
    b_now = {f"r{10 + i}": 1.0 for i in range(8)} | {"star": 1.0}
    assert s.availability("A", a_now)["box"] < -1.0
    assert s.availability("B", b_now)["box"] > 1.0


def test_coach_decision_dnp_lowers_projected_minutes():
    s = _state()
    for d in range(10):
        s.advance(d, 2025)
        s.add_team_game("A", d, [role(1, 30.0)], 0.0, 48)
    before = s.recent_minutes("r1")
    for d in range(10, 14):
        s.advance(d, 2025)
        s.add_team_game("A", d, [Row("r1", "Role 1", 0.0, dnp=True, reason="COACH'S DECISION")], 0.0, 48)
    assert s.recent_minutes("r1") < before / 2


def test_old_on_off_evidence_fades_toward_zero():
    s = _state()
    for d in range(30):
        s.advance(d * 2, 2025)
        s.add_team_game("A", d * 2, team_game(star()), team_margin=5.0, game_minutes=48)
    last = 58
    now = s.onoff_value("star", last)
    assert now == s.onoff_value("star")  # same day: no decay
    a_year_later = s.onoff_value("star", last + 365)
    assert now != 0 and abs(a_year_later) < abs(now)
    assert (a_year_later > 0) == (now > 0)


def test_games_played_counts_this_season_only():
    s = _state()
    for d in range(10):
        s.advance(d, 2025)
        s.add_team_game("A", d, team_game(star()), team_margin=1.0, game_minutes=48)
    s.advance(200, 2026)
    s.add_team_game("A", 200, team_game(star(dnp=True, reason="Injury")), team_margin=1.0, game_minutes=48)
    s.add_team_game("A", 201, team_game(star()), team_margin=1.0, game_minutes=48)
    star_p = s.players["star"]
    assert star_p.games == 11 and star_p.season == 2026 and star_p.season_games == 1  # the DNP doesn't count
