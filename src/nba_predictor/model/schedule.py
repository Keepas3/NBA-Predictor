"""Rest and schedule features: back-to-backs, dense stretches, travel, time zones, altitude.

Each team's features come from its own previous games. A game's feature vector is
home minus away (altitude is the visitor's alone), and the backtest learns how many
points of margin (and of total) each is worth, keeping only those that clearly help.
"""

from __future__ import annotations

import datetime as dt
import math
from collections import defaultdict, deque
from dataclasses import dataclass, field
from functools import cache
from zoneinfo import ZoneInfo

from nba_predictor import config

FEATURES = ["b2b", "three_in_four", "four_in_six", "rest_days", "travel_1000km", "tz_shift", "altitude_visitor"]
MAX_REST_DAYS = 3


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


@cache
def _utc_offset_hours(tz: str, day: dt.date) -> float:
    noon = dt.datetime(day.year, day.month, day.day, 12, tzinfo=ZoneInfo(tz))
    return noon.utcoffset().total_seconds() / 3600


def game_place(home_id: str, neutral: bool, venue_city: str | None) -> config.Place:
    if neutral and venue_city:
        place = config.neutral_cities().get(venue_city)
        if place:
            return place
    t = config.teams().get(home_id)
    if t is None:
        return config.Place(0.0, 0.0, 0.0, "America/New_York")
    return config.Place(t.lat, t.lon, t.altitude_m, t.tz)


@dataclass
class ScheduleState:
    recent: dict[str, deque] = field(default_factory=lambda: defaultdict(lambda: deque(maxlen=4)))
    last_place: dict[str, tuple[config.Place, dt.date]] = field(default_factory=dict)

    def team_features(self, team_id: str, day: dt.date, place: config.Place, season_start: bool = False) -> dict:
        dates = [d for d in self.recent[team_id] if (day - d).days < 30]
        rest = MAX_REST_DAYS if not dates else min((day - dates[-1]).days - 1, MAX_REST_DAYS)
        within = lambda n: sum(1 for d in dates if (day - d).days < n)  # noqa: E731
        prev = self.last_place.get(team_id)
        travel = tz_shift = 0.0
        if prev and (day - prev[1]).days <= 4:  # a long break resets: the team has been home
            p0 = prev[0]
            travel = haversine_km(p0.lat, p0.lon, place.lat, place.lon)
            tz_shift = abs(_utc_offset_hours(place.tz, day) - _utc_offset_hours(p0.tz, prev[1]))
        return {
            "b2b": 1.0 if dates and rest == 0 else 0.0,
            "three_in_four": 1.0 if within(4) >= 2 else 0.0,  # tonight is the 3rd game in 4 nights
            "four_in_six": 1.0 if within(6) >= 3 else 0.0,
            "rest_days": float(max(rest, 0)),
            "travel_1000km": travel / 1000.0,
            "tz_shift": tz_shift,
        }

    def game_features(self, home_id: str, away_id: str, day: dt.date, neutral: bool, venue_city: str | None) -> dict:
        place = game_place(home_id, neutral, venue_city)
        fh = self.team_features(home_id, day, place)
        fa = self.team_features(away_id, day, place)
        away_team = config.teams().get(away_id)
        away_home_alt = away_team.altitude_m if away_team else 0.0
        visitor_alt = 1.0 if place.altitude_m >= 1000 and away_home_alt < 1000 else 0.0
        diff = {k: fh[k] - fa[k] for k in fh}
        diff["altitude_visitor"] = visitor_alt
        # For totals: the sum of both teams' fatigue matters, not the difference.
        both = {k: fh[k] + fa[k] for k in fh}
        both["altitude_visitor"] = visitor_alt
        return {"diff": diff, "sum": both, "home": fh, "away": fa}

    def record(self, team_id: str, day: dt.date, place: config.Place) -> None:
        self.recent[team_id].append(day)
        self.last_place[team_id] = (place, day)
