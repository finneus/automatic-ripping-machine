"""Merge the fork's 0051 merge head with upstream's 0052_config_min_title_length.

The fork's head (preferred audio languages, merged with handbrake_settings) and upstream's 0051_miss_defaults /
0052_config_min_title_length touch different columns, so the merge carries no DDL. A database at either head upgrades
through the other branch and lands here.

Revision ID: 0053_merge_fork_min_title
Revises: 0051_merge_audio_handbrake, 0052_config_min_title_length
Create Date: 2026-12-01
"""

from typing import Sequence, Union

revision: str = "0053_merge_fork_min_title"
down_revision: Union[str, Sequence[str], None] = ("0051_merge_audio_handbrake", "0052_config_min_title_length")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
