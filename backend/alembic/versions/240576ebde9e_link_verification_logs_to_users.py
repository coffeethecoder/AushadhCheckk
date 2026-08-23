"""link verification logs to users

Revision ID: 240576ebde9e
Revises: 6d8038a96d48
Create Date: 2026-08-23 11:29:30.584788

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "240576ebde9e"
down_revision: Union[str, Sequence[str], None] = "6d8038a96d48"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# Autogenerate emits `None` for this constraint name, which makes the downgrade
# fail with "it has no name" — Postgres needs a name to DROP CONSTRAINT. Naming
# it explicitly is what makes the migration reversible.
FK_NAME = "fk_verification_logs_user_id_users"


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("verification_logs", sa.Column("user_id", sa.UUID(), nullable=True))
    op.create_index(
        op.f("ix_verification_logs_user_id"), "verification_logs", ["user_id"], unique=False
    )
    op.create_foreign_key(
        FK_NAME, "verification_logs", "users", ["user_id"], ["id"], ondelete="CASCADE"
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(FK_NAME, "verification_logs", type_="foreignkey")
    op.drop_index(op.f("ix_verification_logs_user_id"), table_name="verification_logs")
    op.drop_column("verification_logs", "user_id")
