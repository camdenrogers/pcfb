"""Picks against the spread: pure functions, no database.

Sign conventions (all from the home team's point of view, like CFBD):

* ``spread`` is the home team's line: -3.5 means the home team is a 3.5-point favourite.
  The market therefore expects a home margin of ``-spread``.
* ``model_margin`` is the model's predicted home margin (home points minus away points).
* ``edge = model_margin + spread``: how many points the model likes the home side more than
  the market does. Positive picks the home team, negative picks the away team.
* The home team covers when ``actual_margin + spread > 0``; ``== 0`` is a push.
"""
from __future__ import annotations

import statistics
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

BRAIN_TRUST_SIZE = 5  # at most this many Brain Trust picks per slate
BRAIN_TRUST_MIN_P = 0.55  # estimated chance of covering at the opener needed to qualify
MIN_EDGE = 0.01  # below this the model agrees with the market: no pick


# Sportsbooks in order of preference. The market line is the first of these that has a spread, so
# it is a real, bettable number; if none of them do, the median of whatever books CFBD reports.
PREFERRED_BOOKS = ("DraftKings", "Bovada", "ESPN Bet")


def market_spread(lines: Mapping[str, float | None]) -> tuple[float, str] | None:
    """``(home spread, source)`` from ``{provider: spread}``, or None if no book has a spread."""
    for book in PREFERRED_BOOKS:
        if lines.get(book) is not None:
            return float(lines[book]), book
    vals = [float(v) for v in lines.values() if v is not None]
    return (statistics.median(vals), "median") if vals else None


def edge(model_margin: float, spread: float) -> float:
    return model_margin + spread


def pick_side(model_margin: float, spread: float) -> str | None:
    """'home', 'away', or None when the model agrees with the line."""
    e = edge(model_margin, spread)
    if abs(e) < MIN_EDGE:
        return None
    return "home" if e > 0 else "away"


def picked_line(side: str, spread: float) -> float:
    """The line from the picked team's point of view (e.g. +2.5 for an away underdog)."""
    return spread if side == "home" else -spread


def grade(side: str, spread: float, home_points: float, away_points: float) -> str:
    """'win', 'loss' or 'push' for a pick on ``side`` at ``spread``."""
    cover = (home_points - away_points) + spread  # > 0: home covered
    if cover == 0:
        return "push"
    home_covered = cover > 0
    return "win" if home_covered == (side == "home") else "loss"


@dataclass
class Candidate:
    """A pick as stored between refreshes. ``locked`` once the game has kicked off."""

    game_id: int
    score: float  # what the Brain Trust ranks by (estimated chance of covering)
    locked: bool
    brain_trust: bool


def choose_brain_trust(picks: Sequence[Candidate], size: int = BRAIN_TRUST_SIZE,
                       min_score: float = float("-inf")) -> set[int]:
    """Game ids in the Brain Trust: up to ``size``, never changed after kickoff.

    Locked picks keep whatever membership they had when their game started. The remaining slots
    go to not-yet-started games with the highest score, if it is at least ``min_score``. So a game
    can't join or leave the list once it has been played, and the record isn't rebuilt with hindsight.
    """
    chosen = {p.game_id for p in picks if p.locked and p.brain_trust}
    open_slots = max(0, size - len(chosen))
    unlocked = sorted((p for p in picks if not p.locked and p.score >= min_score), key=lambda p: (-p.score, p.game_id))
    chosen.update(p.game_id for p in unlocked[:open_slots])
    return chosen


def line_move_toward(side: str, open_spread: float, close_spread: float) -> float:
    """Points the line moved toward ``side`` between open and close (closing line value)."""
    return (open_spread - close_spread) if side == "home" else (close_spread - open_spread)


def record(results: Iterable[str | None]) -> dict:
    """W-L-P with the win rate over decided (non-push) picks."""
    rs = [r for r in results if r]
    w, l, p = rs.count("win"), rs.count("loss"), rs.count("push")
    return {"wins": w, "losses": l, "pushes": p, "win_pct": (w / (w + l)) if (w + l) else None}


def ats_backtest(
    preds: Mapping[int, Sequence[tuple]],
    spreads: Mapping[int, float],
    buckets: Sequence[float] = (0, 3, 6, 10),
    size: int = BRAIN_TRUST_SIZE,
) -> dict:
    """Against-the-spread record of walk-forward predictions vs. the market's (closing) lines.

    ``preds`` is ``walk_forward`` output: ``{season: [(GameRecord, predicted margin), ...]}``.
    ``spreads`` maps CFBD game id to the market home spread. Reports the overall record, the
    record by edge bucket (``[0,3)``, ``[3,6)``, ...), and the record of each week's top
    ``size`` picks by edge (the Brain Trust rule, minus locking, which doesn't apply here).
    """
    rows = []  # (season, order, abs edge, result)
    for season, items in preds.items():
        for g, margin in items:
            spread = spreads.get(g.game_id) if g.game_id is not None else None
            if spread is None:
                continue
            side = pick_side(margin, spread)
            if side is None:
                continue
            rows.append((season, g.order, abs(edge(margin, spread)),
                         grade(side, spread, g.home_points, g.away_points)))

    by_bucket = []
    edges = list(buckets) + [float("inf")]
    for lo, hi in zip(edges, edges[1:]):
        label = f"{lo:g}+" if hi == float("inf") else f"{lo:g}-{hi:g}"
        by_bucket.append({"edge": label, **record(r for _, _, e, r in rows if lo <= e < hi)})

    weekly: dict[tuple, list] = {}
    for season, order, e, r in rows:
        weekly.setdefault((season, order), []).append((e, r))
    top = [r for wk in weekly.values() for _, r in sorted(wk, key=lambda x: -x[0])[:size]]

    seasons = sorted(preds)
    return {
        "seasons": seasons,
        "all": record(r for *_, r in rows),
        "top_weekly": record(top),
        "by_edge": by_bucket,
        "per_season": {s: record(r for season, _, _, r in rows if season == s) for s in seasons},
    }
