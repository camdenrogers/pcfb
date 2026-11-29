"""Fit and check the Brain Trust selector from the database (``python -m app.cli fit-selector``)."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import TeamSeason
from . import service
from .picks import BRAIN_TRUST_MIN_P, BRAIN_TRUST_SIZE, grade, record
from .ratings import ModelParams, blended_walk_forward
from .selector import Game, Selector


def build_rows(session: Session, seasons: Sequence[int]) -> list[dict]:
    """Walk-forward model margins with same-book opening/closing lines, for games that have both."""
    data = service.load_all(session)
    data = [d for d, _, _ in data]
    params = service.active_params(session) or ModelParams()
    preds = blended_walk_forward(data, service.load_efficiency(session, data), params, seasons)
    lines = service.opening_lines(session, seasons=seasons)
    conf = {(s, t): c for s, t, c in session.execute(select(TeamSeason.season, TeamSeason.team_id, TeamSeason.conference))}
    rows = []
    for season, items in preds.items():
        for g, margin in items:
            ln = lines.get(g.game_id)
            if ln is None:
                continue
            _, opn, close = ln
            rows.append({"season": season, "order": g.order, "game_id": g.game_id, "actual": g.margin, "close": close,
                         "game": Game(margin, opn, g.order, conf.get((season, g.home)), conf.get((season, g.away)))})
    return rows


def _summary(picks: list[dict]) -> dict:
    clv = np.array([p["clv"] for p in picks]) if picks else np.array([])
    return {
        "picks": len(picks),
        "avg_line_move": round(float(clv.mean()), 2) if len(clv) else None,
        "moved_our_way": round(float(np.mean(clv > 0)), 3) if len(clv) else None,
        "vs_opener": record(grade(p["side"], p["game"].open_spread, p["actual"], 0.0) for p in picks),
        "vs_close": record(grade(p["side"], p["close"], p["actual"], 0.0) for p in picks),
    }


def evaluate(sel: Selector, rows: list[dict]) -> dict:
    """Weekly Brain Trust rule (up to 5 with p >= threshold) vs. the old rule (top 5 by edge)."""
    weeks: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        est = sel.estimate(r["game"])
        if est is None:
            continue
        side = 1.0 if est.side == "home" else -1.0
        weeks[(r["season"], r["order"])].append({**r, "side": est.side, "p": est.p_cover, "edge": est.edge,
                                                 "clv": side * (r["game"].open_spread - r["close"])})
    new, old = [], []
    for items in weeks.values():
        new += [x for x in sorted(items, key=lambda x: -x["p"]) if x["p"] >= BRAIN_TRUST_MIN_P][:BRAIN_TRUST_SIZE]
        old += sorted(items, key=lambda x: -x["edge"])[:BRAIN_TRUST_SIZE]
    return {"brain_trust": _summary(new), "top5_by_edge": _summary(old),
            "weeks": len(weeks), "weeks_without_picks": len(weeks) - len({(p["season"], p["order"]) for p in new})}


def fit_and_check(session: Session, fit_seasons: Sequence[int], check_seasons: Sequence[int]) -> Selector:
    rows = build_rows(session, list(fit_seasons) + list(check_seasons))
    fit_rows = [r for r in rows if r["season"] in fit_seasons]
    sel = Selector.fit([r["game"] for r in fit_rows], [r["close"] for r in fit_rows], [r["actual"] for r in fit_rows])
    check_rows = [r for r in rows if r["season"] in check_seasons]
    sel.meta = {
        "fit_seasons": list(fit_seasons), "fit_games": len(fit_rows),
        "check_seasons": list(check_seasons), "check_games": len(check_rows),
        "min_p": BRAIN_TRUST_MIN_P, "max_picks": BRAIN_TRUST_SIZE,
        "check": evaluate(sel, check_rows),
    }
    return sel
