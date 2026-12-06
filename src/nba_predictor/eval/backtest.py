"""Walk-forward backtest: fit layer coefficients on tuning seasons, judge on a held-out one.

Every record comes from `engine.replay`, so each game is predicted only from games
before its date (ratings are refit each morning). Layers are fitted in order on the
residuals of the previous ones: availability on base-model residuals, schedule on
what is left after availability (a rested star shows up on the injury report, so
fitting schedule second keeps it from claiming that effect). A coefficient whose 95%
bootstrap interval includes zero is set to zero.

Caveat stated wherever results are shown: availability here is known perfectly from
the box score (who actually played). Live forecasts only have the injury report, so
live results will be somewhat worse than this backtest.
"""

from __future__ import annotations

import dataclasses
import math

import numpy as np
import pandas as pd

from nba_predictor.eval import metrics
from nba_predictor.model.predict import ModelParams
from nba_predictor.model.ratings import RatingParams, norm_cdf
from nba_predictor.model.schedule import FEATURES

WARMUP_SEASONS = (2022,)
TUNE_SEASONS = (2023, 2024, 2025)
HOLDOUT_SEASON = 2026  # 2025-26: never used for fitting anything


def frame(records: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(records)
    df["won"] = (df["margin"] > 0).astype(float)
    return df


def fit_sigma(margin_pred: np.ndarray, won: np.ndarray) -> float:
    grid = np.arange(8.0, 20.01, 0.1)
    losses = [metrics.log_loss(_phi(margin_pred / s), won).mean() for s in grid]
    return float(grid[int(np.argmin(losses))])


def _phi(x: np.ndarray) -> np.ndarray:
    from math import erf, sqrt

    return 0.5 * (1.0 + np.vectorize(erf)(np.asarray(x, float) / sqrt(2.0)))


def _avail_X(df: pd.DataFrame) -> np.ndarray:
    return np.column_stack([df["h_box"] - df["a_box"], df["h_onoff"] - df["a_onoff"]])


def layer_margins(df: pd.DataFrame, params: ModelParams, layers: tuple[str, ...]) -> tuple[np.ndarray, np.ndarray]:
    margin = df["base_margin"].to_numpy(float).copy()
    total = df["base_total"].to_numpy(float) + params.rating.total_offset
    if "availability" in layers and "h_box" in df:
        X = _avail_X(df)
        margin += np.clip(X @ np.array([params.k_box, params.k_onoff]), -params.avail_cap, params.avail_cap)
        total += np.clip(params.k_box_total * (df["h_box"] + df["a_box"]).to_numpy(float), -params.avail_cap, params.avail_cap)
    if "schedule" in layers:
        sd = df[[f"sd_{f}" for f in FEATURES]].to_numpy(float)
        ss = df[[f"ss_{f}" for f in FEATURES]].to_numpy(float)
        margin += np.clip(sd @ np.array([params.sched_margin.get(f, 0.0) for f in FEATURES]), -params.sched_cap, params.sched_cap)
        total += np.clip(ss @ np.array([params.sched_total.get(f, 0.0) for f in FEATURES]), -params.sched_cap, params.sched_cap)
    return margin, total


def fit_layers(tune: pd.DataFrame, params: ModelParams) -> tuple[ModelParams, dict]:
    """Fit availability, schedule, total offset and sigma on the tuning seasons."""
    report: dict = {}
    p = dataclasses.replace(params)
    total_offset = float((tune["total"] - tune["base_total"]).mean())
    p.rating = dataclasses.replace(p.rating, total_offset=round(total_offset, 2))
    report["total_offset"] = total_offset

    r0 = (tune["margin"] - tune["base_margin"]).to_numpy(float)
    if "h_box" in tune:
        X = _avail_X(tune)
        coef, lo, hi = metrics.bootstrap_coefs(X, r0)
        keep = (lo > 0) | (hi < 0)
        p.k_box, p.k_onoff = [float(c) if k else 0.0 for c, k in zip(coef, keep)]
        report["availability"] = {name: {"coef": float(c), "lo": float(l), "hi": float(h), "kept": bool(k)}
                                  for name, c, l, h, k in zip(("k_box", "k_onoff"), coef, lo, hi, keep)}
        t0 = (tune["total"] - tune["base_total"] - total_offset).to_numpy(float)
        Xt = (tune["h_box"] + tune["a_box"]).to_numpy(float)[:, None]
        coef_t, lo_t, hi_t = metrics.bootstrap_coefs(Xt, t0)
        p.k_box_total = float(coef_t[0]) if (lo_t[0] > 0 or hi_t[0] < 0) else 0.0
        report["availability"]["k_box_total"] = {"coef": float(coef_t[0]), "lo": float(lo_t[0]), "hi": float(hi_t[0]),
                                                 "kept": p.k_box_total != 0.0}
    m_after, t_after = layer_margins(tune, p, ("availability",))
    r1 = tune["margin"].to_numpy(float) - m_after
    t1 = tune["total"].to_numpy(float) - t_after
    sd = tune[[f"sd_{f}" for f in FEATURES]].to_numpy(float)
    ss = tune[[f"ss_{f}" for f in FEATURES]].to_numpy(float)
    report["schedule_margin"], p.sched_margin = _fit_schedule(sd, r1)
    report["schedule_total"], p.sched_total = _fit_schedule(ss, t1)
    m_final, _ = layer_margins(tune, p, ("availability", "schedule"))
    sigma = fit_sigma(m_final, tune["won"].to_numpy(float))
    p.rating = dataclasses.replace(p.rating, sigma=round(sigma, 2))
    report["sigma"] = sigma
    return p, report


def _fit_schedule(X: np.ndarray, y: np.ndarray) -> tuple[dict, dict[str, float]]:
    coef, lo, hi = metrics.bootstrap_coefs(X, y, ridge=25.0)
    report, kept = {}, {}
    for f, c, l, h in zip(FEATURES, coef, lo, hi):
        keep = bool(l > 0 or h < 0)
        report[f] = {"coef": float(c), "lo": float(l), "hi": float(h), "kept": keep}
        if keep:
            kept[f] = round(float(c), 3)
    return report, kept


def evaluate(df: pd.DataFrame, params: ModelParams, tune: pd.DataFrame | None = None) -> dict:
    """Metrics per layer stack on `df`, each variant with its own sigma fitted on `tune`."""
    won = df["won"].to_numpy(float)
    out = {}
    variants = {
        "base": (),
        "base+availability": ("availability",),
        "base+schedule": ("schedule",),
        "full": ("availability", "schedule"),
    }
    per_game = {}
    for name, layers in variants.items():
        sigma = params.rating.sigma
        if tune is not None:
            m_tune, _ = layer_margins(tune, params, layers)
            sigma = fit_sigma(m_tune, tune["won"].to_numpy(float))
        margin, total = layer_margins(df, params, layers)
        prob = _phi(margin / sigma)
        out[name] = {**metrics.summary(prob, won, margin, df["margin"], total, df["total"]), "sigma": sigma}
        per_game[name] = metrics.log_loss(prob, won)
        per_game[name + "_brier"] = metrics.brier(prob, won)
    home_rate = float(tune["won"].mean()) if tune is not None else 0.58
    out["always_home"] = metrics.summary(np.full(len(df), home_rate), won)
    better = []
    for (hw, hl), (aw, al) in zip(df["home_record"], df["away_record"]):
        hp = hw / (hw + hl) if hw + hl else 0.5
        ap = aw / (aw + al) if aw + al else 0.5
        better.append(1.0 if hp >= ap else 0.0)
    out["better_record"] = {"n": len(df), "accuracy": float(np.mean(np.array(better) == won))}
    comparisons = {}
    for name in ("base+availability", "base+schedule", "full"):
        comparisons[f"{name} vs base (log loss)"] = metrics.paired_bootstrap(per_game[name], per_game["base"])
        comparisons[f"{name} vs base (brier)"] = metrics.paired_bootstrap(per_game[name + "_brier"], per_game["base_brier"])
    out["comparisons"] = {k: {"mean_diff": v[0], "lo": v[1], "hi": v[2]} for k, v in comparisons.items()}
    out["calibration"] = metrics.calibration(_phi(layer_margins(df, params, ("availability", "schedule"))[0] / params.rating.sigma), won)
    return out


def rating_grid_score(records: list[dict]) -> dict:
    """Base-model quality of one rating-parameter setting on the tuning seasons."""
    df = frame(records)
    tune = df[df["season"].isin(TUNE_SEASONS)]
    margin = tune["base_margin"].to_numpy(float)
    won = tune["won"].to_numpy(float)
    sigma = fit_sigma(margin, won)
    return {
        "log_loss": float(metrics.log_loss(_phi(margin / sigma), won).mean()),
        "margin_rmse": float(math.sqrt(np.mean((tune["margin"] - margin) ** 2))),
        "total_rmse": float(math.sqrt(np.mean((tune["total"] - tune["base_total"] - (tune["total"] - tune["base_total"]).mean()) ** 2))),
        "sigma": sigma,
        "n": len(tune),
    }


def rating_params_grid() -> list[RatingParams]:
    grid = []
    for xi in (0.005, 0.0075, 0.01, 0.015, 0.02):
        for carry in (0.4, 0.7, 1.0):
            for ridge in (2.0, 5.0, 10.0):
                grid.append(RatingParams(xi=xi, season_carry=carry, ridge=ridge, ridge_pace=ridge))
    return grid


__all__ = ["frame", "fit_layers", "evaluate", "rating_grid_score", "rating_params_grid", "norm_cdf"]
