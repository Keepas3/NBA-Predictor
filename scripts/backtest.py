"""Walk-forward backtest of the full model; optionally writes the fitted layer coefficients.

    uv run python scripts/backtest.py                 # report only
    uv run python scripts/backtest.py --write-params  # also update config/params.json

Seasons (ESPN years): 2022 warm-up only; 2023-2025 fit the layer coefficients and
sigma; 2026 (2025-26) is the untouched holdout every number in the summary comes
from. Rating parameters (decay, season carry, ridge) come from scripts/tune.py.

Writes reports/backtest.json (everything) and config/backtest_summary.json (the
headline numbers the website's Methodology page shows).
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import json
import sys
import time

from nba_predictor import config, store
from nba_predictor.eval import backtest
from nba_predictor.model.engine import replay
from nba_predictor.model.predict import ModelParams


def main() -> None:
    write = "--write-params" in sys.argv
    started = time.time()
    params = ModelParams.load()
    games = store.load_games()
    box = store.load_box()
    _, records = replay(games, box, params.rating, params.player)
    df = backtest.frame(records)
    tune = df[df["season"].isin(backtest.TUNE_SEASONS)]
    hold = df[df["season"] == backtest.HOLDOUT_SEASON]
    fitted, fit_report = backtest.fit_layers(tune, params)
    result = backtest.evaluate(hold, fitted, tune)
    current = df[df["season"] > backtest.HOLDOUT_SEASON]
    result_current = backtest.evaluate(current, fitted, tune) if len(current) > 50 else None

    report = {
        "generated": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "games": {"tune": len(tune), "holdout": len(hold), "current": len(current)},
        "fit": fit_report,
        "holdout": result,
        "current_season_so_far": result_current,
        "params": fitted.to_json(),
    }
    (config.ROOT / "reports").mkdir(exist_ok=True)
    (config.ROOT / "reports" / "backtest.json").write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    _print(report)

    if write:
        raw = json.loads((config.CONFIG_DIR / "params.json").read_text(encoding="utf-8"))
        raw["rating"] = dataclasses.asdict(fitted.rating)
        for key in ("k_box", "k_onoff", "k_box_total", "sched_margin", "sched_total"):
            raw[key] = getattr(fitted, key)
        raw["version"] = dt.date.today().isoformat()
        (config.CONFIG_DIR / "params.json").write_text(json.dumps(raw, indent=1) + "\n", encoding="utf-8")
        summary = {
            "holdout_season": config.season_label(backtest.HOLDOUT_SEASON),
            "tune_seasons": [config.season_label(s) for s in backtest.TUNE_SEASONS],
            "games": len(hold),
            "variants": {k: {m: v.get(m) for m in ("accuracy", "brier", "log_loss", "margin_mae", "total_mae")}
                         for k, v in result.items() if isinstance(v, dict) and "brier" in v},
            "better_record_accuracy": result["better_record"]["accuracy"],
            "comparisons": result["comparisons"],
            "coefficients": {"k_box": fitted.k_box, "k_onoff": fitted.k_onoff, "sched_margin": fitted.sched_margin,
                             "sched_total": fitted.sched_total, "sigma": fitted.rating.sigma},
            "caveat": "Availability in the backtest is known from box scores (who actually played); live forecasts only have the injury report.",
        }
        (config.CONFIG_DIR / "backtest_summary.json").write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
        print("wrote config/params.json and config/backtest_summary.json")
    print(f"done in {time.time() - started:.0f}s")


def _print(report: dict) -> None:
    print(f"games: {report['games']}")
    fit = report["fit"]
    print(f"sigma={fit['sigma']:.2f}  total_offset={fit['total_offset']:.2f}")
    for section in ("availability", "schedule_margin", "schedule_total"):
        print(f"[{section}]")
        for name, c in (fit.get(section) or {}).items():
            print(f"  {name:18s} {c['coef']:+.3f}  [{c['lo']:+.3f}, {c['hi']:+.3f}]  {'kept' if c['kept'] else 'dropped'}")
    for label in ("holdout", "current_season_so_far"):
        res = report.get(label)
        if not res:
            continue
        print(f"== {label} ==")
        for name, m in res.items():
            if isinstance(m, dict) and "accuracy" in m and name not in ("comparisons",):
                extras = "  ".join(f"{k}={m[k]:.4f}" for k in ("brier", "log_loss", "margin_mae", "total_mae") if m.get(k) is not None)
                print(f"  {name:18s} n={m['n']:5d} acc={m['accuracy']:.3f}  {extras}")
        for name, c in res["comparisons"].items():
            print(f"  {name:38s} {c['mean_diff']:+.5f} [{c['lo']:+.5f}, {c['hi']:+.5f}]")


if __name__ == "__main__":
    main()
