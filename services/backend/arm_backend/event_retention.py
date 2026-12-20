"""Trim the `events` table to `ARM_EVENT_RETENTION_DAYS`.

Every typed event writes an `events` row, and nothing read the old ones back: the notification dispatcher only
reads the notable events it has not delivered yet. A daily pass removes the rows older than the retention, except
those undelivered notable events, so a backlog the dispatcher has not worked off is never lost. A retention of 0
keeps every event. Inbox and dispatch-log rows outlive their event (their foreign keys are `SET NULL`).
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any, cast

from sqlalchemy import CursorResult, delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlmodel import col

from arm_backend.notification_dispatcher import NOTABLE_EVENT_TYPES
from arm_common import Event

logger = logging.getLogger("arm_backend.event_retention")

PRUNE_INTERVAL_SECONDS = 24 * 3600


def retention_cutoff(now: datetime, retention_days: int) -> datetime | None:
    """The emitted_at before which an event is old enough to remove, or None when the retention keeps every event."""
    if retention_days <= 0:
        return None
    return now - timedelta(days=retention_days)


async def prune_events(db: AsyncSession, cutoff: datetime) -> int:
    """Remove the events emitted before `cutoff`, except notable events not yet delivered, and commit.

    Returns how many rows were removed. Two statements, one per kind of row that may go: an event no listener
    takes, and an event the dispatcher has marked delivered."""
    old = col(Event.emitted_at) < cutoff
    statements = (
        delete(Event).where(old).where(col(Event.event_type).not_in(NOTABLE_EVENT_TYPES)),
        delete(Event).where(old).where(col(Event.notified_at).is_not(None)),
    )
    removed = 0
    for statement in statements:
        result = cast(CursorResult[Any], await db.execute(statement))
        removed += result.rowcount
    await db.commit()
    return removed


async def prune_old_events(db_factory: async_sessionmaker[AsyncSession], retention_days: int) -> int:
    """Run one retention pass now; returns how many events it removed (0 when the retention keeps every event)."""
    cutoff = retention_cutoff(datetime.now(UTC), retention_days)
    if cutoff is None:
        return 0
    async with db_factory() as db:
        removed = await prune_events(db, cutoff)
    if removed:
        logger.info("event retention: removed %d events older than %d days", removed, retention_days)
    return removed


async def event_retention_loop(
    db_factory: async_sessionmaker[AsyncSession],
    retention_days: int,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> None:
    """Prune at start-up, then every PRUNE_INTERVAL_SECONDS, until cancelled. A failed pass is logged and the loop
    goes on."""
    while True:
        try:
            await prune_old_events(db_factory, retention_days)
        except Exception as e:  # noqa: BLE001 — never kill the loop
            logger.warning("event retention: prune failed: %s", e)
        await sleep(PRUNE_INTERVAL_SECONDS)
