"""Grid-search the rating parameters (decay, season carry, ridge) on the tuning seasons.

    uv run python scripts/tune.py            # print the table
    uv run python scripts/tune.py --write    # put the best into config/params.json

Scores the base model only (ratings + home court), by log loss with sigma fitted per
setting, on 2022-23..2024-25. The 2025-26 holdout is never looked at here.
Then run scripts/backtest.py --write-params to refit the layers on top.
"""

from __future__ import annotations

import dataclasses
import json
import sys
import time

from nba_predictor import config, store
from nba_predictor.eval import backtest
from nba_predictor.model.engine import replay


def main() -> None:
    games = store.load_games()
    rows = []
    started = time.time()
    for params in backtest.rating_params_grid():
        _, records = replay(games, None, params)
        score = backtest.rating_grid_score(records)
        rows.append((score["log_loss"], params, score))
        print(f"xi={params.xi:<7} carry={params.season_carry:<4} ridge={params.ridge:<5} "
              f"log_loss={score['log_loss']:.5f} margin_rmse={score['margin_rmse']:.3f} sigma={score['sigma']:.2f}", flush=True)
    rows.sort(key=lambda r: r[0])
    best = rows[0][1]
    print(f"\nbest: {best}  ({time.time() - started:.0f}s)")
    if "--write" in sys.argv:
        path = config.CONFIG_DIR / "params.json"
        raw = json.loads(path.read_text(encoding="utf-8"))
        rating = raw.get("rating", {})
        rating.update({k: v for k, v in dataclasses.asdict(best).items() if k in ("xi", "season_carry", "ridge", "ridge_pace")})
        raw["rating"] = rating
        path.write_text(json.dumps(raw, indent=1) + "\n", encoding="utf-8")
        print("wrote", path)


if __name__ == "__main__":
    main()
