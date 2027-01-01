"""Merge the fork's head (preferred audio languages) with upstream's 0095_rip_auto_full_disc_percent.

The fork's branch only adds `config.preferred_audio_languages`, which nothing upstream touches, so the merge carries no
DDL. A fork database stands at 0053_merge_fork_min_title: it runs upstream's 0053 to 0095 and lands here.

Revision ID: 0096_merge_fork_sync
Revises: 0053_merge_fork_min_title, 0095_rip_auto_full_disc_percent
Create Date: 2027-01-01
"""

from typing import Sequence, Union

revision: str = "0096_merge_fork_sync"
down_revision: Union[str, Sequence[str], None] = ("0053_merge_fork_min_title", "0095_rip_auto_full_disc_percent")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
