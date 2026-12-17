"""Bind guest scans to the guest's session (CLAUDE.md §3.9).

Before this, any guest holding a guest scan's id could read it. The scan now
stores the SHA-256 of a random token held in the guest's HttpOnly cookie;
reading a guest scan back requires that cookie. Existing guest scans have no
token and become unreadable, which is acceptable: guest scans are ephemeral.

Revision ID: a7c3e91f0b24
Revises: 679fe252da96
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "a7c3e91f0b24"
down_revision: Union[str, Sequence[str], None] = "679fe252da96"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "verification_logs", sa.Column("guest_key_hash", sa.String(length=64), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("verification_logs", "guest_key_hash")
