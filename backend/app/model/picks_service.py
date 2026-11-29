"""This week's slate: make picks at the opening line, choose the Brain Trust, track and grade them."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

import numpy as np
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..models import Game, Pick, TeamSeason
from . import picks as P
from . import selector as selector_mod
from .selector import Game as SelGame
from .service import get_active_model, opening_lines, week_order

log = logging.getLogger(__name__)

STALE_AFTER = timedelta(days=2)  # an unplayed game this old was likely cancelled; don't wait on it


def _utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def current_slate(session: Session, now: datetime | None = None) -> dict | None:
    """``{season, season_type, week, label}`` for the next games to be played.

    Regular season: the week of the earliest unplayed FBS game. Postseason: every bowl, as one
    slate. After the last game, the most recent slate that has picks, so its results stay up.
    """
    now = now or datetime.now(timezone.utc)
    season = session.scalar(select(func.max(TeamSeason.season)))
    if season is None:
        return None
    fbs = select(TeamSeason.team_id).where(TeamSeason.season == season)
    nxt = session.execute(
        select(Game.season_type, Game.week)
        .where(Game.season == season, Game.completed.is_(False), Game.start_date > now - STALE_AFTER,
               or_(Game.home_id.in_(fbs), Game.away_id.in_(fbs)))
        .order_by(Game.start_date)
        .limit(1)
    ).first()
    if nxt is None:
        nxt = session.execute(
            select(Pick.season_type, Pick.week).where(Pick.season == season)
            .order_by(Pick.updated_at.desc()).limit(1)
        ).first()
    if nxt is None:
        return None
    season_type, week = nxt
    if season_type == "postseason":
        return {"season": season, "season_type": "postseason", "week": None, "label": "Bowl Picks"}
    return {"season": season, "season_type": "regular", "week": week, "label": f"Week {week}"}


def _slate_games(session: Session, slate: dict) -> list[Game]:
    q = select(Game).where(Game.season == slate["season"], Game.season_type == slate["season_type"])
    if slate["season_type"] != "postseason":
        q = q.where(Game.week == slate["week"])
    return list(session.scalars(q.order_by(Game.start_date, Game.id)))


def update_picks(session: Session, now: datetime | None = None) -> dict:
    """Make new picks at the opener, track lines, re-choose the Brain Trust, lock and grade."""
    now = now or datetime.now(timezone.utc)
    model = get_active_model(session)
    sel = selector_mod.get()
    slate = current_slate(session, now)
    summary = {"slate": slate, "made": 0, "locked": 0, "graded": 0}
    if model is None or sel is None or slate is None:
        return summary

    games = _slate_games(session, slate)
    lines = opening_lines(session, game_ids=[g.id for g in games])
    existing = {p.game_id: p for p in session.scalars(select(Pick).where(Pick.game_id.in_([g.id for g in games])))}
    conf = dict(session.execute(select(TeamSeason.team_id, TeamSeason.conference)
                                .where(TeamSeason.season == slate["season"])).all())

    for g in games:
        started = g.completed or (g.start_date is not None and _utc(g.start_date) <= now)
        pick = existing.get(g.id)
        if pick is not None:
            if g.id in lines and not g.completed:
                pick.close_spread = lines[g.id][2]  # follow the book's line until the game ends
            if started and not pick.locked:
                pick.locked = True
                summary["locked"] += 1
            pick.updated_at = now
            continue
        # New picks only for games that haven't started and have an opener from a book we can track.
        if started or g.id not in lines or g.home_id not in model.teams or g.away_id not in model.teams:
            continue
        book, opn, cur = lines[g.id]
        margin = model.ratings.predict_margin(g.home_id, g.away_id, home=None if g.neutral_site else g.home_id)
        est = sel.estimate(SelGame(margin, opn, week_order(session, g.season, g.start_date),
                                   conf.get(g.home_id), conf.get(g.away_id)))
        if est is None:
            continue
        pick = Pick(game_id=g.id, season=g.season, season_type=g.season_type, week=g.week, run_id=model.run.id,
                    book=book, open_spread=opn, line_at_pick=cur, close_spread=cur, model_margin=margin,
                    side=est.side, edge=est.edge, predicted_move=est.predicted_move, p_cover=est.p_cover,
                    brain_trust=False, locked=False, created_at=now, updated_at=now)
        session.add(pick)
        existing[g.id] = pick
        summary["made"] += 1

    chosen = P.choose_brain_trust([P.Candidate(p.game_id, p.p_cover, p.locked, p.brain_trust) for p in existing.values()],
                                  min_score=P.BRAIN_TRUST_MIN_P)
    for p in existing.values():
        p.brain_trust = p.game_id in chosen

    # Grade every finished pick, including ones from earlier slates.
    for p, g in session.execute(
        select(Pick, Game).join(Game, Game.id == Pick.game_id)
        .where(Pick.result.is_(None), Game.completed.is_(True),
               Game.home_points.is_not(None), Game.away_points.is_not(None))
    ):
        p.locked = True
        p.result = P.grade(p.side, p.open_spread, g.home_points, g.away_points)
        p.result_at_pick = P.grade(p.side, p.line_at_pick, g.home_points, g.away_points)
        if p.close_spread is not None:
            p.line_move = P.line_move_toward(p.side, p.open_spread, p.close_spread)
        summary["graded"] += 1

    session.commit()
    log.info("Picks updated: %s", summary)
    return summary


def _team(model, team_id: int | None, fallback_name: str | None) -> dict:
    t = model.teams.get(team_id) if team_id is not None else None
    if t:
        keys = ("id", "school", "mascot", "abbreviation", "conference", "color", "alt_color", "logo", "rating", "rank")
        return {k: t[k] for k in keys}
    return {"id": team_id, "school": fallback_name or "TBD"}


def _moves(picks) -> dict:
    """Closing line value summary over picks with a known move (final, or so far if not finished)."""
    vals = [m for m in picks if m is not None]
    return {"n": len(vals), "avg": round(float(np.mean(vals)), 2) if vals else None,
            "our_way": round(float(np.mean([v > 0 for v in vals])), 3) if vals else None}


def get_picks(session: Session, now: datetime | None = None) -> dict:
    """Everything the This Week tab shows."""
    now = now or datetime.now(timezone.utc)
    model = get_active_model(session)
    slate = current_slate(session, now)
    sel = selector_mod.get()
    out: dict = {"slate": slate, "picks": [], "brain_trust": [], "records": {}, "line_moves": {},
                 "rule": {"min_p": P.BRAIN_TRUST_MIN_P, "max_picks": P.BRAIN_TRUST_SIZE},
                 "selector_check": sel.meta if sel else None,
                 "backtest_ats": (model.run.metrics or {}).get("ats") if model else None}
    if model is None or slate is None:
        return out

    games = {g.id: g for g in _slate_games(session, slate)}
    picks = list(session.scalars(select(Pick).where(Pick.game_id.in_(list(games)))))
    out["lines_updated_at"] = max((p.updated_at for p in picks), default=None)

    rows = []
    for p in picks:
        g = games[p.game_id]
        home, away = _team(model, g.home_id, g.home_team), _team(model, g.away_id, g.away_team)
        picked, other = (home, away) if p.side == "home" else (away, home)
        move = p.line_move if p.line_move is not None else (
            P.line_move_toward(p.side, p.open_spread, p.close_spread) if p.close_spread is not None else None)
        rows.append({
            "game_id": g.id,
            "kickoff": g.start_date,
            "neutral_site": g.neutral_site,
            "home": home,
            "away": away,
            "home_points": g.home_points,
            "away_points": g.away_points,
            "completed": g.completed,
            "book": p.book,
            "side": p.side,
            "pick": picked,
            "opponent": other,
            "open_line": P.picked_line(p.side, p.open_spread),  # picked team's line at the opener
            "current_line": P.picked_line(p.side, p.close_spread) if p.close_spread is not None else None,
            "model_line": round(-p.model_margin if p.side == "home" else p.model_margin, 1),
            "edge": round(p.edge, 2),
            "p_cover": round(p.p_cover, 3),
            "line_move": round(move, 2) if move is not None else None,
            "brain_trust": p.brain_trust,
            "locked": p.locked,
            "result": p.result,
        })
    rows.sort(key=lambda r: (-r["p_cover"], r["game_id"]))
    for i, r in enumerate(rows, 1):
        r["rank"] = i
    out["picks"] = rows
    out["brain_trust"] = [r for r in rows if r["brain_trust"]]

    season = slate["season"]
    graded = session.execute(select(Pick.brain_trust, Pick.result, Pick.line_move)
                             .where(Pick.season == season, Pick.result.is_not(None))).all()
    out["records"] = {
        "slate_brain_trust": P.record(r["result"] for r in out["brain_trust"]),
        "slate_all": P.record(r["result"] for r in rows),
        "season_brain_trust": P.record(res for bt, res, _ in graded if bt),
        "season_all": P.record(res for _, res, _ in graded),
    }
    out["line_moves"] = {
        "season_brain_trust": _moves([m for bt, _, m in graded if bt]),
        "season_all": _moves([m for _, _, m in graded]),
    }
    return out
