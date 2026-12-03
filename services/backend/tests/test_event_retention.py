"""The events table is trimmed to ARM_EVENT_RETENTION_DAYS, keeping notable events not yet delivered."""

import asyncio
import logging
from datetime import UTC, datetime, timedelta

import pytest

from arm_backend import event_retention
from arm_backend.event_retention import (
    PRUNE_INTERVAL_SECONDS,
    event_retention_loop,
    prune_events,
    prune_old_events,
    retention_cutoff,
)
from arm_common import Event
from tests._fakes import FakeSession

NOW = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)
CUTOFF = NOW - timedelta(days=90)
OLD = CUTOFF - timedelta(seconds=1)
RECENT = CUTOFF + timedelta(seconds=1)


def _event(event_id: str, event_type: str, emitted_at: datetime, notified_at: datetime | None = None) -> Event:
    return Event(id=event_id, event_type=event_type, emitted_at=emitted_at, notified_at=notified_at)


def _session(*events: Event) -> FakeSession:
    db = FakeSession()
    db.rows["events"] = list(events)
    return db


def _ids(db: FakeSession) -> set[str]:
    return {e.id for e in db.rows["events"]}


@pytest.mark.parametrize(("days", "expected"), [(90, NOW - timedelta(days=90)), (1, NOW - timedelta(days=1))])
def test_retention_cutoff_is_now_minus_the_retention(days: int, expected: datetime) -> None:
    assert retention_cutoff(NOW, days) == expected


@pytest.mark.parametrize("days", [0, -5])
def test_a_retention_of_zero_or_less_keeps_every_event(days: int) -> None:
    assert retention_cutoff(NOW, days) is None


async def test_prune_removes_old_events_and_keeps_undelivered_notifications() -> None:
    db = _session(
        _event("evt_old_plain", "task.started", OLD),
        _event("evt_old_delivered", "rip.completed", OLD, notified_at=OLD),
        _event("evt_old_undelivered", "rip.needs_user_input", OLD),
        _event("evt_recent_plain", "task.started", RECENT),
        _event("evt_recent_delivered", "rip.completed", RECENT, notified_at=RECENT),
    )

    removed = await prune_events(db, CUTOFF)  # type: ignore[arg-type]

    assert removed == 2
    assert _ids(db) == {"evt_old_undelivered", "evt_recent_plain", "evt_recent_delivered"}
    assert db.committed == 1


async def test_prune_with_nothing_old_removes_nothing() -> None:
    db = _session(_event("evt_recent", "task.started", RECENT))

    assert await prune_events(db, CUTOFF) == 0  # type: ignore[arg-type]
    assert _ids(db) == {"evt_recent"}


def _factory(db: FakeSession):  # noqa: ANN202 — an async_sessionmaker stand-in
    return lambda: db


async def test_prune_old_events_logs_what_it_removed(monkeypatch: pytest.MonkeyPatch, caplog) -> None:
    db = _session(_event("evt_old", "task.started", datetime.now(UTC) - timedelta(days=91)))

    with caplog.at_level(logging.INFO, logger="arm_backend.event_retention"):
        removed = await prune_old_events(_factory(db), 90)  # type: ignore[arg-type]

    assert removed == 1
    assert _ids(db) == set()
    assert [r.getMessage() for r in caplog.records] == ["event retention: removed 1 events older than 90 days"]


async def test_prune_old_events_is_quiet_when_nothing_went(caplog) -> None:
    db = _session(_event("evt_recent", "task.started", datetime.now(UTC)))

    with caplog.at_level(logging.INFO, logger="arm_backend.event_retention"):
        assert await prune_old_events(_factory(db), 90) == 0  # type: ignore[arg-type]

    assert caplog.records == []


async def test_a_retention_of_zero_never_opens_a_session() -> None:
    def _no_session() -> FakeSession:
        raise AssertionError("retention 0 must not touch the database")

    assert await prune_old_events(_no_session, 0) == 0  # type: ignore[arg-type]


class _StopLoop(Exception):
    pass


async def test_the_loop_prunes_at_start_then_daily(monkeypatch: pytest.MonkeyPatch) -> None:
    passes: list[int] = []
    sleeps: list[float] = []

    async def _prune(_factory: object, retention_days: int) -> int:
        passes.append(retention_days)
        return 0

    async def _sleep(seconds: float) -> None:
        sleeps.append(seconds)
        if len(sleeps) == 2:
            raise _StopLoop

    monkeypatch.setattr(event_retention, "prune_old_events", _prune)
    with pytest.raises(_StopLoop):
        await event_retention_loop(object(), 30, _sleep)  # type: ignore[arg-type]

    assert passes == [30, 30]
    assert sleeps == [PRUNE_INTERVAL_SECONDS, PRUNE_INTERVAL_SECONDS]
    assert PRUNE_INTERVAL_SECONDS == 24 * 3600


async def test_the_loop_survives_a_failed_pass(monkeypatch: pytest.MonkeyPatch, caplog) -> None:
    async def _broken(_factory: object, _days: int) -> int:
        raise RuntimeError("db down")

    async def _stop(_seconds: float) -> None:
        raise asyncio.CancelledError

    monkeypatch.setattr(event_retention, "prune_old_events", _broken)
    with pytest.raises(asyncio.CancelledError):
        await event_retention_loop(object(), 90, _stop)  # type: ignore[arg-type]

    assert "event retention: prune failed: db down" in caplog.text
