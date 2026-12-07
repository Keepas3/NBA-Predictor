"""Write the JSON files the website reads (config.SITE_DATA_DIR).

    meta.json                 generated time, season, model summary, backtest headline
    days/index.json           every date with games this season (+ the coming week)
    days/YYYY-MM-DD.json      that day's games: status, score, forecast / locked forecast, grade
    games/{id}.json           one game: breakdown, players, benchmarks, result
    teams/{ABBR}.json         one team: ratings, rating history, roster values, schedule
    ratings.json              power ratings, best first
    standings.json            conference standings (ESPN)
    track-record.json         graded locked forecasts vs benchmarks
    predictions-{season}.csv  every locked forecast, for download
    players.json              this season's per-game averages, everyone who has played or is on a roster
    players/{id}.json         one player: bio, injury, model value, this season's game log, every season's averages
    players/{id}/{season}.json  one player's game log in an earlier season (rows as lists; see LOG_COLUMNS)
    seasons/index.json        every season on file, newest first, with its first and last game date
    seasons/{season}/         a finished season: games.json (every result), standings.json (final, with
                              each team's playoff finish), players.json (regular-season averages); and
                              playoffs.json (playoff averages) for any season with playoff games so far
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import math
import shutil
import time
from pathlib import Path

import numpy as np
import pandas as pd

from nba_predictor import config
from nba_predictor.ingest import espn, parse
from nba_predictor.model.engine import ReplayState
from nba_predictor.model.predict import ModelParams
from nba_predictor.tracking import grade
from nba_predictor.tracking import locks as lock_rules

log = logging.getLogger(__name__)


def _abbr(team_id: str) -> str:
    t = config.teams().get(str(team_id))
    return t.abbr if t else str(team_id)


CSV_FIRST = ["date", "game_id", "away", "home", "basis", "locked_at", "tip_utc", "p_home", "away_pts", "home_pts",
             "margin", "total", "final_away", "final_home"]


def _write_predictions_csv(path: Path, predictions: list[dict], games: pd.DataFrame) -> None:
    """Every locked forecast, readable on its own: team abbreviations and the final score next to the numbers."""
    finals = games[(games["state"] == "post") & games["completed"]].set_index("game_id")[["home_pts", "away_pts"]]
    rows = []
    for p in predictions:
        row = {k: v for k, v in p.items() if k not in ("steps", "players", "benchmarks")} | (p.get("benchmarks") or {})
        row["away"], row["home"] = _abbr(p["away_id"]), _abbr(p["home_id"])
        if p["game_id"] in finals.index:
            final = finals.loc[p["game_id"]]
            row["final_home"], row["final_away"] = int(final["home_pts"]), int(final["away_pts"])
        rows.append(row)
    df = pd.DataFrame(rows)
    first = [c for c in CSV_FIRST if c in df.columns]
    df[first + [c for c in df.columns if c not in first]].to_csv(path, index=False, lineterminator="\n")


def _write(root: Path, rel: str, data) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False, default=_default), encoding="utf-8")


def _default(o):
    if hasattr(o, "item"):
        return o.item()
    if isinstance(o, (dt.date, dt.datetime)):
        return o.isoformat()
    raise TypeError(type(o))


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if f != f else f


def team_json(t: config.Team) -> dict:
    return {"id": t.id, "abbr": t.abbr, "name": t.name, "short": t.short_name, "color": t.color,
            "alt_color": t.alt_color, "conference": t.conference, "division": t.division}


def export(
    games: pd.DataFrame,
    state: ReplayState,
    forecasts: dict[str, dict],
    predictions: list[dict],
    params: ModelParams,
    availability,
    history: dict[str, dict[str, float]],
    now: dt.datetime,
    out_dir: Path | None = None,
    box: pd.DataFrame | None = None,
    past_standings: dict[int, list[dict]] | None = None,
    schedule: list[dt.date] | None = None,
) -> str:
    """`schedule`: every game date of the current season (ESPN's calendar). Dates past the coming week go in
    days/index.json with `games: null`, so the site's calendar can show the rest of the season."""
    """Write every file; returns a hash of the content (ignoring generated_at)."""
    out_dir = out_dir or config.SITE_DATA_DIR
    tmp = out_dir.with_name(out_dir.name + ".tmp")
    if tmp.exists():
        shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True, exist_ok=True)

    today = config.today_et(now)
    season = int(games.loc[games["date"] <= (today + dt.timedelta(days=7)).isoformat(), "season"].max())
    season_games = games[(games["season"] == season)].copy()
    locks: dict[str, dict[str, dict]] = {}
    for p in predictions:
        locks.setdefault(p["game_id"], {})[p["basis"]] = p
    graded = grade.graded_rows(predictions, games)
    graded_by_id = graded.set_index("game_id").to_dict("index") if not graded.empty else {}

    ratings = state.ratings.solve()
    ranked = sorted(config.teams().values(), key=lambda t: ratings.team(t.id).net, reverse=True)
    rank = {t.id: i + 1 for i, t in enumerate(ranked)}

    def game_summary(g) -> dict:
        lock = locks.get(g.game_id, {})
        locked = lock.get("final") or lock.get("early")
        live = forecasts.get(g.game_id)
        shown = live if (g.state == "pre" and live) else locked
        postponed = g.state == "post" and not bool(g.completed)  # ESPN reports 0-0 for these
        out = {
            "id": g.game_id,
            "date": g.date,
            "tip": g.tip_utc,
            "state": g.state,
            "detail": g.status_detail,
            "home": _abbr(g.home_id),
            "away": _abbr(g.away_id),
            "home_pts": None if postponed else _num(g.home_pts),
            "away_pts": None if postponed else _num(g.away_pts),
            "postponed": postponed,
            "neutral": bool(g.neutral),
            "note": g.note if isinstance(g.note, str) else None,
            "lock": "final" if "final" in lock else ("early" if "early" in lock else None),
            "has_page": bool(lock or live),  # same rule as the games/{id}.json files below
        }
        if shown:
            out["forecast"] = {k: shown[k] for k in ("p_home", "home_pts", "away_pts", "margin", "total")}
            out["forecast"]["source"] = "live" if shown is live else f"locked-{locked['basis']}"
        if g.game_id in graded_by_id:
            r = graded_by_id[g.game_id]
            out["grade"] = {"correct": bool(r["correct"]), "basis": r["basis"],
                            "margin_error": round(r["pred_margin"] - r["margin"], 1),
                            "total_error": round(r["pred_total"] - r["total"], 1)}
        return out

    # days
    window_end = (today + dt.timedelta(days=7)).isoformat()
    day_index = []
    for date_str, day_games in season_games[season_games["date"] <= window_end].groupby("date"):
        rows = [game_summary(g) for g in day_games.sort_values(["tip_utc", "game_id"]).itertuples(index=False)]
        _write(tmp, f"days/{date_str}.json", {"date": date_str, "games": rows})
        day_index.append({"date": date_str, "games": len(rows)})
    # the rest of the season: game dates only, matchups come with the weekly window
    later = sorted({d.isoformat() for d in schedule or []} - {d["date"] for d in day_index})
    day_index += [{"date": d, "games": None} for d in later if d > window_end]
    _write(tmp, "days/index.json", {"season": season, "today": today.isoformat(), "days": day_index})

    # games (detail): upcoming with forecasts, and anything locked this season
    for g in season_games.itertuples(index=False):
        lock = locks.get(g.game_id, {})
        live = forecasts.get(g.game_id)
        if not lock and not live:
            continue
        detail = {
            **game_summary(g),
            "venue": g.venue if isinstance(g.venue, str) else None,
            "current": live if g.state == "pre" else None,
            "locks": lock,
            "teams": {"home": team_json(config.teams()[g.home_id]), "away": team_json(config.teams()[g.away_id])},
            "injuries": {side: _team_injuries(availability, tid) for side, tid in (("home", g.home_id), ("away", g.away_id))},
            "records": {side: "{}-{}".format(*state.record_of(season, tid)) for side, tid in (("home", g.home_id), ("away", g.away_id))},
        }
        if g.game_id in graded_by_id:
            detail["graded"] = graded_by_id[g.game_id]
        _write(tmp, f"games/{g.game_id}.json", detail)

    # ratings
    rating_rows = []
    for t in ranked:
        r = ratings.team(t.id)
        w, l = state.record_of(season, t.id)
        rating_rows.append({"rank": rank[t.id], "abbr": t.abbr, "name": t.name, "net": round(r.net, 2),
                            "off": round(r.off, 2), "def": round(r.deff, 2), "pace": round(ratings.pace + r.pace, 1),
                            "record": f"{w}-{l}", "conference": t.conference})
    _write(tmp, "ratings.json", {"as_of": state.last_day, "home_court_per100": round(ratings.home, 2),
                                 "league_eff": round(ratings.mu, 1), "teams": rating_rows})

    # teams
    for t in config.teams().values():
        tg = season_games[(season_games["home_id"] == t.id) | (season_games["away_id"] == t.id)]
        schedule = [game_summary(g) for g in tg.sort_values("date").itertuples(index=False)]
        _write(tmp, f"teams/{t.abbr}.json", {
            "team": team_json(t),
            "rank": rank[t.id],
            "rating": next(r for r in rating_rows if r["abbr"] == t.abbr),
            "history": [{"date": d, "net": round(v.get(t.id, 0.0), 2)} for d, v in sorted(history.items())],
            "roster": _roster(state, availability, params, t.id, today.toordinal()),
            "injuries": _team_injuries(availability, t.id),
            "schedule": schedule,
        })

    # players: a list with season averages, and a page each (bio, game log, every season)
    index, pages = _players(box, games, season, state, availability, params, today, locks)
    _write(tmp, "players.json", {"season": season, "season_label": config.season_label(season), "players": index,
                                 # everyone with a page (past seasons too), so any box score can link its players
                                 "page_ids": sorted(pages)})
    for pid, page in pages.items():
        for s, rows in page.pop("_past_logs").items():
            _write(tmp, f"players/{pid}/{s}.json", {"season": s, "label": config.season_label(s), "columns": LOG_COLUMNS, "games": rows})
        _write(tmp, f"players/{pid}.json", page)

    # finished seasons: results, final standings, player averages
    _archive(tmp, games, season, pages, past_standings or {})

    # standings, with each team's last five results and next game (the home page's table)
    extras = _form_and_next(season_games, locks, forecasts, today)
    try:
        _write(tmp, "standings.json", _standings(extras))
    except Exception as exc:
        log.warning("standings failed: %s", exc)
        _write(tmp, "standings.json", {"conferences": []})

    # track record
    summary = grade.summarize(graded, predictions)
    graded_list = [] if graded.empty else [
        {k: (None if isinstance(v, float) and v != v else v) for k, v in row.items()}
        for row in graded.assign(home=graded["home_id"].map(_abbr), away=graded["away_id"].map(_abbr))
        .drop(columns=["home_id", "away_id"]).to_dict("records")
    ]
    _write(tmp, "track-record.json", {"summary": summary, "games": graded_list})
    if predictions:
        _write_predictions_csv(tmp / f"predictions-{season}.csv", [p for p in predictions if p.get("season") == season], games)

    backtest_path = config.CONFIG_DIR / "backtest_summary.json"
    meta = {
        "season": season,
        "season_label": config.season_label(season),
        "today": today.isoformat(),
        "model_version": params.version,
        "sigma": params.rating.sigma,
        "half_life_days": round(math.log(2) / params.rating.xi) if params.rating.xi > 0 else None,
        "season_carry": params.rating.season_carry,
        "status_probs": params.status_probs,
        "not_listed_prob": params.not_listed_prob,
        "lock_windows": {"early_hours": lock_rules.EARLY_LOCK_HOURS, "final_start_min": lock_rules.FINAL_WINDOW_START_MIN,
                         "final_end_min": lock_rules.FINAL_WINDOW_END_MIN},
        "ratings_as_of": state.last_day,
        "backtest": json.loads(backtest_path.read_text(encoding="utf-8")) if backtest_path.exists() else None,
        "teams": [team_json(t) for t in sorted(config.teams().values(), key=lambda t: t.abbr)],
    }
    _write(tmp, "meta.json", meta)
    digest = _hash_dir(tmp)
    meta["generated_at"] = now.astimezone(dt.UTC).isoformat(timespec="seconds")
    meta["content_hash"] = digest
    _write(tmp, "meta.json", meta)

    _swap_in(tmp, out_dir)
    return digest


