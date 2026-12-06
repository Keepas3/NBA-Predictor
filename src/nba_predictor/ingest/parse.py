"""Turn (slimmed) ESPN JSON into flat rows. Tolerant: odd or missing fields become None.

Row shapes are the columns of the state files (see store.py).
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from nba_predictor import config

# Team box-score fields we keep, from ESPN's boxscore.teams[].statistics names.
_TEAM_STAT_FIELDS = {
    "fieldGoalsMade-fieldGoalsAttempted": ("fgm", "fga"),
    "threePointFieldGoalsMade-threePointFieldGoalsAttempted": ("tpm", "tpa"),
    "freeThrowsMade-freeThrowsAttempted": ("ftm", "fta"),
    "offensiveRebounds": ("oreb",),
    "defensiveRebounds": ("dreb",),
    "assists": ("ast",),
    "steals": ("stl",),
    "blocks": ("blk",),
    # totalTurnovers includes team turnovers (shot clock, 5-second...), which do end possessions.
    "totalTurnovers": ("tov",),
    "fouls": ("pf",),
}
TEAM_STATS = ["fgm", "fga", "tpm", "tpa", "ftm", "fta", "oreb", "dreb", "ast", "stl", "blk", "tov", "pf"]

# Player box-score keys -> our column names. Made-attempted pairs split in two.
_PLAYER_KEYS = {
    "minutes": ("min",),
    "points": ("pts",),
    "fieldGoalsMade-fieldGoalsAttempted": ("fgm", "fga"),
    "threePointFieldGoalsMade-threePointFieldGoalsAttempted": ("tpm", "tpa"),
    "freeThrowsMade-freeThrowsAttempted": ("ftm", "fta"),
    "offensiveRebounds": ("oreb",),
    "defensiveRebounds": ("dreb",),
    "assists": ("ast",),
    "steals": ("stl",),
    "blocks": ("blk",),
    "turnovers": ("tov",),
    "fouls": ("pf",),
    "plusMinus": ("pm",),
}
PLAYER_STATS = ["min", "pts", "fgm", "fga", "tpm", "tpa", "ftm", "fta", "oreb", "dreb", "ast", "stl", "blk", "tov", "pf", "pm"]


def _num(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(str(value).replace("+", "").strip())
    except ValueError:
        return None


def _split(value: Any, n: int) -> list[float | None]:
    if n == 1:
        return [_num(value)]
    parts = str(value or "").split("-")
    if len(parts) != n:
        return [None] * n
    return [_num(p) for p in parts]


def parse_scoreboard(data: dict, day: dt.date) -> list[dict]:
    """One row per game on that ET day (franchise games only, preseason excluded)."""
    rows = []
    for e in data.get("events", []):
        season = e.get("season") or {}
        season_type = season.get("type")
        comps = e.get("competitions") or []
        if not comps:
            continue
        c = comps[0]
        teams = {t.get("homeAway"): t for t in c.get("competitors", [])}
        home, away = teams.get("home"), teams.get("away")
        if not home or not away:
            continue
        home_id, away_id = str(home.get("id")), str(away.get("id"))
        if not (config.is_franchise(home_id) and config.is_franchise(away_id)):
            continue  # All-Star weekend etc.
        if season_type == 1:
            continue  # preseason
        status = (c.get("status") or e.get("status") or {}).get("type") or {}
        state = status.get("state") or "pre"
        venue = c.get("venue") or {}
        notes = [n.get("headline") for n in (c.get("notes") or []) if n.get("headline")]
        periods = (c.get("status") or {}).get("period")
        rows.append(
            {
                "game_id": str(e.get("id")),
                "season": season.get("year"),
                "season_type": season_type,
                "date": day.isoformat(),
                "tip_utc": _iso(c.get("date") or e.get("date")),
                "state": state,
                "completed": bool(status.get("completed")),
                "status_detail": status.get("shortDetail") or status.get("detail"),
                "home_id": home_id,
                "away_id": away_id,
                "home_pts": _num(home.get("score")) if state != "pre" else None,
                "away_pts": _num(away.get("score")) if state != "pre" else None,
                "periods": periods if state == "post" else None,
                "neutral": bool(c.get("neutralSite")),
                "venue": venue.get("fullName"),
                "venue_city": (venue.get("address") or {}).get("city"),
                "note": "; ".join(notes) or None,
            }
        )
    return rows


def _iso(value: str | None) -> str | None:
    """ESPN writes '2026-12-04T00:30Z'; normalise to '2026-12-04T00:30:00+00:00'."""
    if not value:
        return None
    try:
        parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.astimezone(dt.UTC).isoformat()


def calendar_dates(data: dict) -> list[dt.date]:
    """Every game date of the season the scoreboard belongs to (ET dates)."""
    leagues = data.get("leagues") or [{}]
    out = []
    for item in leagues[0].get("calendar") or []:
        value = item if isinstance(item, str) else (item or {}).get("startDate")
        if value:
            # Calendar entries are midnight Pacific ('2024-10-04T07:00Z'); the date part is the ET game date.
            out.append(dt.date.fromisoformat(value[:10]))
    return sorted(set(out))


def parse_team_box(summary: dict) -> dict[str, dict]:
    """team_id -> {fgm, fga, ..., pf} from a finished game's summary."""
    out: dict[str, dict] = {}
    for t in (summary.get("boxscore") or {}).get("teams", []):
        team_id = str((t.get("team") or {}).get("id"))
        stats: dict[str, float | None] = {k: None for k in TEAM_STATS}
        for s in t.get("statistics", []):
            fields = _TEAM_STAT_FIELDS.get(s.get("name"))
            if fields:
                for name, value in zip(fields, _split(s.get("displayValue"), len(fields))):
                    stats[name] = value
        out[team_id] = stats
    return out


