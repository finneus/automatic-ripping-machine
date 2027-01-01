"""Keep `tracks.sha256`: the fork's ripper stores each title's digest in it.

Upstream's revision of this id drops the column. The fork keeps it, with the
digests already stored, so this step changes nothing in either direction.

Revision ID: 0058_drop_track_sha256
Revises: 0057_track_stages
Create Date: 2026-11-29
"""

from typing import Sequence, Union

revision: str = "0058_drop_track_sha256"
down_revision: Union[str, None] = "0057_track_stages"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
