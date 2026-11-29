"""Postgres schema (SQLAlchemy ORM)."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Team(Base):
    """Every team CFBD has told us about (FBS membership is tracked per season in TeamSeason)."""

    __tablename__ = "teams"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    school: Mapped[str] = mapped_column(String(120), index=True)
    mascot: Mapped[str | None] = mapped_column(String(120))
    abbreviation: Mapped[str | None] = mapped_column(String(20))
    conference: Mapped[str | None] = mapped_column(String(80))
    classification: Mapped[str | None] = mapped_column(String(20))
    color: Mapped[str | None] = mapped_column(String(20))
    alt_color: Mapped[str | None] = mapped_column(String(20))
    logo: Mapped[str | None] = mapped_column(Text)


class TeamSeason(Base):
    __tablename__ = "team_seasons"

    season: Mapped[int] = mapped_column(Integer, primary_key=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"), primary_key=True)
    conference: Mapped[str | None] = mapped_column(String(80))


class Game(Base):
    __tablename__ = "games"
    __table_args__ = (Index("ix_games_season_completed", "season", "completed"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    season: Mapped[int] = mapped_column(Integer, index=True)
    week: Mapped[int | None] = mapped_column(Integer)
    season_type: Mapped[str] = mapped_column(String(20), default="regular")
    start_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    neutral_site: Mapped[bool] = mapped_column(Boolean, default=False)
    completed: Mapped[bool] = mapped_column(Boolean, default=False)
    home_id: Mapped[int | None] = mapped_column(Integer, index=True)
    home_team: Mapped[str | None] = mapped_column(String(120))
    home_points: Mapped[int | None] = mapped_column(Integer)
    away_id: Mapped[int | None] = mapped_column(Integer, index=True)
    away_team: Mapped[str | None] = mapped_column(String(120))
    away_points: Mapped[int | None] = mapped_column(Integer)


class TeamTalent(Base):
    """247 Sports team talent composite (keyed by school name, as CFBD returns it)."""

    __tablename__ = "team_talent"

    season: Mapped[int] = mapped_column(Integer, primary_key=True)
    team: Mapped[str] = mapped_column(String(120), primary_key=True)
    talent: Mapped[float] = mapped_column(Float)


class ModelRun(Base):
    __tablename__ = "model_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    season: Mapped[int] = mapped_column(Integer)
    through_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    through_label: Mapped[str | None] = mapped_column(String(40))
    games_used: Mapped[int] = mapped_column(Integer, default=0)
    mu: Mapped[float] = mapped_column(Float)
    hfa: Mapped[float] = mapped_column(Float)
    sigma: Mapped[float] = mapped_column(Float)
    params: Mapped[dict] = mapped_column(JSON, default=dict)
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, index=True)


class TeamRating(Base):
    __tablename__ = "team_ratings"

    run_id: Mapped[int] = mapped_column(ForeignKey("model_runs.id", ondelete="CASCADE"), primary_key=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"), primary_key=True)
    offense: Mapped[float] = mapped_column(Float)  # points scored above FBS average
    defense: Mapped[float] = mapped_column(Float)  # points prevented vs FBS average (higher = better)
    rating: Mapped[float] = mapped_column(Float)  # offense + defense: neutral-site margin vs average FBS team
    rank: Mapped[int] = mapped_column(Integer)
    games_played: Mapped[int] = mapped_column(Integer, default=0)


class GameLine(Base):
    """A sportsbook's spread for a game, as CFBD last reported it (the closing line once played)."""

    __tablename__ = "game_lines"

    game_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    provider: Mapped[str] = mapped_column(String(60), primary_key=True)
    season: Mapped[int] = mapped_column(Integer, index=True)
    spread: Mapped[float | None] = mapped_column(Float)  # home team's line: -3.5 = home favored by 3.5
    spread_open: Mapped[float | None] = mapped_column(Float)
    over_under: Mapped[float | None] = mapped_column(Float)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Pick(Base):
    """The model's pick for a game, made once at the opening line and never recomputed.

    Brain Trust membership can still change until kickoff (see ``picks.choose_brain_trust``).
    ``close_spread`` follows the same book's line until the game ends, so the final value is the
    closing line. (Replaces the earlier ``picks`` table, which priced picks at the current line.)
    """

    __tablename__ = "opener_picks"

    game_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    season: Mapped[int] = mapped_column(Integer, index=True)
    season_type: Mapped[str] = mapped_column(String(20))
    week: Mapped[int | None] = mapped_column(Integer)
    run_id: Mapped[int | None] = mapped_column(Integer)  # model run that made the pick
    book: Mapped[str] = mapped_column(String(60))
    open_spread: Mapped[float] = mapped_column(Float)  # opening home spread the pick is graded against
    line_at_pick: Mapped[float] = mapped_column(Float)  # the book's home spread when we made the pick
    close_spread: Mapped[float | None] = mapped_column(Float)  # latest line; the closing line once played
    model_margin: Mapped[float] = mapped_column(Float)  # model's predicted home margin
    side: Mapped[str] = mapped_column(String(4))  # home | away
    edge: Mapped[float] = mapped_column(Float)  # points between the model's line and the opener
    predicted_move: Mapped[float] = mapped_column(Float)  # selector: expected line move toward side
    p_cover: Mapped[float] = mapped_column(Float)  # selector: estimated chance of covering at the opener
    brain_trust: Mapped[bool] = mapped_column(Boolean, default=False)
    locked: Mapped[bool] = mapped_column(Boolean, default=False)
    result: Mapped[str | None] = mapped_column(String(4))  # vs the opener: win | loss | push
    result_at_pick: Mapped[str | None] = mapped_column(String(4))  # vs line_at_pick
    line_move: Mapped[float | None] = mapped_column(Float)  # final open->close move toward side
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class TeamGameStat(Base):
    """Per-play efficiency for one team in one game (CFBD advanced stats, garbage time excluded)."""

    __tablename__ = "team_game_stats"

    game_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    team: Mapped[str] = mapped_column(String(120), primary_key=True)  # school name, as in games
    season: Mapped[int] = mapped_column(Integer, index=True)
    off_ppa: Mapped[float | None] = mapped_column(Float)  # offense: predicted points added per play
    off_success_rate: Mapped[float | None] = mapped_column(Float)
    def_ppa: Mapped[float | None] = mapped_column(Float)  # same stats for the opponent's offense
    def_success_rate: Mapped[float | None] = mapped_column(Float)


class ReturningProduction(Base):
    """Share of last season's offensive production that returns (CFBD /player/returning)."""

    __tablename__ = "returning_production"

    season: Mapped[int] = mapped_column(Integer, primary_key=True)
    team: Mapped[str] = mapped_column(String(120), primary_key=True)
    percent_ppa: Mapped[float | None] = mapped_column(Float)
    percent_passing_ppa: Mapped[float | None] = mapped_column(Float)
