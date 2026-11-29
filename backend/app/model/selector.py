"""Brain Trust selector: estimate how far the line will move from the opener toward the model's side.

Closing lines are close to the truth, so the model's value is in spotting openers the market will
correct. The selector is a small regression on the edge vs. the opener and the game's profile,
fitted to open->close line movement (a far less noisy target than the final score), and its
predicted movement is turned into an estimated chance of covering at the opener using how actual
margins fall around closing lines.

Fitted with ``python -m app.cli fit-selector`` on 2021-2024 and checked on 2025-2026; the frozen
fit lives in ``selector.json`` next to this file.
"""
from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np

PATH = Path(__file__).with_name("selector.json")
P4 = frozenset({"SEC", "Big Ten", "Big 12", "ACC", "Pac-12"})  # Pac-12 while it was a power league
EARLY_WEEKS = 3  # model weeks 0-3: ratings still lean on the preseason prior
BIG_SPREAD = 14.0
FEATURES = ["intercept", "edge", "key-number cover prob", "edge x weeks 0-3", "edge x spread >= 14",
            "edge x P4 vs G5", "edge x G5 vs G5"]
SHIFTS = np.round(np.arange(-20.0, 20.0001, 0.25), 2)


@dataclass(frozen=True)
class Game:
    """What the selector needs to know about a game, all of it available before kickoff."""

    model_margin: float  # blended model's home margin
    open_spread: float  # opening home spread (-3.5 = home favored)
    week_order: float  # model week index within the season (0 = opening week)
    home_conf: str | None
    away_conf: str | None


@dataclass(frozen=True)
class Estimate:
    side: str  # home | away
    edge: float  # points between the model's line and the opener (absolute)
    predicted_move: float  # points the line is expected to move toward ``side``
    p_cover: float  # estimated chance of covering at the opener


class Selector:
    def __init__(self, beta: Sequence[float], cover_p: Sequence[float], meta: dict | None = None):
        self.beta = np.asarray(beta, dtype=float)
        self.cover_p = np.asarray(cover_p, dtype=float)
        self.meta = meta or {}

    # ------------------------------------------------------------ cover probability
    def p_cover(self, shift: float) -> float:
        """Chance of covering with a line ``shift`` points better than the expected closing line."""
        return float(np.interp(shift, SHIFTS, self.cover_p))

    @staticmethod
    def cover_table(residuals: Sequence[float]) -> list[float]:
        """P(cover | shift) from residuals r = actual home margin + closing home spread. Pushes excluded."""
        r = np.asarray(residuals, dtype=float)
        out = []
        for s in SHIFTS:
            win, lose = np.mean(r > -s), np.mean(r < -s)
            out.append(float(win / (win + lose)) if win + lose else 0.5)
        return out

    # ------------------------------------------------------------ features / estimate
    def features(self, g: Game) -> tuple[float, list[float]]:
        e = g.model_margin + g.open_spread  # edge toward home vs the opener
        side = 1.0 if e > 0 else -1.0
        ae = abs(e)
        p4_h, p4_a = g.home_conf in P4, g.away_conf in P4
        return side, [1.0, ae, self.p_cover(ae) - 0.5, ae * (g.week_order <= EARLY_WEEKS),
                      ae * (abs(g.open_spread) >= BIG_SPREAD), ae * (p4_h != p4_a), ae * (not p4_h and not p4_a)]

    def estimate(self, g: Game) -> Estimate | None:
        e = g.model_margin + g.open_spread
        if abs(e) < 0.01:
            return None
        side, f = self.features(g)
        move = float(np.asarray(f) @ self.beta)
        return Estimate("home" if side > 0 else "away", abs(e), move, self.p_cover(move))

    # ------------------------------------------------------------ fitting / storage
    @classmethod
    def fit(cls, games: Sequence[Game], closes: Sequence[float], actual: Sequence[float], meta: dict | None = None):
        """Fit on games with known opening and closing lines and final home margins."""
        cover = cls.cover_table([a + c for a, c in zip(actual, closes)])
        tmp = cls(np.zeros(len(FEATURES)), cover)
        X, y = [], []
        for g, close in zip(games, closes):
            side, f = tmp.features(g)
            X.append(f)
            y.append(side * (g.open_spread - close))  # points the line moved toward our side
        beta, *_ = np.linalg.lstsq(np.asarray(X), np.asarray(y), rcond=None)
        return cls(beta, cover, meta)

    def save(self, path: Path = PATH) -> None:
        path.write_text(json.dumps({"features": FEATURES, "beta": [round(b, 6) for b in self.beta],
                                    "shifts": [float(s) for s in SHIFTS],
                                    "cover_p": [round(p, 6) for p in self.cover_p], **self.meta}, indent=1) + "\n")

    @classmethod
    def load(cls, path: Path = PATH) -> "Selector | None":
        if not path.exists():
            return None
        d = json.loads(path.read_text())
        if d.get("features") != FEATURES or [round(s, 2) for s in d["shifts"]] != [float(s) for s in SHIFTS]:
            raise ValueError("selector.json doesn't match this code; re-run `python -m app.cli fit-selector`")
        meta = {k: v for k, v in d.items() if k not in ("features", "beta", "shifts", "cover_p")}
        return cls(d["beta"], d["cover_p"], meta)


_cached: Selector | None = None


def get() -> Selector | None:
    global _cached
    if _cached is None:
        _cached = Selector.load()
    return _cached
