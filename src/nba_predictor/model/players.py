"""Player values and availability: injuries, rest days and roster moves through one formula.

Team ratings describe the players a team actually used, weighted the same way the
rating fit weights games. So a team's adjustment for tonight is

    delta_T = sum_i v_i * (m_hat_i - m_bar_i) / 48

- v_i: the player's value per 48 minutes, relative to league average (two flavours,
  see below), shrunk toward replacement level when he has few minutes.
- m_bar_i: his average minutes per team game over the rating window (decayed exactly
  like the ratings; zero for games he missed or played for another team).
- m_hat_i: his projected minutes tonight: recent minutes x chance he plays, scaled so
  the team adds up to 240.

A player out for weeks has m_bar near 0 already, so nothing is counted twice; when he
returns, m_hat jumps and the team gets him back. A traded player moves value from his
old team (m_bar > 0, m_hat = 0) to his new one (m_bar = 0, m_hat > 0).

Two value flavours become two features; the backtest learns how many points each is
worth (coefficients `k_box`, `k_onoff`):
- box: Hollinger's Game Score per 48 minutes (a box-score composite).
- on/off: points margin per 48 with him on the court minus with him off it, from
  box-score plus/minus (noisy, so shrunk hard).
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field


@dataclass(frozen=True)
class PlayerParams:
    xi_value: float = 0.0025  # per day; values use a long memory (~9-month half-life)
    shrink_minutes_box: float = 400.0  # pseudo-minutes at replacement level
    replacement_frac: float = 0.75  # replacement Game Score rate as a share of league average
    shrink_minutes_onoff: float = 1500.0
    minutes_alpha: float = 0.25  # EWMA weight for each new game's minutes
    default_minutes: float = 6.0  # projected minutes for a player with no history


def game_score(r) -> float:
    """Hollinger's Game Score from a box row (attribute access)."""
    return (
        r.pts + 0.4 * r.fgm - 0.7 * r.fga - 0.4 * (r.fta - r.ftm) + 0.7 * r.oreb + 0.3 * r.dreb
        + r.stl + 0.7 * r.ast + 0.7 * r.blk - 0.4 * r.pf - r.tov
    )


def _is_coach_decision(reason) -> bool:
    return isinstance(reason, str) and "COACH" in reason.upper()


@dataclass
class _Player:
    name: str = ""
    team: str | None = None
    last_date: int | None = None
    # value sums, decayed with xi_value
    gs: float = 0.0
    minutes: float = 0.0
    on_pm: float = 0.0
    on_min: float = 0.0
    off_pm: float = 0.0
    off_min: float = 0.0
    decay_day: int | None = None
    # projection
    ewma_min: float | None = None
    games: int = 0
    season: int | None = None  # the season of season_games
    season_games: int = 0


