"""Forecasts for upcoming games: the replayed model state plus tonight's injury report."""

from __future__ import annotations

import datetime as dt
import logging
import unicodedata
from dataclasses import dataclass

import pandas as pd

from nba_predictor import config
from nba_predictor.ingest import espn, parse
from nba_predictor.model.engine import ReplayState
from nba_predictor.model.predict import ModelParams, combine, player_term
from nba_predictor.model.schedule import game_place

log = logging.getLogger(__name__)
MIN_PLAYER_SHOWN_PTS = 0.25  # players moving the margin less than this are left out of the breakdown


@dataclass
class Availability:
    injuries: dict[str, dict]  # athlete_id (or "name:<team>:<folded name>" when ESPN gives no id) -> injury row
    rosters: dict[str, list[dict]]  # team_id -> roster athletes

    def injury_for(self, team_id: str, athlete_id: str, name: str | None = None) -> dict | None:
        """The injury report entry for one player on one team: by ESPN id, else by name within
        the team. An entry filed under another team is stale (he was traded) and is ignored."""
        injury = self.injuries.get(str(athlete_id))
        if injury is None and name:
            injury = self.injuries.get(name_key(team_id, name))
        if injury and injury.get("team_id") not in (None, team_id):
            return None
        return injury

    def team_probs(self, team_id: str, params: ModelParams) -> dict[str, float]:
        out = {}
        for a in self.rosters.get(team_id, []):
            athlete_id = str(a.get("id"))
            injury = self.injury_for(team_id, athlete_id, a.get("displayName"))
            out[athlete_id] = params.play_probability(injury.get("status") if injury else None)
        return out


def name_key(team_id: str, name: str) -> str:
    folded = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return f"name:{team_id}:{' '.join(folded.replace('.', ' ').replace('-', ' ').split())}"


def load_availability(team_ids: set[str]) -> Availability:
    injuries = {}
    try:
        for row in parse.parse_injury_list(espn.injuries()):
            if row["athlete_id"]:
                injuries[row["athlete_id"]] = row
            elif row.get("name"):
                injuries[name_key(row["team_id"], row["name"])] = row
                log.info("injury entry without an id, matching by name: %s", row["name"])
    except Exception as exc:
        log.warning("injury list failed: %s", exc)
    rosters = {}
    for team_id in sorted(team_ids):
        try:
            rosters[team_id] = espn.roster(team_id).get("athletes", [])
        except Exception as exc:
            log.warning("roster %s failed: %s", team_id, exc)
    return Availability(injuries=injuries, rosters=rosters)


def record_unreplayed(state: ReplayState, games: pd.DataFrame, skip_ids: set[str], today: dt.date) -> int:
    """Feed rest/travel bookkeeping the recent games the replay did not see: games under way,
    finished but still without a box score, or past their tip. Otherwise a team playing
    tonight would not show as on a back-to-back tomorrow."""
    since = (today - dt.timedelta(days=6)).isoformat()
    recent = games[(games["date"] >= since) & (games["date"] <= today.isoformat()) & ~games["game_id"].isin(skip_ids)]
    recent = recent[recent["home_id"].isin(list(config.teams())) & recent["away_id"].isin(list(config.teams()))]
    now_iso = dt.datetime.now(dt.UTC).isoformat()
    count = 0
    for g in recent.sort_values(["date", "tip_utc"]).itertuples(index=False):
        happened = g.state == "in" or (g.state == "post" and bool(g.completed)) or (
            g.state == "pre" and isinstance(g.tip_utc, str) and g.tip_utc < now_iso
        )
        if not happened:
            continue  # postponed, or still to come
        place = game_place(g.home_id, bool(g.neutral), g.venue_city)
        day = dt.date.fromisoformat(g.date)
        state.schedule.record(g.home_id, day, place)
        state.schedule.record(g.away_id, day, place)
        count += 1
    return count


def forecast_upcoming(
    state: ReplayState,
    upcoming: pd.DataFrame,
    availability: Availability,
    params: ModelParams,
) -> dict[str, dict]:
    """Forecast every game in `upcoming` (not started), in date order. Mutates `state`
    (decays it forward and records the scheduled games for rest/travel features)."""
    out: dict[str, dict] = {}
    upcoming = upcoming.sort_values(["date", "tip_utc", "game_id"])
    for date_str, day_games in upcoming.groupby("date", sort=True):
        day = dt.date.fromisoformat(date_str)
        season = int(day_games["season"].iloc[0])
        if state.ratings.day is not None and day.toordinal() < state.ratings.day:
            continue  # never rewind the model
        ratings = state.ratings_on(day, season)
        rows = list(day_games.itertuples(index=False))
        for g in rows:
            neutral = bool(g.neutral)
            base = ratings.predict(g.home_id, g.away_id, neutral)
            sched = state.schedule.game_features(g.home_id, g.away_id, day, neutral, g.venue_city)
            avail = {}
            for side, team_id in (("home", g.home_id), ("away", g.away_id)):
                probs = availability.team_probs(team_id, params)
                if probs:
                    avail[side] = state.players.availability(team_id, probs, day.toordinal())
            result = combine(params, base, sched, avail.get("home"), avail.get("away"))
            out[g.game_id] = _forecast_record(g, season, base, sched, avail, result, availability, params, ratings, state)
        for g in rows:
            place = game_place(g.home_id, bool(g.neutral), g.venue_city)
            state.schedule.record(g.home_id, day, place)
            state.schedule.record(g.away_id, day, place)
    return out


def _forecast_record(g, season, base, sched, avail, result, availability, params, ratings, state) -> dict:
    teams = {}
    for side, team_id in (("home", g.home_id), ("away", g.away_id)):
        players = []
        for row in (avail.get(side) or {}).get("players", []):
            pts = player_term(params, row)
            if abs(pts) < MIN_PLAYER_SHOWN_PTS:
                continue
            injury = availability.injury_for(team_id, row["athlete_id"], row.get("name"))
            players.append(
                {
                    "athlete_id": row["athlete_id"],
                    "name": row["name"],
                    "points": round(pts, 2),
                    "minutes_now": row["m_hat"],
                    "minutes_usual": row["m_bar"],
                    "play_prob": round(row["prob"], 2),
                    "status": injury.get("status") if injury else None,
                    "injury": injury.get("injury") if injury else None,
                }
            )
        players.sort(key=lambda p: abs(p["points"]), reverse=True)
        r = ratings.team(team_id)
        w, l = state.record_of(season, team_id)
        teams[side] = {
            "team_id": team_id,
            "off": round(r.off, 2),
            "def": round(r.deff, 2),
            "net": round(r.net, 2),
            "pace": round(ratings.pace + r.pace, 1),  # vs an average opponent
            "record": f"{w}-{l}",
            "schedule": {k: round(v, 3) for k, v in sched[side].items()},
            "players": players,
        }
    steps = [{"label": s["label"], "margin": round(s["margin"], 2)} for s in result["steps"]]
    return {
        "game_id": g.game_id,
        "date": g.date,
        "tip_utc": g.tip_utc,
        "season": season,
        "home_id": g.home_id,
        "away_id": g.away_id,
        "p_home": round(result["p_home"], 4),
        "home_pts": round(result["home_pts"], 1),
        "away_pts": round(result["away_pts"], 1),
        "margin": round(result["margin"], 2),
        "total": round(result["total"], 1),
        "poss": round(base["poss"], 1),
        "steps": steps,
        "teams": teams,
        "model_version": params.version,
    }
