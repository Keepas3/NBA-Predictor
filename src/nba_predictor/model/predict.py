"""Combine the layers into one forecast with a breakdown of every step.

    margin = base margin (ratings + home court)
           + availability   (k_box * box diff + k_onoff * on/off diff, capped)
           + schedule       (sum of coefficient x feature diff, capped)
    total  = base total + total_offset + schedule total effect (capped)
    P(home win) = Phi(margin / sigma)
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

from nba_predictor import config
from nba_predictor.model.players import PlayerParams
from nba_predictor.model.ratings import RatingParams, norm_cdf
from nba_predictor.model.schedule import FEATURES

# Chance a player with this ESPN injury status plays. Starting guesses (unverified):
# statuses are snapshotted at every lock so these can be refit from real outcomes.
DEFAULT_STATUS_PROBS = {
    "out": 0.0,
    "doubtful": 0.15,
    "questionable": 0.5,
    "day-to-day": 0.65,
    "probable": 0.9,
    "suspension": 0.0,
}
NOT_LISTED_PROB = 0.98


@dataclass
class ModelParams:
    rating: RatingParams = field(default_factory=RatingParams)
    player: PlayerParams = field(default_factory=PlayerParams)
    k_box: float = 0.0
    k_onoff: float = 0.0
    k_box_total: float = 0.0
    avail_cap: float = 12.0
    sched_margin: dict[str, float] = field(default_factory=dict)
    sched_total: dict[str, float] = field(default_factory=dict)
    sched_cap: float = 4.0
    status_probs: dict[str, float] = field(default_factory=lambda: dict(DEFAULT_STATUS_PROBS))
    not_listed_prob: float = NOT_LISTED_PROB
    version: str = "0"

    @classmethod
    def load(cls) -> ModelParams:
        raw = config.params()
        return cls(
            rating=RatingParams(**raw.get("rating", {})),
            player=PlayerParams(**raw.get("player", {})),
            k_box=raw.get("k_box", 0.0),
            k_onoff=raw.get("k_onoff", 0.0),
            k_box_total=raw.get("k_box_total", 0.0),
            avail_cap=raw.get("avail_cap", 12.0),
            sched_margin=raw.get("sched_margin", {}),
            sched_total=raw.get("sched_total", {}),
            sched_cap=raw.get("sched_cap", 4.0),
            status_probs={**DEFAULT_STATUS_PROBS, **raw.get("status_probs", {})},
            not_listed_prob=raw.get("not_listed_prob", NOT_LISTED_PROB),
            version=raw.get("version", "0"),
        )

    def to_json(self) -> dict:
        d = asdict(self)
        return d

    def play_probability(self, status: str | None) -> float:
        if not status:
            return self.not_listed_prob
        return self.status_probs.get(status.strip().lower(), 0.5)


def _clip(x: float, cap: float) -> float:
    return max(-cap, min(cap, x))


def combine(
    params: ModelParams,
    base: dict,
    sched: dict | None,
    avail_home: dict | None,
    avail_away: dict | None,
    layers: tuple[str, ...] = ("availability", "schedule"),
) -> dict:
    """Final forecast from the base prediction and layer features. Returns numbers + breakdown."""
    margin = base["margin"]
    total = base["total"] + params.rating.total_offset
    steps = [
        {"label": "Team ratings", "margin": base["margin"] - base.get("home_court_pts", 0.0)},
        {"label": "Home court", "margin": base.get("home_court_pts", 0.0)},
    ]
    avail_margin = 0.0
    if "availability" in layers and avail_home is not None and avail_away is not None:
        raw = params.k_box * (avail_home["box"] - avail_away["box"]) + params.k_onoff * (avail_home["onoff"] - avail_away["onoff"])
        avail_margin = _clip(raw, params.avail_cap)
        margin += avail_margin
        total += _clip(params.k_box_total * (avail_home["box"] + avail_away["box"]), params.avail_cap)
    steps.append({"label": "Injuries & roster", "margin": avail_margin})
    sched_margin = 0.0
    if "schedule" in layers and sched is not None:
        sched_margin = _clip(sum(params.sched_margin.get(f, 0.0) * sched["diff"].get(f, 0.0) for f in FEATURES), params.sched_cap)
        margin += sched_margin
        total += _clip(sum(params.sched_total.get(f, 0.0) * sched["sum"].get(f, 0.0) for f in FEATURES), params.sched_cap)
    steps.append({"label": "Rest & travel", "margin": sched_margin})
    p_home = norm_cdf(margin / params.rating.sigma)
    return {
        "p_home": p_home,
        "margin": margin,
        "total": total,
        "home_pts": (total + margin) / 2,
        "away_pts": (total - margin) / 2,
        "steps": steps,
        "avail_margin": avail_margin,
        "sched_margin": sched_margin,
    }


def player_term(params: ModelParams, row: dict) -> float:
    """Points of margin one player moves for his team (for the breakdown)."""
    return params.k_box * row["box_term"] + params.k_onoff * row["onoff_term"]