def parse_player_box(summary: dict, game_id: str, date: str) -> list[dict]:
    """One row per listed player, including those who did not play (dnp=True)."""
    rows = []
    for side in (summary.get("boxscore") or {}).get("players", []):
        team_id = str((side.get("team") or {}).get("id"))
        for group in side.get("statistics", [])[:1]:
            keys = group.get("keys") or []
            for a in group.get("athletes", []):
                athlete = a.get("athlete") or {}
                values: dict[str, float | None] = {k: None for k in PLAYER_STATS}
                for key, raw in zip(keys, a.get("stats") or []):
                    fields = _PLAYER_KEYS.get(key)
                    if fields:
                        for name, value in zip(fields, _split(raw, len(fields))):
                            values[name] = value
                minutes = values["min"] or 0.0
                dnp = bool(a.get("didNotPlay")) or not a.get("stats") or minutes <= 0
                rows.append(
                    {
                        "game_id": str(game_id),
                        "date": date,
                        "team_id": team_id,
                        "athlete_id": str(athlete.get("id")),
                        "name": athlete.get("displayName"),
                        "pos": (athlete.get("position") or {}).get("abbreviation"),
                        "starter": bool(a.get("starter")),
                        "dnp": dnp,
                        # ESPN fills `reason` for everyone; it only means something for a DNP.
                        "reason": a.get("reason") if dnp else None,
                        **{k: (0.0 if dnp and k != "min" else v) for k, v in values.items()},
                        "min": 0.0 if dnp else minutes,
                    }
                )
    return rows


def parse_pregame(summary: dict) -> dict:
    """Benchmarks published before tip: ESPN BPI and the first sportsbook line."""
    out: dict[str, Any] = {"bpi_home": None, "market_spread_home": None, "market_total": None, "market_provider": None,
                           "ml_home": None, "ml_away": None}
    predictor = summary.get("predictor") or {}
    comps = ((summary.get("header") or {}).get("competitions") or [{}])[0]
    home_id = next((str(c.get("id")) for c in comps.get("competitors", []) if c.get("homeAway") == "home"), None)
    for side in ("homeTeam", "awayTeam"):
        team = predictor.get(side) or {}
        if str(team.get("id")) == home_id and team.get("gameProjection") is not None:
            out["bpi_home"] = round(_num(team["gameProjection"]) / 100, 4) if _num(team["gameProjection"]) is not None else None
    if out["bpi_home"] is None and (predictor.get("homeTeam") or {}).get("gameProjection") is not None:
        value = _num(predictor["homeTeam"]["gameProjection"])
        out["bpi_home"] = round(value / 100, 4) if value is not None else None
    for p in summary.get("pickcenter") or []:
        if p.get("spread") is None and p.get("overUnder") is None:
            continue
        # ESPN's `spread` is from the home team's side: -10.5 means home favoured by 10.5.
        out["market_spread_home"] = _num(p.get("spread"))
        out["market_total"] = _num(p.get("overUnder"))
        out["market_provider"] = (p.get("provider") or {}).get("name")
        out["ml_home"] = _num((p.get("homeTeamOdds") or {}).get("moneyLine"))
        out["ml_away"] = _num((p.get("awayTeamOdds") or {}).get("moneyLine"))
        break
    return out


def parse_injury_list(data: dict) -> list[dict]:
    """League-wide /injuries -> one row per player."""
    rows = []
    for team in data.get("injuries", []):
        team_id = str(team.get("id"))
        for i in team.get("injuries", []):
            rows.append(_injury_row(team_id, i))
    return rows


def parse_game_injuries(summary: dict) -> list[dict]:
    rows = []
    for team in summary.get("injuries", []) or []:
        team_id = str((team.get("team") or {}).get("id"))
        for i in team.get("injuries", []):
            rows.append(_injury_row(team_id, i))
    return rows


def _injury_row(team_id: str, i: dict) -> dict:
    athlete = i.get("athlete") or {}
    details = i.get("details") or {}
    fantasy = (details.get("fantasyStatus") or {}).get("description")
    return {
        "team_id": team_id,
        "athlete_id": str(athlete["id"]) if athlete.get("id") else None,
        "name": athlete.get("displayName"),
        "status": i.get("status"),
        "fantasy_status": fantasy,
        "injury": details.get("type"),
        "return_date": details.get("returnDate"),
        "comment": i.get("shortComment"),
        "updated": i.get("date"),
    }


def parse_standings(data: dict) -> list[dict]:
    """ESPN's standings feed as conferences of rows, best seed first (values as ESPN displays them)."""
    conferences = []
    for child in data.get("children", []):
        entries = []
        for e in (child.get("standings") or {}).get("entries", []):
            stats = {s.get("name") or s.get("abbreviation"): s.get("displayValue") for s in e.get("stats", [])}
            entries.append({
                "abbr": (e.get("team") or {}).get("abbreviation"),
                "name": (e.get("team") or {}).get("displayName"),
                "wins": stats.get("wins"), "losses": stats.get("losses"), "pct": stats.get("winPercent"),
                "gb": stats.get("gamesBehind"), "seed": stats.get("playoffSeed"), "streak": stats.get("streak"),
                "last10": stats.get("Last Ten Games"), "home": stats.get("Home"), "road": stats.get("Road"),
                "diff": stats.get("differential"),
            })
        entries.sort(key=lambda r: int(r["seed"]) if (r["seed"] or "").isdigit() else 99)
        conferences.append({"name": child.get("name"), "teams": entries})
    return conferences
