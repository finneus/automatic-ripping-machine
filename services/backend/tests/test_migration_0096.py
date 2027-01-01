"""0096_merge_fork_sync: scans the fork stored validate again after the merge. upgrade() and downgrade() run for real
against in-memory SQLite."""

from __future__ import annotations

import importlib.util
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

from arm_common.schemas import ScanResult
from tests.test_migration_chain import _BACKEND_DIR, _render_sql

_REV = "0096_merge_fork_sync"
_PATH = Path(_BACKEND_DIR) / "migrations" / "versions" / f"{_REV}.py"


def _migration() -> Any:
    spec = importlib.util.spec_from_file_location("mig_0096", _PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def conn() -> Iterator[sa.Connection]:
    engine = sa.create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(sa.text("CREATE TABLE jobs (id TEXT, metadata_json TEXT)"))
        yield connection


def _run(conn: sa.Connection, name: str, metadata: Any) -> Any:
    conn.execute(sa.text("INSERT INTO jobs VALUES ('job_1', :md)"), {"md": json.dumps(metadata)})
    module = _migration()
    with Operations.context(MigrationContext.configure(conn)):
        getattr(module, name)()
    return json.loads(conn.execute(sa.text("SELECT metadata_json FROM jobs")).scalar_one())


def _fork_title(**fields: Any) -> dict[str, Any]:
    return {
        "index": 0,
        "duration_seconds": 8286,
        "chapter_count": 20,
        "size_bytes": 58_000,
        "source_file": "title_t00.mkv",
        "source_name": "00801.mpls",
        "segment_map": "582,580",
        "comment": "FPL_MainFeature",
        "audio_languages": ["eng", "deu"],
        "metadata_language": "deu",
        "streams": [{"kind": "video"}],
        **fields,
    }


def _metadata(*titles: Any) -> dict[str, Any]:
    return {"scan_result": {"disc_type": "bluray", "titles": list(titles)}, "notes": "kept"}


def test_a_fork_scan_validates_again_with_its_fields_in_place(conn: sa.Connection) -> None:
    stored = _run(conn, "upgrade", _metadata(_fork_title()))
    assert stored["notes"] == "kept"
    (title,) = ScanResult.model_validate(stored["scan_result"]).titles
    assert (title.source_file, title.playlist_name) == ("00801.mpls", "FPL_MainFeature")
    assert (title.segment_map, title.segment_count, title.stereo_3d) == ([582, 580], 2, False)
    assert (title.audio_languages, title.metadata_language, title.size_bytes) == (["eng", "deu"], "deu", 58_000)
    assert not {"source_name", "comment", "streams"} & stored["scan_result"]["titles"][0].keys()


@pytest.mark.parametrize(
    ("text", "clips", "stereo"),
    [("1-3, 7", [1, 2, 3, 7], False), ("364/365,368/369", [364, 368], True), (None, None, False), ("x", None, False)],
)
def test_every_segment_map_makemkv_writes_is_read(
    conn: sa.Connection, text: str | None, clips: list[int] | None, stereo: bool
) -> None:
    (title,) = _run(conn, "upgrade", _metadata(_fork_title(segment_map=text)))["scan_result"]["titles"]
    assert (title["segment_map"], title["stereo_3d"]) == (clips, stereo)
    assert title["segment_count"] == (None if clips is None else len(clips))


@pytest.mark.parametrize(
    "metadata",
    [
        _metadata({"index": 0, "duration_seconds": 60, "source_file": "00001.mpls", "segment_map": [1]}),
        _metadata("odd"),
        {"scan_result": {"titles": "odd"}},
        {"scan_result": None},
        ["odd"],
    ],
)
def test_anything_else_stays_as_it_is(conn: sa.Connection, metadata: Any) -> None:
    assert _run(conn, "upgrade", metadata) == metadata


def test_downgrade_keeps_the_rewritten_scans(conn: sa.Connection) -> None:
    assert _run(conn, "downgrade", _metadata(_fork_title())) == _metadata(_fork_title())


def test_the_offline_script_reads_no_rows() -> None:
    assert "UPDATE jobs" not in _render_sql("0095_rip_auto_full_disc_percent", _REV)
