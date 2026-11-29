import random

import numpy as np
import pytest

from app.model.ratings import (
    FCS_KEY,
    GameRecord,
    ModelParams,
    SeasonData,
    backtest,
    dampen_scores,
    fit_chain,
    fit_ratings,
    fit_season,
    win_probability,
)


def synthetic_season(season, true_off, true_def, hfa=3.0, mu=28.0, weeks=13, noise=10.0, seed=0):
    rng = random.Random(seed)
    teams = list(true_off)
    games = []
    for week in range(1, weeks + 1):
        order = teams[:]
        rng.shuffle(order)
        for i in range(0, len(order) - 1, 2):
            h, a = order[i], order[i + 1]
            neutral = rng.random() < 0.1
            hv = 0 if neutral else hfa / 2
            hp = mu + true_off[h] - true_def[a] + hv + rng.gauss(0, noise / 1.4)
            ap = mu + true_off[a] - true_def[h] - hv + rng.gauss(0, noise / 1.4)
            games.append(GameRecord(season, week, h, a, max(0, round(hp)), max(0, round(ap)), neutral))
    return SeasonData(season=season, teams=teams, games=games)


def make_truth(n=40, seed=1):
    rng = np.random.default_rng(seed)
    off = {i: float(rng.normal(0, 7)) for i in range(1, n + 1)}
    dfn = {i: float(rng.normal(0, 7)) for i in range(1, n + 1)}
    return off, dfn


def test_dampen_scores():
    assert dampen_scores(70, 0, 28, 0.3) == pytest.approx((28 + 42 * 0.3, 0))
    assert dampen_scores(0, 70, 28, 0.3) == pytest.approx((0, 28 + 42 * 0.3))
    assert dampen_scores(31, 24, 28, 0.3) == (31, 24)


def test_recovers_true_ratings_and_hfa():
    off, dfn = make_truth()
    sd = synthetic_season(2024, off, dfn, weeks=40, noise=6.0)
    params = ModelParams(prior_weight=0.5, half_life_weeks=0, blowout_cap=0, hfa_prior_weight=0.01)
    r = fit_season(sd, None, params)
    true_net = np.array([off[t] + dfn[t] for t in sd.teams])
    est_net = np.array([r.net(t) for t in sd.teams])
    assert np.corrcoef(true_net, est_net)[0, 1] > 0.97
    assert r.hfa == pytest.approx(3.0, abs=1.0)
    assert r.mu == pytest.approx(28.0, abs=2.0)


def test_neutral_prediction_is_antisymmetric():
    off, dfn = make_truth(10)
    sd = synthetic_season(2024, off, dfn)
    r = fit_season(sd, None, ModelParams())
    assert r.predict_margin(1, 2) == pytest.approx(-r.predict_margin(2, 1))
    # home field moves the margin by exactly hfa
    assert r.predict_margin(1, 2, home=1) - r.predict_margin(1, 2) == pytest.approx(r.hfa / 2 * 2)


def test_no_games_returns_prior():
    params = ModelParams()
    r = fit_ratings([], {1: (5.0, 3.0), 2: (-2.0, -1.0)}, params)
    assert r.offense[1] == pytest.approx(5.0)
    assert r.defense[2] == pytest.approx(-1.0)
    assert r.mu == pytest.approx(params.league_avg_points)
    assert r.predict_margin(1, 2) == pytest.approx((5 + 3) - (-2 - 1))


def test_talent_prior_orders_teams_before_any_games():
    sd = SeasonData(2025, teams=[1, 2], games=[], talent_z={1: 1.5, 2: -1.0})
    r = fit_season(sd, None, ModelParams(talent_coef=4.0))
    assert r.predict_margin(1, 2) == pytest.approx(4.0 * 2.5)


def test_fcs_games_are_pooled():
    games = [GameRecord(2024, 1, 1, FCS_KEY, 56, 7), GameRecord(2024, 2, 2, FCS_KEY, 35, 14)]
    sd = SeasonData(2024, teams=[1, 2], games=games)
    r = fit_season(sd, None, ModelParams())
    assert FCS_KEY in r.offense
    assert r.net(FCS_KEY) < r.net(1)


