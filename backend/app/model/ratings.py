"""PCFB spread model: opponent-adjusted offense/defense ratings.

The model treats every team's points in a game as

    points(team vs opp) = mu + offense[team] - defense[opp] +/- hfa/2

where ``mu`` is the league-average scoring level, ``offense`` is how many
points a team scores above average, ``defense`` is how many points a team
*prevents* relative to average (higher is better) and ``hfa`` is home-field
advantage expressed as a margin (home gets +hfa/2, away gets -hfa/2; 0 on a
neutral site).

Ratings are fit by weighted ridge regression toward a *preseason prior*:

    minimise  sum_i w_i (points_i - x_i . beta)^2  +  sum_j lambda_j (beta_j - prior_j)^2

* ``w_i`` decays exponentially with how long ago the game was played
  (``half_life_weeks``), so recent form matters more.
* Lopsided scores are dampened past ``blowout_cap`` so running up the score
  against a weak opponent doesn't inflate a rating.
* ``prior_j`` comes from last season's final rating (regressed by
  ``carryover``) plus a roster-talent adjustment (247 Sports talent
  composite z-score x ``talent_coef``). ``prior_weight`` is roughly how many
  games of evidence the prior is worth, so it dominates in September and
  fades as real results accumulate.
* All non-FBS opponents are pooled into a single "FCS" pseudo-team.

Everything in this module is pure Python + numpy so it can be unit tested and
re-used without a database.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field, fields
from typing import Iterable, Mapping, Sequence

import numpy as np

FCS_KEY = -1  # pseudo-team id for every non-FBS opponent
DEFAULT_SIGMA = 16.0  # fallback std-dev of margin errors (points)


@dataclass(frozen=True)
class GameRecord:
    season: int
    order: float  # chronological index in weeks (larger = later)
    home: int
    away: int
    home_points: float
    away_points: float
    neutral: bool = False
    game_id: int | None = None  # CFBD game id, when known

    @property
    def margin(self) -> float:
        return self.home_points - self.away_points


@dataclass(frozen=True)
class ModelParams:
    prior_weight: float = 3.0  # strength of preseason prior, ~ games of evidence
    carryover: float = 0.6  # fraction of last season's rating carried forward
    talent_coef: float = 4.0  # net-rating points per 1 SD of roster talent
    half_life_weeks: float = 10.0  # recency decay of game weights
    blowout_cap: float = 28.0  # margin beyond which scoring is dampened
    blowout_excess: float = 0.3  # fraction of margin beyond the cap that counts
    league_avg_points: float = 28.0  # prior for mu
    hfa_prior: float = 2.5  # prior for home-field advantage (points of margin)
    hfa_prior_weight: float = 10.0
    fcs_prior_net: float = -25.0  # prior net rating of the pooled FCS team
    # Offense prior moves this many points per SD of returning production (share of last season's
    # offensive PPA that returns). Chosen on 2018-2022 walk-forward, validated on 2023-2024.
    returning_coef: float = 2.0
    # Final margin = blend of the points, EPA/play and success-rate ratings (weights fitted on
    # 2018-2024 walk-forward predictions; see README). Used only when efficiency data exists.
    blend_points: float = 0.817
    blend_ppa: float = 0.038
    blend_success: float = 0.363

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Mapping | None) -> "ModelParams":
        known = {f.name for f in fields(cls)}
        return cls(**{k: float(v) for k, v in (data or {}).items() if k in known})

    def replace(self, **changes) -> "ModelParams":
        return ModelParams(**{**self.to_dict(), **changes})


@dataclass
class Ratings:
    mu: float
    hfa: float
    offense: dict[int, float]
    defense: dict[int, float]
    games_played: dict[int, int] = field(default_factory=dict)

    def net(self, team: int) -> float:
        return self.offense.get(team, 0.0) + self.defense.get(team, 0.0)

    def project(self, team_a: int, team_b: int, home: int | None = None) -> tuple[float, float]:
        """Projected points for (team_a, team_b). ``home=None`` means neutral site."""
        h = 0.0
        if home is not None and home == team_a:
            h = self.hfa / 2
        elif home is not None and home == team_b:
            h = -self.hfa / 2
        pa = self.mu + self.offense.get(team_a, 0.0) - self.defense.get(team_b, 0.0) + h
        pb = self.mu + self.offense.get(team_b, 0.0) - self.defense.get(team_a, 0.0) - h
        return pa, pb

    def predict_margin(self, team_a: int, team_b: int, home: int | None = None) -> float:
        pa, pb = self.project(team_a, team_b, home)
        return pa - pb


@dataclass
class SeasonData:
    season: int
    teams: list[int]  # FBS team ids for this season
    games: list[GameRecord]  # completed games (non-FBS teams mapped to FCS_KEY)
    talent_z: dict[int, float] = field(default_factory=dict)
    returning_z: dict[int, float] = field(default_factory=dict)  # returning production, z-scored


@dataclass
class BacktestResult:
    n: int
    mae: float
    rmse: float
    bias: float
    winner_accuracy: float
    per_season: dict[int, dict] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


# --------------------------------------------------------------------------
# Core fitting
# --------------------------------------------------------------------------

def dampen_scores(pf: float, pa: float, cap: float, excess: float) -> tuple[float, float]:
    """Shrink the winner's score so only ``excess`` of margin beyond ``cap`` counts."""
    margin = pf - pa
    if cap <= 0 or abs(margin) <= cap:
        return pf, pa
    adj = (abs(margin) - cap) * (1.0 - excess)
    return (pf - adj, pa) if margin > 0 else (pf, pa - adj)


