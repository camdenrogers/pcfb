import pytest

from app.model.picks import (
    Candidate,
    ats_backtest,
    choose_brain_trust,
    edge,
    grade,
    market_spread,
    pick_side,
    picked_line,
    record,
)
from app.model.ratings import GameRecord


def test_market_spread_prefers_books_in_order_then_median():
    assert market_spread({"Bovada": -3.0, "DraftKings": -2.5}) == (-2.5, "DraftKings")
    assert market_spread({"DraftKings": None, "Bovada": -3.0}) == (-3.0, "Bovada")
    assert market_spread({"teamrankings": -3.0, "consensus": -4.0, "other": -10.0}) == (-4.0, "median")
    assert market_spread({"DraftKings": None}) is None
    assert market_spread({}) is None


def test_home_favourite_and_model_likes_home_more():
    # Home -3.5; model says home by 7 -> edge +3.5 on the home side, laying 3.5.
    assert edge(7.0, -3.5) == pytest.approx(3.5)
    assert pick_side(7.0, -3.5) == "home"
    assert picked_line("home", -3.5) == -3.5


def test_home_favourite_but_model_likes_away():
    # Home -10; model says home by only 4 -> take the away team +10.
    assert pick_side(4.0, -10.0) == "away"
    assert picked_line("away", -10.0) == 10.0


def test_away_favourite():
    # Home +6 (away favored by 6); model says away by 2 -> take the home dog +6.
    assert pick_side(-2.0, 6.0) == "home"
    assert picked_line("home", 6.0) == 6.0


def test_no_pick_when_model_matches_line():
    assert pick_side(3.0, -3.0) is None


@pytest.mark.parametrize(
    "side,spread,home,away,expected",
    [
        ("home", -3.5, 28, 24, "win"),   # home won by 4, covered -3.5
        ("home", -3.5, 27, 24, "loss"),  # home won by 3, didn't cover
        ("away", -3.5, 27, 24, "win"),
        ("home", -3.0, 27, 24, "push"),
        ("away", -3.0, 27, 24, "push"),
        ("home", 7.0, 20, 24, "win"),    # home +7 lost by 4: covered
        ("away", 7.0, 10, 24, "win"),    # away -7 won by 14
    ],
)
def test_grade(side, spread, home, away, expected):
    assert grade(side, spread, home, away) == expected


def test_brain_trust_picks_top_scores_when_nothing_has_started():
    picks = [Candidate(i, e, False, False) for i, e in enumerate([1, 9, 3, 7, 5, 8, 2])]
    assert choose_brain_trust(picks) == {1, 5, 3, 4, 2}


def test_brain_trust_never_changes_after_kickoff():
    picks = [
        Candidate(1, 2.0, True, True),    # locked in the top 5: stays
        Candidate(2, 9.0, True, False),   # locked outside it: can't join with hindsight
        Candidate(3, 1.0, False, True),   # not started: competes again
        Candidate(4, 6.0, False, False),
        Candidate(5, 5.0, False, False),
        Candidate(6, 4.0, False, False),
        Candidate(7, 3.0, False, False),
        Candidate(8, 0.5, False, False),
    ]
    assert choose_brain_trust(picks) == {1, 4, 5, 6, 7}


def test_brain_trust_keeps_all_locked_members_even_if_more_than_size():
    picks = [Candidate(i, 1.0, True, True) for i in range(6)] + [Candidate(9, 99.0, False, False)]
    assert choose_brain_trust(picks) == set(range(6))


def test_record():
    assert record(["win", "loss", "push", "win", None]) == {"wins": 2, "losses": 1, "pushes": 1, "win_pct": 2 / 3}
    assert record([])["win_pct"] is None


def test_ats_backtest_counts_and_weekly_top():
    g = lambda gid, order, hp, ap: GameRecord(2025, order, 1, 2, hp, ap, game_id=gid)
    preds = {2025: [
        (g(1, 1, 30, 20), 14.0),  # line -7, edge 7 home; home won by 10 -> win
        (g(2, 1, 21, 20), 10.0),  # line -7, edge 3 home; won by 1 -> loss
        (g(3, 2, 20, 20), 0.0),   # line 0: no pick
        (g(4, 2, 17, 20), 1.0),   # no line: skipped
    ]}
    res = ats_backtest(preds, {1: -7.0, 2: -7.0, 3: 0.0}, size=1)
    assert res["all"] == {"wins": 1, "losses": 1, "pushes": 0, "win_pct": 0.5}
    assert res["top_weekly"]["wins"] == 1 and res["top_weekly"]["losses"] == 0
    assert {b["edge"]: b["wins"] + b["losses"] for b in res["by_edge"]} == {"0-3": 0, "3-6": 1, "6-10": 1, "10+": 0}