def _swap_in(tmp: Path, out_dir: Path) -> None:
    """Put the new export in place: a folder rename, so readers never see half of it.
    On Windows a file watcher (the Vite dev server) can hold the folders open and block
    the rename; then copy over the old export instead and remove what it no longer has."""
    for attempt in range(4):
        try:
            if out_dir.exists():
                shutil.rmtree(out_dir)
            tmp.replace(out_dir)
            return
        except PermissionError:
            time.sleep(0.25 * (attempt + 1))
    log.info("folder rename blocked (a file watcher?); copying the export into place instead")
    shutil.copytree(tmp, out_dir, dirs_exist_ok=True)
    fresh = {path.relative_to(tmp) for path in tmp.rglob("*") if path.is_file()}
    for path in [p for p in out_dir.rglob("*") if p.is_file()]:
        if path.relative_to(out_dir) not in fresh:
            path.unlink()
    shutil.rmtree(tmp, ignore_errors=True)


def _hash_dir(root: Path) -> str:
    h = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if path.is_file():
            h.update(str(path.relative_to(root)).encode())
            h.update(path.read_bytes())
    return h.hexdigest()[:16]


def _team_injuries(availability, team_id: str) -> list[dict]:
    if availability is None:
        return []
    rows = [i for i in availability.injuries.values() if i.get("team_id") == team_id]
    return [{"id": i.get("athlete_id"), **{k: i.get(k) for k in ("name", "status", "injury", "return_date", "comment", "updated")}}
            for i in rows]