def fit_ratings(
    games: Sequence[GameRecord],
    priors: Mapping[int, tuple[float, float]],
    params: ModelParams,
    teams: Iterable[int] = (),
) -> Ratings:
    keys = set(teams) | set(priors)
    for g in games:
        keys.add(g.home)
        keys.add(g.away)
    keys = sorted(keys)
    idx = {k: i for i, k in enumerate(keys)}
    n = len(keys)
    ncol = 2 + 2 * n
    off0, def0 = 2, 2 + n

    prior_vec = np.zeros(ncol)
    lam = np.full(ncol, params.prior_weight, dtype=float)
    prior_vec[0], lam[0] = params.league_avg_points, 1e-3
    prior_vec[1], lam[1] = params.hfa_prior, params.hfa_prior_weight
    for k, (po, pd) in priors.items():
        i = idx[k]
        prior_vec[off0 + i] = po
        prior_vec[def0 + i] = pd

    games_played = {k: 0 for k in keys}
    if games:
        last = max(g.order for g in games)
        decay = math.log(2) / params.half_life_weeks if params.half_life_weeks > 0 else 0.0
        m = 2 * len(games)
        X = np.zeros((m, ncol))
        y = np.zeros(m)
        w = np.zeros(m)
        for j, g in enumerate(games):
            hp, ap = dampen_scores(g.home_points, g.away_points, params.blowout_cap, params.blowout_excess)
            wt = math.exp(-decay * (last - g.order))
            hv = 0.0 if g.neutral else 0.5
            h, a = idx[g.home], idx[g.away]
            r = 2 * j
            X[r, 0], X[r, 1], X[r, off0 + h], X[r, def0 + a] = 1.0, hv, 1.0, -1.0
            y[r], w[r] = hp, wt
            r += 1
            X[r, 0], X[r, 1], X[r, off0 + a], X[r, def0 + h] = 1.0, -hv, 1.0, -1.0
            y[r], w[r] = ap, wt
            games_played[g.home] += 1
            games_played[g.away] += 1
        XtW = X.T * w
        A = XtW @ X + np.diag(lam)
        b = XtW @ y + lam * prior_vec
    else:
        A = np.diag(lam)
        b = lam * prior_vec

    beta = np.linalg.solve(A, b)
    return Ratings(
        mu=float(beta[0]),
        hfa=float(beta[1]),
        offense={k: float(beta[off0 + i]) for k, i in idx.items()},
        defense={k: float(beta[def0 + i]) for k, i in idx.items()},
        games_played=games_played,
    )


def build_priors(
    teams: Iterable[int],
    prev: Ratings | None,
    talent_z: Mapping[int, float],
    params: ModelParams,
    returning_z: Mapping[int, float] | None = None,
) -> dict[int, tuple[float, float]]:
    priors: dict[int, tuple[float, float]] = {}
    for t in teams:
        if prev is not None and t in prev.offense:
            po, pd = params.carryover * prev.offense[t], params.carryover * prev.defense[t]
        elif t == FCS_KEY:
            po = pd = params.fcs_prior_net / 2
        else:
            po = pd = 0.0
        if t != FCS_KEY and t in talent_z:
            bump = params.talent_coef * talent_z[t] / 2
            po, pd = po + bump, pd + bump
        if returning_z and t in returning_z:
            po += params.returning_coef * returning_z[t]
        priors[t] = (po, pd)
    return priors


