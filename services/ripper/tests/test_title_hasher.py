"""TitleHasher: hashing ripped titles while the rip continues."""

from __future__ import annotations

import asyncio
import gc
import logging
import threading
from pathlib import Path
from typing import Any

from arm_ripper.rip import hashing
from arm_ripper.rip.title_hasher import TitleHasher, _transfer_rate


def test_transfer_rate_is_bytes_per_second() -> None:
    assert _transfer_rate(100, 2.0) == 50.0


def test_transfer_rate_is_none_when_no_bytes_moved() -> None:
    assert _transfer_rate(0, 2.0) is None


def test_transfer_rate_is_none_when_no_time_has_passed() -> None:
    assert _transfer_rate(100, 0.0) is None


def test_transfer_rate_is_none_for_a_negative_elapsed() -> None:
    assert _transfer_rate(100, -1.0) is None


async def test_cancel_stops_the_hashing_thread_mid_file(tmp_path: Path, monkeypatch) -> None:
    """Cancelling the task cannot stop asyncio.to_thread, so
    the thread itself must stop reading; a wiped raw dir's file must not be
    read to the end at full disk bandwidth."""
    monkeypatch.setattr(hashing, "_CHUNK", 1)
    path = tmp_path / "t00.mkv"
    path.write_bytes(b"x" * 10_000)
    hasher = TitleHasher()
    first_chunk, release = threading.Event(), threading.Event()
    chunks = 0
    real_on_bytes = hasher._on_bytes

    def on_bytes(n: int) -> None:
        nonlocal chunks
        chunks += 1
        if chunks == 1:
            first_chunk.set()
            release.wait(5)
        real_on_bytes(n)

    hasher._on_bytes = on_bytes  # type: ignore[method-assign]

    async def then(digest: str | None) -> None:
        raise AssertionError("a cancelled hash must not report a digest")

    hasher.submit(path, 10_000, then)
    while not first_chunk.is_set():
        await asyncio.sleep(0.01)
    hasher.cancel()
    release.set()
    await asyncio.sleep(0.3)
    assert chunks <= 2


async def test_hashing_on_reports_the_digest(tmp_path: Path) -> None:
    path = tmp_path / "t00.mkv"
    path.write_bytes(b"abc")
    hasher = TitleHasher()
    digests: list[str | None] = []

    async def then(digest: str | None) -> None:
        digests.append(digest)

    hasher.submit(path, 3, then)
    await hasher.finish()
    assert digests == ["ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"]


async def test_an_unreadable_title_reports_no_digest(tmp_path: Path) -> None:
    hasher = TitleHasher()
    digests: list[str | None] = []

    async def then(digest: str | None) -> None:
        digests.append(digest)

    hasher.submit(tmp_path / "missing.mkv", 3, then)
    await hasher.finish()
    assert digests == [None]


async def test_hash_done_and_verify_lines_are_debug(tmp_path: Path, caplog) -> None:
    path = tmp_path / "t00.mkv"
    path.write_bytes(b"x" * 10)
    hasher = TitleHasher()

    async def then(digest: str | None) -> None:
        await asyncio.sleep(0.05)

    with caplog.at_level(logging.DEBUG, logger="arm_ripper.rip.title_hasher"):
        hasher.submit(path, 10, then)
        await hasher.finish()
    lines = {r.getMessage().split()[0]: r.levelno for r in caplog.records}
    assert lines == {"sha256": logging.DEBUG, "verifying": logging.DEBUG}


async def test_a_failed_report_ends_the_wait_once_and_leaves_no_unretrieved_exception(tmp_path: Path) -> None:
    """The failure reaches the caller while another file is still waiting, and asyncio has nothing left to log."""
    unretrieved: list[dict[str, Any]] = []
    asyncio.get_running_loop().set_exception_handler(lambda _loop, context: unretrieved.append(context))
    path = tmp_path / "t00.mkv"
    path.write_bytes(b"abc")
    hasher = TitleHasher()

    async def gives_up(digest: str | None) -> None:
        raise RuntimeError("backend gone")

    async def never(digest: str | None) -> None:
        await asyncio.Event().wait()

    hasher.submit(path, 3, gives_up)
    hasher.submit(path, 3, never)
    # Not `pytest.raises`: it keeps the traceback, and with it every future of `finish`, alive past the collection.
    error = ""
    try:
        await asyncio.wait_for(hasher.finish(), timeout=5)
    except RuntimeError as exc:
        error = str(exc)
    assert error == "backend gone"
    hasher.cancel()
    del hasher  # its tasks hold the exception, whose traceback reaches back into `finish`
    await asyncio.sleep(0.05)
    gc.collect()
    await asyncio.sleep(0)
    assert unretrieved == []