@dataclass
class PlayerState:
    params: PlayerParams = field(default_factory=PlayerParams)
    rating_xi: float = 0.010
    rating_carry: float = 0.6
    players: dict[str, _Player] = field(default_factory=dict)
    # m_bar bookkeeping, decayed like the ratings: per team game weight and per (team, player) minutes
    team_weight: dict[str, float] = field(default_factory=lambda: defaultdict(float))
    team_minutes: dict[str, dict[str, float]] = field(default_factory=lambda: defaultdict(lambda: defaultdict(float)))
    team_day: int | None = None
    team_season: int | None = None
    league_gs: float = 0.0
    league_min: float = 0.0
    league_day: int | None = None

    # -- decay ---------------------------------------------------------------------

    def advance(self, day: int, season: int) -> None:
        factor = 1.0
        if self.team_day is not None and day > self.team_day:
            factor *= math.exp(-self.rating_xi * (day - self.team_day))
        if self.team_season is not None and season != self.team_season:
            factor *= self.rating_carry
        if factor != 1.0:
            for key in self.team_weight:
                self.team_weight[key] *= factor
            for team, minutes in self.team_minutes.items():
                for key in [k for k, v in minutes.items() if v * factor < 1e-3]:
                    del minutes[key]  # long gone from this team: drop, keeps the dicts small
                for key in minutes:
                    minutes[key] *= factor
        if self.team_day is None or day > self.team_day:
            self.team_day = day
        self.team_season = season
        if self.league_day is not None and day > self.league_day:
            f = math.exp(-self.params.xi_value * (day - self.league_day))
            self.league_gs *= f
            self.league_min *= f
        self.league_day = max(day, self.league_day or day)

    def _decay_player(self, p: _Player, day: int) -> None:
        if p.decay_day is not None and day > p.decay_day:
            f = math.exp(-self.params.xi_value * (day - p.decay_day))
            p.gs *= f
            p.minutes *= f
            p.on_pm *= f
            p.on_min *= f
            p.off_pm *= f
            p.off_min *= f
        p.decay_day = day

    # -- values --------------------------------------------------------------------

    def league_rate(self) -> float:
        return 48.0 * self.league_gs / self.league_min if self.league_min > 0 else 17.0

    def box_value(self, athlete_id: str, day: int | None = None) -> float:
        """Game Score per 48 relative to league average, shrunk toward replacement."""
        league = self.league_rate()
        p = self.players.get(athlete_id)
        prior = league * self.params.replacement_frac
        if p is None:
            return prior - league
        gs, minutes = p.gs, p.minutes
        if day is not None and p.decay_day is not None and day > p.decay_day:
            f = math.exp(-self.params.xi_value * (day - p.decay_day))
            gs, minutes = gs * f, minutes * f
        m0 = self.params.shrink_minutes_box
        rate = (48.0 * gs + m0 * prior) / (minutes + m0)
        return rate - league

    def onoff_value(self, athlete_id: str, day: int | None = None) -> float:
        """Shrunk on-court minus off-court team margin per 48 (0 = no evidence)."""
        p = self.players.get(athlete_id)
        if p is None:
            return 0.0
        f = 1.0
        if day is not None and p.decay_day is not None and day > p.decay_day:
            f = math.exp(-self.params.xi_value * (day - p.decay_day))
        m0 = self.params.shrink_minutes_onoff
        on = 48.0 * f * p.on_pm / (f * p.on_min + m0)
        off = 48.0 * f * p.off_pm / (f * p.off_min + m0)
        return on - off

    def recent_minutes(self, athlete_id: str) -> float:
        p = self.players.get(athlete_id)
        if p is None or p.ewma_min is None:
            return self.params.default_minutes
        return p.ewma_min

    def m_bar(self, team_id: str) -> dict[str, float]:
        """Average minutes per team game over the rating window, per player, for one team."""
        w = self.team_weight.get(team_id, 0.0)
        if w <= 0:
            return {}
        return {a: m / w for a, m in self.team_minutes.get(team_id, {}).items() if m > 1e-9}

    # -- updates -------------------------------------------------------------------

    def add_team_game(self, team_id: str, day: int, rows: list, team_margin: float, game_minutes: float) -> None:
        """Record one team's box score (rows: box rows with attribute access, DNPs included)."""
        self.team_weight[team_id] += 1.0
        a = self.params.minutes_alpha
        for r in rows:
            p = self.players.get(r.athlete_id)
            if p is None:
                p = self.players[r.athlete_id] = _Player()
            p.name = r.name or p.name
            p.team = team_id
            p.last_date = day
            self._decay_player(p, day)
            if r.dnp:
                if _is_coach_decision(r.reason) and p.ewma_min is not None:
                    p.ewma_min = (1 - a) * p.ewma_min + a * 0.0  # fell out of the rotation
                continue
            minutes = float(r.min)
            self.team_minutes[team_id][r.athlete_id] += minutes
            gs = game_score(r)
            p.gs += gs
            p.minutes += minutes
            self.league_gs += gs
            self.league_min += minutes
            pm = float(r.pm) if r.pm == r.pm else 0.0
            p.on_pm += pm
            p.on_min += minutes
            off_min = max(game_minutes - minutes, 0.0)
            p.off_pm += team_margin - pm
            p.off_min += off_min
            p.ewma_min = minutes if p.ewma_min is None else (1 - a) * p.ewma_min + a * minutes
            p.games += 1
            if p.season != self.team_season:
                p.season, p.season_games = self.team_season, 0
            p.season_games += 1

    # -- the adjustment ------------------------------------------------------------

    def availability(self, team_id: str, available: dict[str, float], day: int | None = None) -> dict:
        """Team change for tonight given `available` = {athlete_id: play probability}.

        Returns the two feature values (box, on/off) in "value x minutes / 48" units and
        a per-player breakdown (who moves the number and by how much).
        """
        m_bar = self.m_bar(team_id)
        raw = {a: self.recent_minutes(a) * prob for a, prob in available.items() if prob > 0}
        total = sum(raw.values())
        scale = 240.0 / total if total > 0 else 0.0
        m_hat = {a: m * scale for a, m in raw.items()}
        box = onoff = 0.0
        players = []
        for a in set(m_bar) | set(m_hat):
            diff = m_hat.get(a, 0.0) - m_bar.get(a, 0.0)
            if abs(diff) < 1e-9:
                continue
            vb, vo = self.box_value(a, day), self.onoff_value(a, day)
            box += vb * diff / 48.0
            onoff += vo * diff / 48.0
            p = self.players.get(a)
            players.append(
                {
                    "athlete_id": a,
                    "name": p.name if p else None,
                    "m_hat": round(m_hat.get(a, 0.0), 1),
                    "m_bar": round(m_bar.get(a, 0.0), 1),
                    "box_value": round(vb, 2),
                    "onoff_value": round(vo, 2),
                    "box_term": vb * diff / 48.0,
                    "onoff_term": vo * diff / 48.0,
                    "prob": available.get(a, 0.0),
                }
            )
        return {"box": box, "onoff": onoff, "players": players}
