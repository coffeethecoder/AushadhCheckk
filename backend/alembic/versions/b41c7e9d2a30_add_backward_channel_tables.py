"""add backward channel tables

Creates `monitored_batches` (a user's standing interest in a batch number) and
`user_alerts` (a notification delivered when that batch is later flagged).

Revision ID: b41c7e9d2a30
Revises: 092eb3bcfdf1
Create Date: 2026-08-23 16:40:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "b41c7e9d2a30"
down_revision: Union[str, Sequence[str], None] = "092eb3bcfdf1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "monitored_batches",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("scan_id", sa.UUID(), nullable=False),
        sa.Column("batch_number", sa.String(length=100), nullable=False),
        sa.Column("drug_name", sa.String(length=255), nullable=True),
        sa.Column("manufacturer", sa.String(length=255), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["scan_id"], ["verification_logs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        # Re-scanning the same strip must not stack duplicate enrolments.
        sa.UniqueConstraint("user_id", "batch_number", name="uq_monitored_batches_user_batch"),
    )
    op.create_index(
        op.f("ix_monitored_batches_user_id"), "monitored_batches", ["user_id"], unique=False
    )
    op.create_index(
        op.f("ix_monitored_batches_scan_id"), "monitored_batches", ["scan_id"], unique=False
    )
    # The ingest sweep joins on this column across the whole table, so it is the
    # one index that decides whether the fan-out is fast enough to run inline.
    op.create_index(
        op.f("ix_monitored_batches_batch_number"),
        "monitored_batches",
        ["batch_number"],
        unique=False,
    )

    op.create_table(
        "user_alerts",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("monitored_batch_id", sa.UUID(), nullable=False),
        sa.Column("alert_id", sa.UUID(), nullable=False),
        sa.Column("scan_id", sa.UUID(), nullable=True),
        sa.Column(
            "notified_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("dismissed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["monitored_batch_id"], ["monitored_batches.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["alert_id"], ["cdsco_alerts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["scan_id"], ["verification_logs.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        # Makes the sweep idempotent: re-ingesting a document notifies nobody twice.
        sa.UniqueConstraint("user_id", "alert_id", name="uq_user_alerts_user_alert"),
    )
    op.create_index(op.f("ix_user_alerts_user_id"), "user_alerts", ["user_id"], unique=False)
    op.create_index(
        op.f("ix_user_alerts_monitored_batch_id"),
        "user_alerts",
        ["monitored_batch_id"],
        unique=False,
    )
    op.create_index(op.f("ix_user_alerts_alert_id"), "user_alerts", ["alert_id"], unique=False)
    op.create_index(op.f("ix_user_alerts_scan_id"), "user_alerts", ["scan_id"], unique=False)
    op.create_index(
        op.f("ix_user_alerts_notified_at"), "user_alerts", ["notified_at"], unique=False
    )


def downgrade() -> None:
    """Downgrade schema.

    `user_alerts` first: it holds the foreign key into `monitored_batches`.
    """
    op.drop_index(op.f("ix_user_alerts_notified_at"), table_name="user_alerts")
    op.drop_index(op.f("ix_user_alerts_scan_id"), table_name="user_alerts")
    op.drop_index(op.f("ix_user_alerts_alert_id"), table_name="user_alerts")
    op.drop_index(op.f("ix_user_alerts_monitored_batch_id"), table_name="user_alerts")
    op.drop_index(op.f("ix_user_alerts_user_id"), table_name="user_alerts")
    op.drop_table("user_alerts")

    op.drop_index(op.f("ix_monitored_batches_batch_number"), table_name="monitored_batches")
    op.drop_index(op.f("ix_monitored_batches_scan_id"), table_name="monitored_batches")
    op.drop_index(op.f("ix_monitored_batches_user_id"), table_name="monitored_batches")
    op.drop_table("monitored_batches")
