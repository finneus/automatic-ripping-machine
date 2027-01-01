"""Merge the fork's head (preferred audio languages) with upstream's 0095_rip_auto_full_disc_percent.

The fork's branch only adds `config.preferred_audio_languages`, which nothing upstream touches, so the merge carries no
DDL. A fork database stands at 0053_merge_fork_min_title: it runs upstream's 0053 to 0095 and lands here.

The fork stored its scans with other title fields: `source_file` held MakeMKV's output name and `source_name` the
playlist, `segment_map` was text, and the disc's playlist name was `comment`. Those titles are rewritten to the fields
upstream reads; a scan left as it was would no longer validate and count as no scan at all.

Revision ID: 0096_merge_fork_sync
Revises: 0053_merge_fork_min_title, 0095_rip_auto_full_disc_percent
Create Date: 2027-01-01
"""

import re
from collections.abc import Mapping
from typing import Any, Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0096_merge_fork_sync"
down_revision: Union[str, Sequence[str], None] = ("0053_merge_fork_min_title", "0095_rip_auto_full_disc_percent")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_jobs = sa.table("jobs", sa.column("id"), sa.column("metadata_json", postgresql.JSONB))

# One part of MakeMKV's segment map: a clip, a range of clips (`1-3`) or a 3D base/dependent pair (`364/365`).
_SEGMENT = re.compile(r"(\d+)(?:-(\d+)|/\d+)?")


def _clips(segment_map: str) -> list[int] | None:
    """The clips of a stored segment map in play order; None when a part is not one MakeMKV writes."""
    clips: list[int] = []
    for part in segment_map.split(","):
        found = _SEGMENT.fullmatch(part.strip())
        if found is None:
            return None
        first = int(found[1])
        clips.extend(range(first, int(found[2] or first) + 1))
    return clips


def _title(title: Any) -> Any:
    """A title the fork stored (it has a `source_name` key) under upstream's field names; any other title as it is."""
    if not isinstance(title, dict) or "source_name" not in title:
        return title
    kept = {key: value for key, value in title.items() if key not in ("source_name", "comment", "streams")}
    text = title.get("segment_map") or ""
    clips = _clips(text) if text else None
    return {
        **kept,
        "source_file": title["source_name"],
        "playlist_name": title.get("comment"),
        "segment_map": clips,
        "segment_count": None if clips is None else len(clips),
        "stereo_3d": "/" in text,
    }


def fixed_metadata(metadata: Any) -> Any:
    """metadata_json with the titles of its stored scan rewritten (`_title`); odd shapes as they are."""
    scan = metadata.get("scan_result") if isinstance(metadata, dict) else None
    titles = scan.get("titles") if isinstance(scan, dict) else None
    if not isinstance(titles, list):
        return metadata
    return {**metadata, "scan_result": {**scan, "titles": [_title(title) for title in titles]}}


def _job_update(row: Mapping[str, Any]) -> dict[str, Any] | None:
    metadata = fixed_metadata(row["metadata_json"])
    return {"metadata_json": metadata} if metadata != row["metadata_json"] else None


def upgrade() -> None:
    """Rewrite each job whose scan the fork stored. Offline (SQL script) mode has no rows to read."""
    if op.get_context().as_sql:
        return
    conn = op.get_bind()
    for row in conn.execute(sa.select(_jobs).where(_jobs.c.metadata_json.is_not(None))).mappings().all():
        values = _job_update(row)
        if values is not None:
            conn.execute(sa.update(_jobs).where(_jobs.c.id == row["id"]).values(**values))


def downgrade() -> None:
    pass
