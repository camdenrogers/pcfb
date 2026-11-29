"""High-level jobs: ingest from CFBD and retrain."""
from __future__ import annotations

import logging
import threading
from collections.abc import Iterable

from sqlalchemy import select

from .cfbd_client import CFBDClient
from .config import current_season, settings
from .db import SessionLocal
from .ingest import EXTRAS, ingest_season, seasons_with
from .model.picks_service import update_picks
from .model.service import train
from .models import ModelRun, TeamSeason

log = logging.getLogger(__name__)

_refresh_lock = threading.Lock()


class RefreshInProgress(RuntimeError):
    pass


def target_seasons() -> list[int]:
    cur = current_season()
    return list(range(cur - settings.history_seasons + 1, cur + 1))


def ingest(seasons: Iterable[int]) -> list[dict]:
    out = []
    with SessionLocal() as session, CFBDClient() as client:
        for season in seasons:
            out.append(ingest_season(session, client, season))
    return out


def backfill_extras(seasons: Iterable[int]) -> None:
    """Fetch lines, advanced stats and returning production for ingested seasons that lack them."""
    with SessionLocal() as session:
        todo = [(name, s) for name, (model, _) in EXTRAS.items() for s in seasons
                if s not in seasons_with(session, model)]
        if not todo:
            return
        with CFBDClient() as client:
            for name, season in todo:
                n = EXTRAS[name][1](session, client, season)
                log.info("Backfilled %s %s rows for %s", n, name, season)


def refresh(full: bool = False) -> dict:
    """Ingest the current season (and any missing history seasons), then retrain.

    Historical seasons don't change, so they're fetched only once unless ``full=True``.
    """
    if not _refresh_lock.acquire(blocking=False):
        raise RefreshInProgress("A refresh is already running")
    try:
        with SessionLocal() as session:
            have = set(session.scalars(select(TeamSeason.season).distinct()))
        cur = current_season()
        to_fetch = [s for s in target_seasons() if full or s == cur or s not in have]
        ingested = ingest(to_fetch)
        backfill_extras([s for s in target_seasons() if s not in to_fetch])
        with SessionLocal() as session:
            run = train(session)
            picks = update_picks(session)
            return {"ingested": ingested, "model_run_id": run.id, "season": run.season,
                    "through": run.through_label, "metrics": run.metrics, "picks": picks}
    finally:
        _refresh_lock.release()


def has_model() -> bool:
    with SessionLocal() as session:
        return session.scalar(select(ModelRun.id).where(ModelRun.is_active.is_(True)).limit(1)) is not None


def is_refreshing() -> bool:
    return _refresh_lock.locked()