def fit_season(
    sd: SeasonData,
    prev: Ratings | None,
    params: ModelParams,
    games: Sequence[GameRecord] | None = None,
) -> Ratings:
    teams = list(sd.teams) + [FCS_KEY]
    priors = build_priors(teams, prev, sd.talent_z, params, sd.returning_z)
    return fit_ratings(sd.games if games is None else games, priors, params, teams)


def fit_chain(seasons: Sequence[SeasonData], params: ModelParams) -> dict[int, Ratings]:
    """Fit seasons oldest -> newest, each using the previous final ratings as its prior."""
    finals: dict[int, Ratings] = {}
    prev = None
    for sd in sorted(seasons, key=lambda s: s.season):
        prev = fit_season(sd, prev, params)
        finals[sd.season] = prev
    return finals


# --------------------------------------------------------------------------
# Evaluation
# --------------------------------------------------------------------------

def _metrics(pairs: list[tuple[float, float]]) -> dict:
    if not pairs:
        return {"n": 0, "mae": float("nan"), "rmse": float("nan"), "bias": float("nan"), "winner_accuracy": float("nan")}
    pred = np.array([p for p, _ in pairs])
    actual = np.array([a for _, a in pairs])
    err = pred - actual
    decided = (pred != 0) & (actual != 0)
    acc = float(np.mean(np.sign(pred[decided]) == np.sign(actual[decided]))) if decided.any() else float("nan")
    return {
        "n": int(len(pairs)),
        "mae": float(np.mean(np.abs(err))),
        "rmse": float(np.sqrt(np.mean(err**2))),
        "bias": float(np.mean(err)),
        "winner_accuracy": acc,
    }


def walk_forward(
    seasons: Sequence[SeasonData],
    params: ModelParams,
    eval_seasons: Iterable[int] | None = None,
) -> dict[int, list[tuple[GameRecord, float]]]:
    """Predict every FBS-vs-FBS game of the eval seasons using only games played before its week.

    Returns ``{season: [(game, predicted home margin), ...]}``. By default every season except
    the oldest is evaluated (the oldest has no prior-season ratings to start from).
    """
    ordered = sorted(seasons, key=lambda s: s.season)
    eval_set = {s.season for s in ordered[1:]} if eval_seasons is None else set(eval_seasons)

    out: dict[int, list[tuple[GameRecord, float]]] = {}
    prev: Ratings | None = None
    for sd in ordered:
        if sd.season in eval_set and sd.games:
            teams = list(sd.teams) + [FCS_KEY]
            priors = build_priors(teams, prev, sd.talent_z, params, sd.returning_z)
            preds: list[tuple[GameRecord, float]] = []
            for o in sorted({g.order for g in sd.games}):
                train = [g for g in sd.games if g.order < o]
                test = [g for g in sd.games if g.order == o and g.home != FCS_KEY and g.away != FCS_KEY]
                if not test:
                    continue
                r = fit_ratings(train, priors, params, teams)
                for g in test:
                    preds.append((g, r.predict_margin(g.home, g.away, home=None if g.neutral else g.home)))
            out[sd.season] = preds
        prev = fit_season(sd, prev, params)
    return out


def backtest(
    seasons: Sequence[SeasonData],
    params: ModelParams,
    eval_seasons: Iterable[int] | None = None,
) -> BacktestResult:
    """Walk-forward accuracy (MAE, RMSE, bias, straight-up) over the eval seasons. See ``walk_forward``."""
    return summarize(walk_forward(seasons, params, eval_seasons))


def summarize(preds: Mapping[int, Sequence[tuple[GameRecord, float]]]) -> BacktestResult:
    """Accuracy metrics for ``walk_forward`` output."""
    per_season: dict[int, dict] = {}
    all_pairs: list[tuple[float, float]] = []
    for season, items in preds.items():
        pairs = [(pred, g.margin) for g, pred in items]
        per_season[season] = _metrics(pairs)
        all_pairs.extend(pairs)
    return BacktestResult(per_season=per_season, **_metrics(all_pairs))