def test_chain_and_backtest_beat_naive_baseline():
    off, dfn = make_truth(30)
    seasons = []
    for s in [2022, 2023, 2024]:
        # ratings drift a little year to year
        off = {k: 0.8 * v + np.random.default_rng(s).normal(0, 2) for k, v in off.items()}
        dfn = {k: 0.8 * v + np.random.default_rng(s + 99).normal(0, 2) for k, v in dfn.items()}
        seasons.append(synthetic_season(s, off, dfn, seed=s))
    finals = fit_chain(seasons, ModelParams())
    assert set(finals) == {2022, 2023, 2024}

    res = backtest(seasons, ModelParams())
    assert res.n > 0
    assert set(res.per_season) == {2023, 2024}
    naive_mae = np.mean([abs(g.margin) for sd in seasons[1:] for g in sd.games])
    assert res.mae < naive_mae
    assert res.winner_accuracy > 0.6


def test_win_probability():
    assert win_probability(0, 16) == pytest.approx(0.5)
    assert win_probability(16, 16) == pytest.approx(0.8413, abs=1e-3)
    assert win_probability(-7, 16) < 0.5


def test_params_roundtrip():
    p = ModelParams(prior_weight=4.0)
    assert ModelParams.from_dict({**p.to_dict(), "unknown": 1}) == p


# ---------------------------------------------------------------- efficiency blend + returning production
from app.model.ratings import (  # noqa: E402
    Ratings,
    blend_ratings,
    blended_walk_forward,
    build_priors,
    efficiency_params,
    walk_forward,
)


def _rand_ratings(seed, teams, scale):
    rng = np.random.default_rng(seed)
    return Ratings(mu=float(rng.normal(25, 2)), hfa=float(rng.normal(3, 0.5)),
                   offense={t: float(rng.normal(0, scale)) for t in teams},
                   defense={t: float(rng.normal(0, scale)) for t in teams})


def test_blend_ratings_reproduces_blended_margins_and_points_totals():
    teams = list(range(1, 9))
    pts, ppa, sr = _rand_ratings(1, teams, 7), _rand_ratings(2, teams, 9), _rand_ratings(3, teams, 4)
    params = ModelParams()
    b = blend_ratings(pts, {"ppa": ppa, "success_rate": sr}, params)
    for a, c in [(1, 2), (3, 7), (8, 4)]:
        for home in (None, a, c):
            want = (params.blend_points * pts.predict_margin(a, c, home)
                    + params.blend_ppa * ppa.predict_margin(a, c, home)
                    + params.blend_success * sr.predict_margin(a, c, home))
            assert b.predict_margin(a, c, home) == pytest.approx(want)
        assert sum(b.project(a, c)) == pytest.approx(sum(pts.project(a, c)))


def test_blend_ratings_without_efficiency_is_points_model():
    pts = _rand_ratings(1, [1, 2, 3], 7)
    assert blend_ratings(pts, {}, ModelParams()) is pts


def test_returning_production_moves_only_the_offense_prior():
    params = ModelParams(returning_coef=2.0)
    base = build_priors([1, 2], None, {}, params)
    moved = build_priors([1, 2], None, {}, params, {1: 1.5})
    assert moved[1][0] == pytest.approx(base[1][0] + 3.0)
    assert moved[1][1] == base[1][1]
    assert moved[2] == base[2]


def test_efficiency_params_turn_off_damping_and_returning_bump():
    for stat in ("ppa", "success_rate"):
        p = efficiency_params(ModelParams(), stat)
        assert p.blowout_cap == 0.0 and p.returning_coef == 0.0
    with pytest.raises(ValueError):
        efficiency_params(ModelParams(), "nope")


def test_blended_walk_forward_without_efficiency_matches_points_walk_forward():
    off, dfn = make_truth(n=12)
    seasons = [synthetic_season(2023, off, dfn, seed=1), synthetic_season(2024, off, dfn, seed=2)]
    a = walk_forward(seasons, ModelParams(), [2024])
    b = blended_walk_forward(seasons, {}, ModelParams(), [2024])
    assert [p for _, p in a[2024]] == [p for _, p in b[2024]]