def _roster(state: ReplayState, availability, params: ModelParams, team_id: str, day: int) -> list[dict]:
    if availability is None:
        return []
    out = []
    for a in availability.rosters.get(team_id, []):
        athlete_id = str(a.get("id"))
        injury = availability.injury_for(team_id, athlete_id, a.get("displayName"))
        minutes = state.players.recent_minutes(athlete_id)
        vb = state.players.box_value(athlete_id, day)
        vo = state.players.onoff_value(athlete_id, day)
        impact = (params.k_box * vb + params.k_onoff * vo) * minutes / 48.0
        p = state.players.players.get(athlete_id)
        out.append({
            "id": athlete_id,
            "name": a.get("displayName"),
            "pos": (a.get("position") or {}).get("abbreviation"),
            "jersey": a.get("jersey"),
            "minutes": round(minutes, 1) if p else None,
            "games": p.season_games if p and p.season == state.last_season else 0,
            "impact": round(impact, 2) if p else None,
            "status": injury.get("status") if injury else None,
            "injury": injury.get("injury") if injury else None,
        })
    out.sort(key=lambda r: (r["impact"] is None, -(r["impact"] or 0)))
    return out


FORM_GAMES = 5
SHOOTING = (("fg", "fgm", "fga"), ("tp", "tpm", "tpa"), ("ft", "ftm", "fta"))
COUNTING = ("pts", "reb", "ast", "stl", "blk", "tov", "pf")


