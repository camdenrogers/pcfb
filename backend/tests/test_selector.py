import numpy as np
import pytest

from app.model.picks import Candidate, choose_brain_trust, line_move_toward
from app.model.selector import FEATURES, SHIFTS, Game, Selector, get


def _toy():
    # Residuals spread evenly around 0 with no pushes: P(cover) rises smoothly with the shift.
    cover = Selector.cover_table(np.arange(-30.25, 30.25, 0.5))
    beta = np.zeros(len(FEATURES))
    beta[1] = 0.5  # half the edge is expected to show up as line movement
    return Selector(beta, cover)


def test_cover_table_is_monotonic_and_centered():
    sel = _toy()
    assert sel.p_cover(0.0) == pytest.approx(0.5, abs=0.01)
    ps = [sel.p_cover(s) for s in (-6, -3, 0, 3, 6)]
    assert ps == sorted(ps)


def test_estimate_picks_the_models_side_and_scales_with_edge():
    sel = _toy()
    home_fav_but_model_likes_away = Game(model_margin=2.0, open_spread=-7.0, week_order=8, home_conf="SEC", away_conf="SEC")
    est = sel.estimate(home_fav_but_model_likes_away)
    assert est.side == "away" and est.edge == pytest.approx(5.0) and est.predicted_move == pytest.approx(2.5)
    bigger = sel.estimate(Game(0.0, -7.0, 8, "SEC", "SEC"))
    assert bigger.p_cover > est.p_cover
    assert sel.estimate(Game(7.0, -7.0, 8, "SEC", "SEC")) is None  # model agrees with the opener


def test_features_flag_early_weeks_big_spreads_and_matchup_type():
    sel = _toy()
    _, f = sel.features(Game(10.0, -14.0, 2, "SEC", "MAC"))
    ae = 4.0
    assert f[3] == ae and f[4] == ae and f[5] == ae and f[6] == 0.0
    _, f = sel.features(Game(10.0, -6.0, 9, "MAC", "Sun Belt"))
    assert f[3] == 0.0 and f[4] == 0.0 and f[5] == 0.0 and f[6] == 4.0


def test_save_and_load_round_trip(tmp_path):
    sel = _toy()
    sel.meta = {"fit_seasons": [2021, 2024]}
    path = tmp_path / "s.json"
    sel.save(path)
    back = Selector.load(path)
    assert np.allclose(back.beta, sel.beta) and back.meta == {"fit_seasons": [2021, 2024]}
    g = Game(3.0, -10.0, 5, "ACC", "ACC")
    assert back.estimate(g).p_cover == pytest.approx(sel.estimate(g).p_cover, abs=1e-6)


def test_committed_selector_loads():
    sel = get()
    assert sel is not None and len(sel.beta) == len(FEATURES) and len(sel.cover_p) == len(SHIFTS)


def test_brain_trust_needs_minimum_score_but_keeps_locked_members():
    picks = [Candidate(1, 0.60, False, False), Candidate(2, 0.54, False, False),
             Candidate(3, 0.52, True, True), Candidate(4, 0.58, False, False)]
    assert choose_brain_trust(picks, size=5, min_score=0.55) == {1, 3, 4}


def test_line_move_toward_side():
    assert line_move_toward("home", -3.0, -5.0) == 2.0   # home went from -3 to -5: market moved our way
    assert line_move_toward("away", -3.0, -5.0) == -2.0
    assert line_move_toward("away", 7.0, 9.5) == 2.5      # away went from -7 to -9.5
