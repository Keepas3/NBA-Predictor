"""One pipeline run. Identical and idempotent every time, so a skipped or dropped run loses nothing.

    uv run python -m nba_predictor.tick

1. Scoreboards from two days ago to a week ahead; box scores for newly finished games.
2. Replay all finished games through the model (about a minute).
3. Injury report and rosters; forecasts for every game not yet started.
4. Lock what is due (early: within 24 h; final: 40 to 5 minutes before tip).
5. Export the site JSON; write state.json for the next run's quick due-check.

Prints `changed=true|false` (also to $GITHUB_OUTPUT) telling the workflow whether the
site needs a new deploy.
"""

from __future__ import annotations

import datetime as dt
import logging
import os
import time

from nba_predictor import config, store
from nba_predictor.export import site
from nba_predictor.ingest import sync
from nba_predictor.live import forecast_upcoming, load_availability, record_unreplayed
from nba_predictor.model.engine import finished_games, replay
from nba_predictor.model.predict import ModelParams
from nba_predictor.tracking import locks

log = logging.getLogger("tick")
LOOKBACK_DAYS = 2
LOOKAHEAD_DAYS = 7
BOX_RETRY_DAYS = 7  # keep asking ESPN for a missing box score this long after the game


def run(now: dt.datetime | None = None) -> bool:
    started = time.time()
    now = now or dt.datetime.now(dt.UTC)
    today = config.today_et(now)
    params = ModelParams.load()

    games = store.load_games()
    days = [today + dt.timedelta(days=d) for d in range(-LOOKBACK_DAYS, LOOKAHEAD_DAYS + 1)]
    games = sync.sync_days(games, days, today)
    filled = sync.fetch_missing_boxes(games, since=today - dt.timedelta(days=BOX_RETRY_DAYS))
    store.save_games(games)
    log.info("scoreboards synced, %d new box scores", filled)

    seasons = sorted({int(s) for s in games["season"].dropna()})
    current_season = int(games.loc[games["date"] <= days[-1].isoformat(), "season"].max())
    box = store.load_box([s for s in seasons if s >= current_season - 2])
    history: dict[str, dict[str, float]] = {}
    state, _ = replay(games, box, params.rating, params.player, collect=False, history=history, history_season=current_season)
    log.info("replayed through %s", state.last_day)

    upcoming = games[(games["state"] == "pre") & (games["date"] >= today.isoformat()) & (games["date"] <= days[-1].isoformat())]
    upcoming = upcoming[upcoming["home_id"].isin(list(config.teams())) & upcoming["away_id"].isin(list(config.teams()))]
    record_unreplayed(state, games, set(finished_games(games)["game_id"]) | set(upcoming["game_id"]), today)
    availability = load_availability(set(config.teams()))
    forecasts = forecast_upcoming(state, upcoming, availability, params)
    log.info("%d forecasts", len(forecasts))

    predictions = store.read_jsonl(locks.PREDICTIONS_FILE)
    due = locks.due_locks(games, predictions, now)
    if due:
        n = locks.lock(due, forecasts, now)
        log.info("locked %d forecasts: %s", n, due)
        predictions = store.read_jsonl(locks.PREDICTIONS_FILE)

    previous = store.read_state()
    # every season of box scores, for the player pages (season-by-season averages)
    past = sync.sync_past_standings(s for s in seasons if s < current_season)
    try:  # the season's game dates for the site's calendar (one scoreboard request, cached for a day)
        schedule = sync.season_calendar(current_season, today)
    except Exception as exc:
        log.warning("season calendar unavailable: %s", exc)
        schedule = []
    digest = site.export(games, state, forecasts, predictions, params, availability, history, now, box=store.load_box(),
                         past_standings=past, schedule=schedule)
    changed = digest != previous.get("export_hash")
    store.write_state(_next_state(games, predictions, now, digest))
    log.info("export %s (%s) in %.0fs", digest, "changed" if changed else "unchanged", time.time() - started)
    _github_output("changed", "true" if changed else "false")
    return changed


def _next_state(games, predictions, now: dt.datetime, digest: str) -> dict:
    """What scripts/due_check.py needs: upcoming tips and their lock status, games awaiting results."""
    have = locks.locked_bases(predictions)
    horizon = now + dt.timedelta(days=3)
    upcoming = []
    awaiting = []
    for g in games.itertuples(index=False):
        if not isinstance(g.tip_utc, str):
            continue
        tip = dt.datetime.fromisoformat(g.tip_utc)
        bases = have.get(g.game_id, set())
        if g.state == "pre" and now < tip <= horizon:
            upcoming.append({"id": g.game_id, "tip": g.tip_utc, "early": bool(bases), "final": "final" in bases})
        elif g.state == "in" or (g.state == "pre" and now - dt.timedelta(days=1) < tip <= now):
            awaiting.append({"id": g.game_id, "tip": g.tip_utc})  # live, or running late
        elif g.state == "post" and g.completed and not g.has_box and tip >= now - dt.timedelta(days=3):
            awaiting.append({"id": g.game_id, "tip": g.tip_utc})  # final, box score not out yet
    return {
        "last_run": now.astimezone(dt.UTC).isoformat(timespec="seconds"),
        "export_hash": digest,
        "upcoming": sorted(upcoming, key=lambda r: r["tip"]),
        "awaiting_results": sorted(awaiting, key=lambda r: r["tip"]),
    }


def _github_output(key: str, value: str) -> None:
    line = f"{key}={value}"
    print(line)
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(line + "\n")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    run()


if __name__ == "__main__":
    main()