def _int(v):
    return None if v is None or (isinstance(v, float) and v != v) else int(round(float(v)))


# summed per player and season; with games, starts and the +/- sum and count they make the averages
TOTALS = ["min", *COUNTING, "fgm", "fga", "tpm", "tpa", "ftm", "fta"]


def _add_totals(parts: list[dict]) -> dict | None:
    return {k: sum(t[k] for t in parts) for k in parts[0]} if parts else None


def _round(x: float, digits: int = 1) -> float:
    # numpy's rounding takes an exact half up the way people expect (323 / 20 = 16.15 -> 16.2); Python's
    # round() sees 16.15 as the float just below it and gives 16.1
    return float(np.round(x, digits))


def _from_totals(t: dict | None) -> dict:
    """Per-game averages over the games a player actually played (DNPs never count)."""
    gp = int(t["gp"]) if t else 0
    if not gp:
        return {"gp": 0}
    out = {"gp": gp, "gs": int(t["gs"]), "min": _round(t["min"] / gp)}
    out.update({k: _round(t[k] / gp) for k in COUNTING})
    for name, made, tried in SHOOTING:
        out[f"{name}_pct"] = _round(t[made] / t[tried], 3) if t[tried] > 0 else None
        out[f"{made}"] = _round(t[made] / gp)
        out[f"{tried}"] = _round(t[tried] / gp)
    out["pm"] = _round(t["pm_sum"] / t["pm_n"]) if t["pm_n"] else None
    return out


