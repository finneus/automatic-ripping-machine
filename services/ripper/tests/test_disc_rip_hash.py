"""A rip with `ARM_HASH_TITLES` on: each title is reported DONE once its file is hashed, with the digest."""

from __future__ import annotations

import asyncio
import hashlib
from pathlib import Path
from typing import Any

import pytest

import arm_ripper.disc_rip as disc_rip_module
from arm_common import DiscType
from arm_common.enums import TrackKind, TrackStatus
from arm_common.schemas import RipStartResponse, TrackView
from arm_ripper.backend_retry import BackendRetry
from arm_ripper.drive_handle import DriveHandle
from arm_ripper.eject import Ejector
from arm_ripper.rip import title_hasher
from arm_ripper.rip.result import RipResult

_JOB = "job_01M4R7157QDCVQ3MX6M2VK0XX0"


def _track(idx: int) -> TrackView:
    return TrackView(
        id=f"trk_{idx}",
        job_id=_JOB,
        kind=TrackKind.VIDEO_TITLE,
        index=idx,
        source_ref=str(idx),
        status=TrackStatus.QUEUED,
        output_path=None,
        size_bytes=None,
        duration_seconds=1800,
        attempts=0,
        last_error=None,
    )


class _Backend:
    """Records what the rip reports, in order."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, object]]] = []
        self.fail_done = False

    async def patch_track(self, track_id: str, **fields: object) -> TrackView:
        if self.fail_done:
            raise RuntimeError("backend gone")
        self.calls.append((track_id, fields))
        return _track(0)

    async def rip_complete(self, job_id: str) -> Any:
        self.calls.append(("complete", {}))
        return type("Job", (), {"status": TrackStatus.DONE})()


class _Ws:
    def __init__(self) -> None:
        self.payloads: list[dict[str, object]] = []

    async def publish(self, *, topic: str, event_type: str, payload: dict[str, object]) -> None:
        self.payloads.append(payload)


@pytest.fixture
def backend(monkeypatch: pytest.MonkeyPatch) -> _Backend:
    async def _eject(_self: Ejector, _path: str) -> None:
        return None

    monkeypatch.setattr(disc_rip_module, "EJECT_GRACE_SECONDS", 0.0)
    monkeypatch.setattr(Ejector, "eject", _eject)
    return _Backend()


def _rip(backend: _Backend, raw: Path, *, hash_titles: bool = True, ws: _Ws | None = None) -> disc_rip_module.DiscRip:
    device = DriveHandle("/dev/sr0")
    retry: BackendRetry = backend  # type: ignore[assignment]
    return disc_rip_module.DiscRip(
        backend=retry,
        ws=ws,  # type: ignore[arg-type]
        ejector=Ejector(device),
        device=device,
        default_min_length_seconds=120,
        output_dir=raw,
        job_id=_JOB,
        disc_type=DiscType.DATA,
        device_path="/dev/sr0",
        rip_start=RipStartResponse(
            end_on_completion_message=False,
            job_id=_JOB,
            rip_preset_id="rpr",
            rip_invocation=None,
            tracks=[_track(0)],
            title_numbers={"0": 0},
        ),
        hash_titles=hash_titles,
    )


def _writes(monkeypatch: pytest.MonkeyPatch, content: bytes | None) -> None:
    """A rip that leaves one title with `content`, or a folder when None."""

    async def rip_all(**kw: Any) -> None:
        out = kw["output_dir"] / "t00"
        if content is None:
            out.mkdir()
        else:
            out.write_bytes(content)
        size = len(content) if content is not None else 5
        await kw["on_track_done"](kw["tracks"][0], RipResult(ok=True, output_path=out, size_bytes=size))

    monkeypatch.setattr(disc_rip_module, "rip_all", rip_all)


async def test_a_title_is_reported_done_with_its_digest_before_the_rip_completes(monkeypatch, tmp_path, backend):
    _writes(monkeypatch, b"abc")
    await _rip(backend, tmp_path).run()
    (track_id, fields), last = backend.calls
    assert (track_id, fields["status"], fields["sha256"]) == (
        "trk_0",
        TrackStatus.DONE,
        hashlib.sha256(b"abc").hexdigest(),
    )
    assert last[0] == "complete"


@pytest.mark.parametrize(("content", "hash_titles"), [(b"abc", False), (None, True)], ids=["off", "folder"])
async def test_a_title_that_is_not_hashed_is_reported_without_a_digest(
    monkeypatch, tmp_path, backend, content, hash_titles
):
    _writes(monkeypatch, content)
    await _rip(backend, tmp_path, hash_titles=hash_titles).run()
    assert [c[0] for c in backend.calls] == ["trk_0", "complete"]
    assert "sha256" not in backend.calls[0][1]


async def test_hashing_that_outlasts_the_rip_reports_its_progress(monkeypatch, tmp_path, backend):
    async def slow(_path: Path, on_bytes: Any) -> str:
        on_bytes(2)
        await asyncio.sleep(0.05)
        return "digest"

    monkeypatch.setattr(title_hasher, "sha256_file", slow)
    monkeypatch.setattr(title_hasher, "VERIFY_PROGRESS_INTERVAL_SECONDS", 0.01)
    _writes(monkeypatch, b"abcd")
    ws = _Ws()
    await _rip(backend, tmp_path, ws=ws).run()
    assert ws.payloads[-1]["track_id"] == "trk_0"
    assert (ws.payloads[-1]["progress_pct"], ws.payloads[-1]["bytes_done"], ws.payloads[-1]["bytes_total"]) == (
        50.0,
        2,
        4,
    )


async def test_verify_progress_without_a_size_is_zero_and_without_a_title_is_silent(tmp_path, backend):
    ws = _Ws()
    rip = _rip(backend, tmp_path, ws=ws)
    await rip._on_verify_progress(0, 0, None)
    assert ws.payloads == []
    rip._last_hashed = _track(0)
    await rip._on_verify_progress(0, 0, None)
    assert ws.payloads[0]["progress_pct"] == 0.0


@pytest.mark.parametrize("hash_titles", [True, False])
async def test_a_done_report_that_gives_up_fails_the_rip(monkeypatch, tmp_path, backend, hash_titles):
    _writes(monkeypatch, b"abc")
    backend.fail_done = True
    with pytest.raises(RuntimeError, match="backend gone"):
        await _rip(backend, tmp_path, hash_titles=hash_titles).run()
    assert backend.calls == []
