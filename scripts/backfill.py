"""One-off history download: every game of the given seasons, with box scores.

    uv run python scripts/backfill.py              # 2021-22 through today
    uv run python scripts/backfill.py 2025 2026    # just those seasons (ESPN years)

About 1,300 scoreboard days and 6,500 box scores for five seasons, at 90 requests a
minute roughly 1.5 hours. Safe to stop and rerun: finished days and box scores are
cached in cache/ and already-stored games are skipped. Writes into STATE_DIR.
"""

from __future__ import annotations

import logging
import sys
import time

from nba_predictor import config, store
from nba_predictor.ingest import sync


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    today = config.today_et()
    current = today.year + (1 if today.month >= 8 else 0)
    seasons = [int(a) for a in sys.argv[1:]] or list(range(config.FIRST_SEASON, current + 1))
    games = store.load_games()
    for season in seasons:
        started = time.time()
        days = [d for d in sync.season_calendar(season, today) if d <= today]
        logging.info("season %s: %d game days", config.season_label(season), len(days))
        games = sync.sync_days(games, days, today)
        store.save_games(games)
        # Box scores in chunks, saving as we go so an interrupted run keeps its progress.
        total = 0
        while filled := sync.fetch_missing_boxes(games, seasons=[season], limit=250):
            total += filled
            store.save_games(games)
            logging.info("season %s: %d box scores so far", config.season_label(season), total)
        logging.info("season %s done in %.0fs", config.season_label(season), time.time() - started)


if __name__ == "__main__":
    main()