def _players(box, games, season, state, availability, params, today, locks) -> tuple[list[dict], dict[str, dict]]:
    """This season's list (everyone who has played or is on a roster) and a page for everyone on file.

    Built in whole-table passes (one sort, one pass for every log line, one grouped sum for every average),
    since doing it player by player took over a minute."""
    if box is None or box.empty:
        return [], {}
    meta = games[["game_id", "season", "season_type", "home_id", "away_id", "home_pts", "away_pts"]]
    b = box.merge(meta, on="game_id", how="inner")
    b = b[b["home_id"].map(config.is_franchise) & b["away_id"].map(config.is_franchise)].copy()
    b["athlete_id"] = b["athlete_id"].astype(str)
    b["reb"] = b["oreb"] + b["dreb"]
    b["played"] = ~b["dnp"].astype(bool) & (b["min"].fillna(0) > 0)
    b["season"] = b["season"].astype(int)
    b["season_type"] = b["season_type"].astype(int)
    b = b.sort_values(["athlete_id", "date", "game_id"], kind="stable").reset_index(drop=True)  # oldest first

    lines = _log_lines(b, locks)
    played = b[b["played"]]
    totals: dict[str, dict[tuple, dict]] = {}  # athlete -> (season, season_type) -> totals
    if not played.empty:
        grouped = played.groupby(["athlete_id", "season", "season_type"], sort=True)
        sums = grouped[TOTALS].sum()
        sums["gp"] = grouped.size()
        sums["gs"] = grouped["starter"].sum()
        sums["pm_sum"] = played["pm"].fillna(0).groupby([played["athlete_id"], played["season"], played["season_type"]]).sum()
        sums["pm_n"] = played["pm"].notna().groupby([played["athlete_id"], played["season"], played["season_type"]]).sum()
        for (aid, s, t), row in sums.to_dict("index").items():
            totals.setdefault(aid, {})[(s, t)] = row
    # the teams of each player's season, in the order he played for them
    teams_of: dict[str, dict[tuple, list[str]]] = {}
    for (aid, s, t), ids in played.groupby(["athlete_id", "season", "season_type"])["team_id"]:
        teams_of.setdefault(aid, {})[(s, t)] = [_abbr(x) for x in dict.fromkeys(ids)]

    on_roster: dict[str, tuple[str, dict]] = {}
    if availability is not None:
        for team_id, athletes in availability.rosters.items():
            for a in athletes:
                on_roster[str(a.get("id"))] = (team_id, a)
    this_season = set(played.loc[played["season"] == season, "athlete_id"])
    wanted = this_season | set(on_roster)  # the list: this season; the pages: everyone on file
    day = today.toordinal()

    index, pages = [], {}
    for aid, positions in b.groupby("athlete_id", sort=False).indices.items():
        rows = b.iloc[positions]
        if not rows["played"].any() and aid not in wanted:
            continue
        team_id, a = on_roster.get(aid, (None, {}))
        if team_id is None:
            team_id = rows.loc[rows["played"], "team_id"].iloc[-1] if rows["played"].any() else rows["team_id"].iloc[-1]
        last = rows.iloc[-1]
        name = a.get("displayName") or last["name"]
        pos = (a.get("position") or {}).get("abbreviation") or (last["pos"] if isinstance(last["pos"], str) else None)
        by_season: dict[int, list[dict]] = {}
        for i, s in zip(positions, rows["season"].tolist()):
            by_season.setdefault(s, []).append(lines[i])
        pages[aid] = _player_page(aid, name, pos, team_id, a, season, by_season, totals.get(aid, {}), teams_of.get(aid, {}),
                                  state, availability, params, day)
        if aid not in wanted:
            continue
        index.append({"id": aid, "name": name, "team": _abbr(team_id) if team_id else None, "pos": pos,
                      "status": (pages[aid]["injury"] or {}).get("status"),
                      "impact": (pages[aid]["value"] or {}).get("impact"), **pages[aid]["averages"]})
    # roster players without a single box row anywhere (signed, never played): bio only
    for aid in set(on_roster) - set(pages):
        team_id, a = on_roster[aid]
        name = a.get("displayName")
        pos = (a.get("position") or {}).get("abbreviation")
        pages[aid] = _player_page(aid, name, pos, team_id, a, season, {}, {}, {}, state, availability, params, day)
        index.append({"id": aid, "name": name, "team": _abbr(team_id), "pos": pos,
                      "status": (pages[aid]["injury"] or {}).get("status"), "impact": None, "gp": 0})
    index.sort(key=lambda r: (-(r.get("pts") or 0), r["name"] or ""))
    return index, pages


