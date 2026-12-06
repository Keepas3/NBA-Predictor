import itertools
import math

import numpy as np

from nba_predictor.model.ratings import RatingParams, RatingState, norm_cdf


def _simulate(rng, teams, off, deff, pace, home, n_rounds=6, noise=6.0):
    games = []
    for _ in range(n_rounds):
        for h, a in itertools.permutations(teams, 2):
            poss = 98 + pace[h] + pace[a] + rng.normal(0, 2)
            eff_h = 112 + home / 2 + off[h] - deff[a] + rng.normal(0, noise)
            eff_a = 112 - home / 2 + off[a] - deff[h] + rng.normal(0, noise)
            games.append((h, a, poss * eff_h / 100, poss * eff_a / 100, poss))
    return games


def test_ridge_recovers_known_ratings():
    rng = np.random.default_rng(1)
    teams = [str(i) for i in range(10)]
    off = {t: rng.normal(0, 4) for t in teams}
    deff = {t: rng.normal(0, 4) for t in teams}
    pace = {t: rng.normal(0, 2) for t in teams}
    home = 3.0
    state = RatingState(teams, RatingParams(xi=0.0, ridge=0.5, ridge_pace=0.5))
    state.advance(1, 2025)
    for h, a, ph, pa, poss in _simulate(rng, teams, off, deff, pace, home, n_rounds=20):
        state.add_game(h, a, ph, pa, poss, 48.0, neutral=False)
    r = state.solve()
    true_net = np.array([off[t] + deff[t] for t in teams])
    est_net = np.array([r.team(t).net for t in teams])
    # ratings are identified up to a constant split between mu and the team terms
    assert np.corrcoef(true_net, est_net)[0, 1] > 0.97
    assert abs(r.home - home) < 1.0
    assert np.corrcoef([pace[t] for t in teams], [r.team(t).pace for t in teams])[0, 1] > 0.9


def test_predict_is_symmetric_at_neutral_site():
    teams = ["1", "2"]
    state = RatingState(teams, RatingParams(xi=0.0))
    state.advance(1, 2025)
    for _ in range(20):
        state.add_game("1", "2", 120, 100, 100, 48, neutral=False)
        state.add_game("2", "1", 105, 110, 100, 48, neutral=False)
    r = state.solve()
    a = r.predict("1", "2", neutral=True)
    b = r.predict("2", "1", neutral=True)
    assert math.isclose(a["margin"], -b["margin"], abs_tol=1e-9)
    assert math.isclose(a["total"], b["total"], abs_tol=1e-9)
    assert a["margin"] > 0  # team 1 is better
    home = r.predict("2", "1", neutral=False)
    assert home["margin"] > b["margin"]  # home court helps


def test_decay_and_season_carry_shrink_old_weight():
    state = RatingState(["1", "2"], RatingParams(xi=0.01, season_carry=0.5))
    state.advance(0, 2025)
    state.add_game("1", "2", 110, 100, 100, 48, False)
    w0 = state.weight_total
    state.advance(100, 2025)
    assert math.isclose(state.weight_total, w0 * math.exp(-1.0))
    state.advance(100, 2026)
    assert math.isclose(state.weight_total, w0 * math.exp(-1.0) * 0.5)


def test_norm_cdf():
    assert math.isclose(norm_cdf(0.0), 0.5)
    assert 0.84 < norm_cdf(1.0) < 0.842
