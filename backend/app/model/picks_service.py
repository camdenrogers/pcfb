"""This week's slate: make, lock and grade picks against the market line, and serve them."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..models import Game, GameLine, Pick, TeamSeason
from . import picks as P
from .service import get_active_model, market_lines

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
    """Refresh picks for the current slate, then grade any finished picks. Returns a summary."""
    now = now or datetime.now(timezone.utc)
    model = get_active_model(session)
    slate = current_slate(session, now)
    summary = {"slate": slate, "made": 0, "locked": 0, "graded": 0}
    if model is None or slate is None:
        return summary

    games = _slate_games(session, slate)
    lines = market_lines(session, game_ids=[g.id for g in games])
    existing = {p.game_id: p for p in session.scalars(select(Pick).where(Pick.game_id.in_([g.id for g in games])))}

    for g in games:
        started = g.completed or (g.start_date is not None and _utc(g.start_date) <= now)
        pick = existing.get(g.id)
        if started:
            if pick and not pick.locked:
                pick.locked = True
                summary["locked"] += 1
            continue
        if g.id not in lines or g.home_id not in model.teams or g.away_id not in model.teams:
            continue
        spread, book = lines[g.id]
        margin = model.ratings.predict_margin(g.home_id, g.away_id, home=None if g.neutral_site else g.home_id)
        values = dict(season=g.season, season_type=g.season_type, week=g.week, run_id=model.run.id,
                      spread=spread, book=book, model_margin=margin, side=P.pick_side(margin, spread),
                      edge=abs(P.edge(margin, spread)), locked=False, updated_at=now)
        if pick is None:
            pick = Pick(game_id=g.id, brain_trust=False, **values)
            session.add(pick)
            existing[g.id] = pick
        else:
            for k, v in values.items():
                setattr(pick, k, v)
        summary["made"] += 1

    chosen = P.choose_brain_trust(
        [P.Candidate(p.game_id, p.edge, p.locked, p.brain_trust) for p in existing.values() if p.side]
    )
    for p in existing.values():
        p.brain_trust = p.game_id in chosen

    # Grade every finished pick, including ones from earlier slates.
    for p, g in session.execute(
        select(Pick, Game).join(Game, Game.id == Pick.game_id)
        .where(Pick.result.is_(None), Pick.side.is_not(None), Game.completed.is_(True),
               Game.home_points.is_not(None), Game.away_points.is_not(None))
    ):
        p.locked = True
        p.result = P.grade(p.side, p.spread, g.home_points, g.away_points)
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


def get_picks(session: Session, now: datetime | None = None) -> dict:
    """Everything the This Week tab shows."""
    now = now or datetime.now(timezone.utc)
    model = get_active_model(session)
    slate = current_slate(session, now)
    out: dict = {"slate": slate, "picks": [], "brain_trust": [], "records": {}, "lines_updated_at": None,
                 "backtest_ats": (model.run.metrics or {}).get("ats") if model else None}
    if model is None or slate is None:
        return out

    games = {g.id: g for g in _slate_games(session, slate)}
    picks = list(session.scalars(select(Pick).where(Pick.game_id.in_(list(games)))))
    out["lines_updated_at"] = session.scalar(
        select(func.max(GameLine.fetched_at)).where(GameLine.game_id.in_(list(games)))
    )

    rows = []
    for p in picks:
        if not p.side:
            continue
        g = games[p.game_id]
        home, away = _team(model, g.home_id, g.home_team), _team(model, g.away_id, g.away_team)
        picked, other = (home, away) if p.side == "home" else (away, home)
        model_line = -p.model_margin if p.side == "home" else p.model_margin  # picked team's model spread
        rows.append({
            "game_id": g.id,
            "kickoff": g.start_date,
            "neutral_site": g.neutral_site,
            "home": home,
            "away": away,
            "home_points": g.home_points,
            "away_points": g.away_points,
            "completed": g.completed,
            "market_spread": p.spread,
            "book": p.book,
            "model_margin": round(p.model_margin, 2),
            "side": p.side,
            "pick": picked,
            "opponent": other,
            "pick_line": P.picked_line(p.side, p.spread),
            "model_line": round(model_line, 1),
            "edge": round(p.edge, 2),
            "brain_trust": p.brain_trust,
            "locked": p.locked,
            "result": p.result,
        })
    rows.sort(key=lambda r: (-r["edge"], r["game_id"]))
    for i, r in enumerate(rows, 1):
        r["rank"] = i
    out["picks"] = rows
    out["brain_trust"] = [r for r in rows if r["brain_trust"]]

    season = slate["season"]
    graded = session.execute(select(Pick.brain_trust, Pick.result)
                             .where(Pick.season == season, Pick.result.is_not(None))).all()
    out["records"] = {
        "slate_brain_trust": P.record(r["result"] for r in out["brain_trust"]),
        "slate_all": P.record(r["result"] for r in rows),
        "season_brain_trust": P.record(res for bt, res in graded if bt),
        "season_all": P.record(res for _, res in graded),
    }
    return out