def _player_page(aid, name, pos, team_id, a, season, by_season, totals, teams, state, availability, params, day) -> dict:
    """One player's page. `by_season`: his log lines per season, oldest first; `totals` and `teams`:
    keyed by (season, season_type)."""
    injury = availability.injury_for(team_id, aid, name) if (availability is not None and team_id) else None
    p = state.players.players.get(aid)
    cur = by_season.get(season, [])
    value = None
    if p is not None and (a or cur):  # a value only for someone who could play for a team now
        minutes = state.players.recent_minutes(aid)
        vb, vo = state.players.box_value(aid, day), state.players.onoff_value(aid, day)
        value = {"impact": round((params.k_box * vb + params.k_onoff * vo) * minutes / 48.0, 2), "minutes": round(minutes, 1)}
    log = cur[::-1]  # newest first
    # earlier seasons' logs go in files of their own (players/{id}/{season}.json), read only when asked for
    past_logs = {s: [_compact_log_row(r) for r in reversed(lines)] for s, lines in sorted(by_season.items()) if s != season}

    def lines_of(season_type: int) -> tuple[list[dict], dict | None]:
        keys = sorted(k for k in totals if k[1] == season_type)
        out = [{"season": s, "label": config.season_label(s), "teams": teams.get((s, t), []), **_from_totals(totals[(s, t)])}
               for s, t in keys]
        return out, (_from_totals(_add_totals([totals[k] for k in keys])) if len(keys) > 1 else None)

    seasons, all_seasons = lines_of(2)
    playoffs, all_playoffs = lines_of(3)  # not the play-in, which the NBA counts in neither
    return {
        "id": aid, "name": name, "pos": pos, "team": _abbr(team_id) if team_id else None,
        "on_roster": bool(a), "jersey": a.get("jersey"), "age": a.get("age"), "height": a.get("height"),
        "weight": a.get("weight"), "experience": a.get("experience"), "college": a.get("college"),
        "headshot": bool(a.get("headshot")),
        "injury": {k: injury.get(k) for k in ("status", "injury", "return_date", "comment")} if injury else None,
        "value": value, "averages": _from_totals(totals.get((season, 2))), "seasons": seasons,
        "last_season": seasons[-1]["label"] if seasons else None,
        # every regular-season game on file (box scores go back to 2021-22)
        "all_seasons": all_seasons,
        "playoffs": playoffs,
        "all_playoffs": all_playoffs,
        "log": log,
        "log_seasons": sorted(past_logs),
        "_past_logs": past_logs,  # written to their own files by export(), not into this page
    }