def tune(
    seasons: Sequence[SeasonData],
    base: ModelParams | None = None,
    grid: Mapping[str, Sequence[float]] | None = None,
    eval_seasons: Iterable[int] | None = None,
    progress=None,
) -> tuple[ModelParams, BacktestResult, list[tuple[dict, float]]]:
    """Small grid search minimising walk-forward MAE."""
    import itertools

    base = base or ModelParams()
    grid = grid or {
        "prior_weight": [2.0, 3.0, 5.0],
        "carryover": [0.5, 0.65, 0.8],
        "talent_coef": [2.0, 4.0, 6.0],
        "half_life_weeks": [6.0, 10.0, 20.0],
    }
    names = list(grid)
    best: tuple[ModelParams, BacktestResult] | None = None
    history: list[tuple[dict, float]] = []
    combos = list(itertools.product(*(grid[n] for n in names)))
    for i, combo in enumerate(combos, 1):
        p = base.replace(**dict(zip(names, combo)))
        res = backtest(seasons, p, eval_seasons)
        history.append((dict(zip(names, combo)), res.mae))
        if best is None or res.mae < best[1].mae:
            best = (p, res)
        if progress:
            progress(i, len(combos), dict(zip(names, combo)), res.mae)
    assert best is not None
    return best[0], best[1], history


# --------------------------------------------------------------------------
# Efficiency ratings and the blend
# --------------------------------------------------------------------------

EFFICIENCY_STATS = ("ppa", "success_rate")  # per-play offensive stats, x100, garbage time excluded


def efficiency_params(base: ModelParams, stat: str) -> ModelParams:
    """Settings for an opponent-adjusted rating of a per-play stat (x100), scaled from the points model.

    Same recency and carryover as the points model; no blowout damping; no returning-production bump
    (validated that way). PPA/play x100 is roughly 1/0.7 of points; success rate is a percentage.
    """
    if stat == "ppa":
        return base.replace(blowout_cap=0.0, league_avg_points=15.0, talent_coef=base.talent_coef / 0.7,
                            fcs_prior_net=-25.0 / 0.7, hfa_prior=2.5 / 0.7, returning_coef=0.0)
    if stat == "success_rate":
        return base.replace(blowout_cap=0.0, league_avg_points=42.0, talent_coef=3.0,
                            fcs_prior_net=-12.0, hfa_prior=1.5, returning_coef=0.0)
    raise ValueError(stat)


def blend_weights(params: ModelParams) -> dict[str, float]:
    return {"points": params.blend_points, "ppa": params.blend_ppa, "success_rate": params.blend_success}


def blend_ratings(points: Ratings, others: Mapping[str, Ratings], params: ModelParams) -> Ratings:
    """One Ratings whose margins are the blend and whose totals are the points model's.

    For each team, net = sum of weight x (offense + defense) over the models, and the scoring
    tendency (offense - defense) comes from the points model alone. Splitting them back into
    offense = (net + tendency)/2 and defense = (net - tendency)/2 reproduces both exactly, since a
    neutral-site margin depends only on net and a total only on mu and tendency.
    """
    if not others:
        return points
    w = blend_weights(params)
    teams = set(points.offense) | set(points.defense)
    offense, defense = {}, {}
    for t in teams:
        net = w["points"] * points.net(t) + sum(w[k] * r.net(t) for k, r in others.items())
        tendency = points.offense.get(t, 0.0) - points.defense.get(t, 0.0)
        offense[t], defense[t] = (net + tendency) / 2, (net - tendency) / 2
    hfa = w["points"] * points.hfa + sum(w[k] * r.hfa for k, r in others.items())
    return Ratings(mu=points.mu, hfa=hfa, offense=offense, defense=defense, games_played=points.games_played)


def blended_walk_forward(
    points: Sequence[SeasonData],
    efficiency: Mapping[str, Sequence[SeasonData]],
    params: ModelParams,
    eval_seasons: Iterable[int] | None = None,
) -> dict[int, list[tuple[GameRecord, float]]]:
    """``walk_forward`` for the blended model. Games missing efficiency data use the points prediction."""
    eval_seasons = None if eval_seasons is None else list(eval_seasons)
    base = walk_forward(points, params, eval_seasons)
    if not efficiency:
        return base
    w = blend_weights(params)
    eff = {k: {g.game_id: p for items in walk_forward(sds, efficiency_params(params, k), eval_seasons).values()
               for g, p in items}
           for k, sds in efficiency.items()}
    out: dict[int, list[tuple[GameRecord, float]]] = {}
    for season, items in base.items():
        preds = []
        for g, p in items:
            if all(g.game_id in e for e in eff.values()):
                p = w["points"] * p + sum(w[k] * eff[k][g.game_id] for k in eff)
            preds.append((g, p))
        out[season] = preds
    return out


def win_probability(margin: float, sigma: float) -> float:
    sigma = sigma if sigma and sigma > 0 else DEFAULT_SIGMA
    return 0.5 * (1.0 + math.erf(margin / (sigma * math.sqrt(2.0))))
