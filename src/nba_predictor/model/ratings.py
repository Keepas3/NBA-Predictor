"""Team ratings: offense and defense in points per 100 possessions, plus pace.

For each game, three observations:
    eff_home = 100 * home_pts / poss = mu + h/2 + o[home] - d[away]
    eff_away = 100 * away_pts / poss = mu - h/2 + o[away] - d[home]
    pace     = poss * 48 / minutes   = pi + p[home] + p[away]
(h is 0 at a neutral site.) Fitting points per possession and pace separately keeps
a fast team from looking like good offense plus bad defense at once.

The fit is weighted ridge least squares: every game's weight decays by exp(-xi * days)
(the same recency weighting as soccer-predictor's model/time_weighting.py), and when
a new season starts all old weight is multiplied by `season_carry` once. o, d and p
are pulled toward 0 by `ridge`. Because the decay is exponential the normal
equations can be kept as running sums: replaying 6,000 games costs about a second,
and each day's ratings are one small linear solve.

Prediction: pace and both efficiencies give both scores, hence margin and total;
win probability = Phi(margin / sigma).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class RatingParams:
    xi: float = 0.010  # per day; half-life = ln2/xi (~69 days)
    season_carry: float = 0.6
    ridge: float = 4.0  # o/d penalty, in units of fully-weighted games
    ridge_pace: float = 4.0
    sigma: float = 12.5  # margin standard deviation for win probability
    total_offset: float = 0.0  # added to predicted totals (overtime, rounding)


def possessions(fga: float, oreb: float, tov: float, fta: float) -> float:
    return fga - oreb + tov + 0.44 * fta


def norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


@dataclass
class TeamRating:
    off: float  # points per 100 possessions above league average scored
    deff: float  # points per 100 allowed below average (higher = better defense)
    pace: float  # possessions per 48 above/below average contribution

    @property
    def net(self) -> float:
        return self.off + self.deff


@dataclass
class Ratings:
    mu: float  # league points per 100 possessions
    home: float  # home advantage, points per 100 possessions (margin)
    pace: float  # league base pace term
    teams: dict[str, TeamRating]

    def team(self, team_id: str) -> TeamRating:
        return self.teams.get(team_id) or TeamRating(0.0, 0.0, 0.0)

    def predict(self, home_id: str, away_id: str, neutral: bool = False) -> dict:
        """Expected possessions, efficiencies and points (regulation pace)."""
        h = 0.0 if neutral else self.home
        th, ta = self.team(home_id), self.team(away_id)
        poss = self.pace + th.pace + ta.pace
        eff_h = self.mu + h / 2 + th.off - ta.deff
        eff_a = self.mu - h / 2 + ta.off - th.deff
        pts_h = poss * eff_h / 100
        pts_a = poss * eff_a / 100
        return {
            "poss": poss,
            "eff_home": eff_h,
            "eff_away": eff_a,
            "home_pts": pts_h,
            "away_pts": pts_a,
            "margin": pts_h - pts_a,
            "total": pts_h + pts_a,
            "home_court_pts": poss * h / 100,
        }


class RatingState:
    """Running weighted normal equations for the efficiency and pace fits."""

    def __init__(self, team_ids: list[str], params: RatingParams):
        self.params = params
        self.team_ids = list(team_ids)
        self.index = {t: i for i, t in enumerate(self.team_ids)}
        n = len(self.team_ids)
        self.n = n
        self.A_eff = np.zeros((2 + 2 * n, 2 + 2 * n))
        self.b_eff = np.zeros(2 + 2 * n)
        self.A_pace = np.zeros((1 + n, 1 + n))
        self.b_pace = np.zeros(1 + n)
        self.weight_total = 0.0
        self.day: int | None = None  # ordinal of the last date advanced to
        self.season: int | None = None
        self._cache: Ratings | None = None

    def advance(self, day_ordinal: int, season: int) -> None:
        """Decay everything to `day_ordinal`; apply the season carry on a season change."""
        factor = 1.0
        if self.day is not None and day_ordinal > self.day:
            factor *= math.exp(-self.params.xi * (day_ordinal - self.day))
        if self.season is not None and season != self.season:
            factor *= self.params.season_carry
        if factor != 1.0:
            self.A_eff *= factor
            self.b_eff *= factor
            self.A_pace *= factor
            self.b_pace *= factor
            self.weight_total *= factor
            self._cache = None
        if self.day is None or day_ordinal > self.day:
            self.day = day_ordinal
        self.season = season

    def add_game(self, home_id: str, away_id: str, home_pts: float, away_pts: float,
                 poss: float, minutes: float, neutral: bool, weight: float = 1.0) -> None:
        if poss <= 0 or home_id not in self.index or away_id not in self.index:
            return
        n = self.n
        hi, ai = self.index[home_id], self.index[away_id]
        h = 0.0 if neutral else 0.5
        # Efficiency rows: [mu, h, o..., d...]
        for idx, vals, y in (
            ((0, 1, 2 + hi, 2 + n + ai), (1.0, h, 1.0, -1.0), 100 * home_pts / poss),
            ((0, 1, 2 + ai, 2 + n + hi), (1.0, -h, 1.0, -1.0), 100 * away_pts / poss),
        ):
            idx_a = np.array(idx)
            v = np.array(vals)
            self.A_eff[np.ix_(idx_a, idx_a)] += weight * np.outer(v, v)
            self.b_eff[idx_a] += weight * v * y
        pace = poss * 48.0 / minutes
        idx_p = np.array((0, 1 + hi, 1 + ai))
        self.A_pace[np.ix_(idx_p, idx_p)] += weight
        self.b_pace[idx_p] += weight * pace
        self.weight_total += weight
        self._cache = None

    def solve(self) -> Ratings:
        if self._cache is not None:
            return self._cache
        p = self.params
        n = self.n
        if self.weight_total <= 0:
            self._cache = Ratings(mu=112.0, home=2.5, pace=99.0, teams={})
            return self._cache
        reg = np.full(2 + 2 * n, p.ridge)
        reg[:2] = 1e-6
        x = np.linalg.solve(self.A_eff + np.diag(reg), self.b_eff)
        reg_p = np.full(1 + n, p.ridge_pace)
        reg_p[0] = 1e-6
        y = np.linalg.solve(self.A_pace + np.diag(reg_p), self.b_pace)
        teams = {
            t: TeamRating(off=float(x[2 + i]), deff=float(x[2 + n + i]), pace=float(y[1 + i]))
            for t, i in self.index.items()
        }
        # Put the league pace term at "average game": pi + 2 * mean(p).
        self._cache = Ratings(mu=float(x[0]), home=float(x[1]), pace=float(y[0]), teams=teams)
        return self._cache


def game_possessions(row) -> tuple[float, float] | None:
    """(possessions, minutes played) for a finished game row of games.csv, or None."""
    try:
        ph = possessions(float(row.h_fga), float(row.h_oreb), float(row.h_tov), float(row.h_fta))
        pa = possessions(float(row.a_fga), float(row.a_oreb), float(row.a_tov), float(row.a_fta))
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(ph) and math.isfinite(pa)) or ph <= 0 or pa <= 0:
        return None
    periods = row.periods if row.periods == row.periods and row.periods else 4  # NaN-safe
    minutes = 48.0 + 5.0 * max(0, int(periods) - 4)
    return (ph + pa) / 2, minutes