def _log_lines(b: pd.DataFrame, locks: dict) -> list[dict]:
    """Every row of `b` as a game log line: the game, his team's result, and his stats (or why he sat).
    One pass over plain lists; pandas row iteration was most of the export's time."""
    abbr = {tid: _abbr(tid) for tid in set(b["home_id"]) | set(b["away_id"])}
    cols = ["game_id", "date", "team_id", "home_id", "away_id", "home_pts", "away_pts", "starter", "season_type", "played",
            "reason", "min", *COUNTING, "fgm", "fga", "tpm", "tpa", "ftm", "fta", "pm"]
    out = []
    for r in zip(*(b[c].tolist() for c in cols)):
        v = dict(zip(cols, r))
        home = v["team_id"] == v["home_id"]
        us, them = (v["home_pts"], v["away_pts"]) if home else (v["away_pts"], v["home_pts"])
        known = us == us and them == them and us is not None and them is not None
        row = {"id": v["game_id"], "date": v["date"], "opp": abbr[v["away_id"] if home else v["home_id"]], "home": bool(home),
               "result": ("W" if us > them else "L") if known else None,
               "score": f"{_int(us)}-{_int(them)}" if known else None,
               "starter": bool(v["starter"]), "type": int(v["season_type"]), "playoffs": v["season_type"] == 3,
               "has_page": v["game_id"] in locks}
        if not v["played"]:
            row["dnp"] = v["reason"] if isinstance(v["reason"], str) and v["reason"] else "Did not play"
        else:
            row.update({k: _int(v[k]) for k in ("min", *COUNTING)})
            row.update({n: f"{_int(v[m])}-{_int(v[t])}" for n, m, t in SHOOTING})
            row["pm"] = _int(v["pm"])
        out.append(row)
    return out


# A past season's log row as a list (about a third of the size): these columns, or for a game he sat out
# the first eight and then the reason.
LOG_COLUMNS = ["id", "date", "opp", "home", "result", "score", "starter", "type",
               "min", "pts", "reb", "ast", "stl", "blk", "tov", "pf", "fg", "tp", "ft", "pm"]


def _compact_log_row(row: dict) -> list:
    head = [row[k] if k not in ("home", "starter") else int(row[k]) for k in LOG_COLUMNS[:8]]
    return head + ([row["dnp"]] if "dnp" in row else [row.get(k) for k in LOG_COLUMNS[8:]])


PLAYOFF_ROUNDS = {1: "Lost 1st round", 2: "Lost 2nd round", 3: "Lost conf. finals", 4: "Lost Finals"}


def _playoff_finish(season_games: pd.DataFrame) -> dict[str, str]:
    """Per team abbreviation, how far it went: "Champion", "Lost Finals", ..., "Lost play-in".
    Rounds are counted as distinct playoff opponents; teams that missed out entirely are absent."""
    done = season_games[(season_games["state"] == "post") & season_games["completed"]]
    out: dict[str, str] = {}
    for g in done[done["season_type"] == 5].itertuples(index=False):
        for tid in (g.home_id, g.away_id):
            out[_abbr(tid)] = "Lost play-in"
    playoffs = done[done["season_type"] == 3].sort_values("date")
    for t in config.teams().values():
        mine = playoffs[(playoffs["home_id"] == t.id) | (playoffs["away_id"] == t.id)]
        if mine.empty:
            continue
        opponents = list(dict.fromkeys(g.away_id if g.home_id == t.id else g.home_id for g in mine.itertuples(index=False)))
        rounds = len(opponents)
        result = PLAYOFF_ROUNDS.get(rounds, f"Lost round {rounds}")
        if rounds == 4:
            last = mine[(mine["home_id"] == opponents[-1]) | (mine["away_id"] == opponents[-1])]
            wins = sum((g.home_pts > g.away_pts) == (g.home_id == t.id) for g in last.itertuples(index=False))
            if wins >= 4:
                result = "Champion"
        out[t.abbr] = result
    return out


