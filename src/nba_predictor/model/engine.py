"""Replay history in date order, keeping every model layer's state current.

`replay` walks finished games day by day. Before each day's games it records what
the model knew (ratings, schedule features, and availability features computed from
who actually played); after them it feeds the results in. The backtest scores those
records; the live predictor takes the final state and adds tonight's injury report.
"""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from dataclasses import dataclass, field

import pandas as pd

from nba_predictor import config
from nba_predictor.model.players import PlayerParams, PlayerState, _is_coach_decision
from nba_predictor.model.ratings import RatingParams, Ratings, RatingState, game_possessions
from nba_predictor.model.schedule import ScheduleState, game_place


@dataclass
class ReplayState:
    ratings: RatingState
    players: PlayerState
    schedule: ScheduleState
    records: dict[tuple[int, str], list[int]] = field(default_factory=lambda: defaultdict(lambda: [0, 0]))
    last_day: dt.date | None = None
    last_season: int | None = None

    def ratings_on(self, day: dt.date, season: int) -> Ratings:
        """Ratings as of the morning of `day` (decays the state forward; never backward)."""
        self.ratings.advance(day.toordinal(), season)
        self.players.advance(day.toordinal(), season)
        return self.ratings.solve()

    def record_of(self, season: int, team_id: str) -> tuple[int, int]:
        w, l = self.records[(season, team_id)]
        return w, l


def finished_games(games: pd.DataFrame) -> pd.DataFrame:
    done = games[(games["state"] == "post") & games["completed"] & games["has_box"]].copy()
    done = done[done["home_id"].isin(list(config.teams())) & done["away_id"].isin(list(config.teams()))]
    done["season"] = done["season"].astype(int)
    return done.sort_values(["date", "tip_utc", "game_id"])


def hindsight_availability(rows) -> dict[str, float]:
    """Who was available, from the box score: played -> 1; DNP for a coach's decision -> 1
    (available, just not used); any other DNP (injury, illness, rest, personal) -> 0."""
    out = {}
    for r in rows:
        out[r.athlete_id] = 1.0 if (not r.dnp or _is_coach_decision(r.reason)) else 0.0
    return out


def new_state(rating_params: RatingParams, player_params: PlayerParams) -> ReplayState:
    return ReplayState(
        ratings=RatingState(sorted(config.teams()), rating_params),
        players=PlayerState(params=player_params, rating_xi=rating_params.xi, rating_carry=rating_params.season_carry),
        schedule=ScheduleState(),
    )


def replay(
    games: pd.DataFrame,
    box: pd.DataFrame | None,
    rating_params: RatingParams,
    player_params: PlayerParams | None = None,
    collect: bool = True,
    history: dict[str, dict[str, float]] | None = None,
    history_season: int | None = None,
) -> tuple[ReplayState, list[dict]]:
    """Run every finished game through the model. `box=None` skips the player layer (faster).

    `history`, if given, is filled with each morning's net ratings ({date: {team_id: net}})
    for game days of `history_season`."""
    player_params = player_params or PlayerParams()
    state = new_state(rating_params, player_params)
    done = finished_games(games)
    box_by_game: dict[str, dict[str, list]] = {}
    if box is not None and len(box):
        for (game_id, team_id), rows in box.groupby(["game_id", "team_id"], sort=False):
            box_by_game.setdefault(game_id, {})[team_id] = list(rows.itertuples(index=False))
    out: list[dict] = []
    for date_str, day_games in done.groupby("date", sort=True):
        day = dt.date.fromisoformat(date_str)
        season = int(day_games["season"].iloc[0])
        ratings = state.ratings_on(day, season)
        if history is not None and season == history_season:
            history[date_str] = {t: r.net for t, r in ratings.teams.items()}
        rows = list(day_games.itertuples(index=False))
        pending = []
        for g in rows:
            place = game_place(g.home_id, bool(g.neutral), g.venue_city)
            poss = game_possessions(g)
            team_rows = box_by_game.get(g.game_id, {})
            if collect:
                rec = _pregame_record(state, ratings, g, day, season, team_rows, box is not None)
                if rec is not None and poss is not None:
                    rec["actual_poss"] = poss[0] * 48.0 / poss[1]
                    out.append(rec)
            pending.append((g, place, poss, team_rows))
        for g, place, poss, team_rows in pending:
            margin = float(g.home_pts) - float(g.away_pts)
            if poss is not None:
                state.ratings.add_game(g.home_id, g.away_id, float(g.home_pts), float(g.away_pts), poss[0], poss[1], bool(g.neutral))
                if box is not None:
                    for team_id, sign in ((g.home_id, 1.0), (g.away_id, -1.0)):
                        if team_id in team_rows:
                            state.players.add_team_game(team_id, day.toordinal(), team_rows[team_id], sign * margin, poss[1])
            state.schedule.record(g.home_id, day, place)
            state.schedule.record(g.away_id, day, place)
            winner, loser = (g.home_id, g.away_id) if margin > 0 else (g.away_id, g.home_id)
            state.records[(season, winner)][0] += 1
            state.records[(season, loser)][1] += 1
        state.last_day, state.last_season = day, season
    return state, out


def _pregame_record(state: ReplayState, ratings: Ratings, g, day: dt.date, season: int, team_rows: dict, with_players: bool) -> dict | None:
    base = ratings.predict(g.home_id, g.away_id, bool(g.neutral))
    sched = state.schedule.game_features(g.home_id, g.away_id, day, bool(g.neutral), g.venue_city)
    hw, hl = state.record_of(season, g.home_id)
    aw, al = state.record_of(season, g.away_id)
    rec = {
        "game_id": g.game_id,
        "date": g.date,
        "season": season,
        "season_type": int(g.season_type) if g.season_type == g.season_type else 2,
        "home_id": g.home_id,
        "away_id": g.away_id,
        "neutral": bool(g.neutral),
        "home_pts": float(g.home_pts),
        "away_pts": float(g.away_pts),
        "margin": float(g.home_pts) - float(g.away_pts),
        "total": float(g.home_pts) + float(g.away_pts),
        "base_margin": base["margin"],
        "base_total": base["total"],
        "base_poss": base["poss"],
        "home_record": (hw, hl),
        "away_record": (aw, al),
        **{f"sd_{k}": v for k, v in sched["diff"].items()},
        **{f"ss_{k}": v for k, v in sched["sum"].items()},
    }
    if with_players:
        day_ord = day.toordinal()
        for side, team_id in (("h", g.home_id), ("a", g.away_id)):
            rows = team_rows.get(team_id)
            if not rows:
                return None
            av = state.players.availability(team_id, hindsight_availability(rows), day_ord)
            rec[f"{side}_box"] = av["box"]
            rec[f"{side}_onoff"] = av["onoff"]
    return rec
