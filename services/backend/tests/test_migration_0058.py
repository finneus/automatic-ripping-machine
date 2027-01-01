"""0058_drop_track_sha256 in the fork: the column and its digests stay. Rendered offline like test_migration_chain, so
no database is needed."""

from __future__ import annotations

from arm_common import Track

from tests.test_migration_chain import _render_sql

_PARENT = "0057_track_stages"
_REV = "0058_drop_track_sha256"


def test_0058_keeps_the_column_in_both_directions() -> None:
    assert "ALTER TABLE tracks" not in _render_sql(_PARENT, _REV)
    assert "ALTER TABLE tracks" not in _render_sql(_REV, _PARENT, downgrade=True)


def test_0058_matches_the_model() -> None:
    assert Track.__table__.columns["sha256"].nullable