def _archive(tmp: Path, games: pd.DataFrame, current: int, pages: dict[str, dict], past_standings: dict[int, list[dict]]) -> None:
    """seasons/index.json; for each finished season its games, final standings and player averages; and for
    any season with playoff games (this one too, from the first), the players' playoff averages."""

    def player_rows(key: str, season: int) -> list[dict]:
        out = []
        for page in pages.values():
            line = next((s for s in page.get(key, []) if s["season"] == season), None)
            if line:
                out.append({"id": page["id"], "name": page["name"], "team": line["teams"][-1], "teams": line["teams"],
                            "pos": page["pos"], **{k: v for k, v in line.items() if k not in ("season", "label", "teams")}})
        return sorted(out, key=lambda r: (-(r.get("pts") or 0), r["name"] or ""))

    franchise = games[games["home_id"].map(config.is_franchise) & games["away_id"].map(config.is_franchise)]
    index = []
    for season, sg in sorted(franchise.groupby("season"), key=lambda kv: -int(kv[0])):
        season = int(season)
        label = config.season_label(season)
        playoff_players = player_rows("playoffs", season)
        if playoff_players:
            _write(tmp, f"seasons/{season}/playoffs.json", {"season": season, "season_label": label, "players": playoff_players})
        index.append({"season": season, "label": label, "first": sg["date"].min(), "last": sg["date"].max(),
                      "playoffs": bool(playoff_players)})
        if season >= current:
            continue
        sg = sg[(sg["state"] == "post") & sg["completed"]].sort_values(["date", "tip_utc", "game_id"])
        rows = []
        for g in sg.itertuples(index=False):
            periods = int(g.periods) if g.periods == g.periods and g.periods else 4
            rows.append({"id": g.game_id, "date": g.date, "tip": g.tip_utc if isinstance(g.tip_utc, str) else None,
                         "type": int(g.season_type), "away": _abbr(g.away_id), "home": _abbr(g.home_id),
                         "away_pts": _int(g.away_pts), "home_pts": _int(g.home_pts), "ot": max(periods - 4, 0),
                         "note": g.note if isinstance(g.note, str) and g.note else None})
        _write(tmp, f"seasons/{season}/games.json", {"season": season, "games": rows})

        conferences = past_standings.get(season)
        if conferences:
            regular = sg[sg["season_type"] == 2]
            extras = _form_and_next(regular, dict.fromkeys(regular["game_id"]), {}, dt.date.max)
            for abbr, finish in _playoff_finish(sg).items():
                extras.setdefault(abbr, {})["playoffs"] = finish
            _write(tmp, f"seasons/{season}/standings.json", _standings(extras, conferences))

        _write(tmp, f"seasons/{season}/players.json", {"season": season, "season_label": label, "players": player_rows("seasons", season)})
    _write(tmp, "seasons/index.json", {"current": current, "seasons": index})


def _form_and_next(season_games: pd.DataFrame, locks: dict, forecasts: dict, today: dt.date) -> dict[str, dict]:
    """Per team abbreviation: its last FORM_GAMES results (oldest first) and its next game."""
    done = season_games[(season_games["state"] == "post") & season_games["completed"]].sort_values(["date", "tip_utc"])
    upcoming = season_games[(season_games["state"] != "post") & (season_games["date"] >= today.isoformat())]
    upcoming = upcoming.sort_values(["date", "tip_utc"])
    out: dict[str, dict] = {}
    for t in config.teams().values():
        form = []
        for g in done[(done["home_id"] == t.id) | (done["away_id"] == t.id)].tail(FORM_GAMES).itertuples(index=False):
            home = g.home_id == t.id
            us, them = (g.home_pts, g.away_pts) if home else (g.away_pts, g.home_pts)
            form.append({"id": g.game_id, "date": g.date, "opp": _abbr(g.away_id if home else g.home_id), "home": home,
                         "result": "W" if us > them else "L", "score": f"{int(us)}-{int(them)}",
                         "has_page": g.game_id in locks})
        nxt = None
        mine = upcoming[(upcoming["home_id"] == t.id) | (upcoming["away_id"] == t.id)]
        if not mine.empty:
            g = next(mine.itertuples(index=False))
            home = g.home_id == t.id
            f = forecasts.get(g.game_id) or (locks.get(g.game_id, {}).get("final") or locks.get(g.game_id, {}).get("early"))
            nxt = {"id": g.game_id, "date": g.date, "tip": g.tip_utc, "state": g.state, "opp": _abbr(g.away_id if home else g.home_id),
                   "home": home, "p_win": (round(f["p_home"] if home else 1 - f["p_home"], 3) if f else None),
                   "has_page": bool(f)}
        out[t.abbr] = {"form": form, "next": nxt}
    return out


def _standings(extras: dict[str, dict] | None = None, conferences: list[dict] | None = None) -> dict:
    """Conference standings (ESPN's live feed unless `conferences` is given), each row with its extras."""
    if conferences is None:
        conferences = parse.parse_standings(espn.standings())
    return {"conferences": [{"name": c["name"], "teams": [{**r, **(extras or {}).get(r["abbr"], {})} for r in c["teams"]]}
                            for c in conferences]}
