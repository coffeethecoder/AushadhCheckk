"""Problem reports — the support and data-quality inbox (P14).

**This is not the backward channel.** That name means the re-check-and-notify
system in L5, and reusing it here muddles the differentiator.

**This does not file anything with a regulator.** Claiming a medicine has been
reported to CDSCO when it has not would be indefensible; the UI links out to
PvPI for that. Nothing in this table is transmitted anywhere.
"""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Optional

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.user import User


class ReportKind(StrEnum):
    """What the person is telling us about."""

    SUSPECTED_QUALITY_ISSUE = "suspected_quality_issue"
    # The highest-value kind: our registry disagreeing with the source document.
    REGISTRY_DATA_ERROR = "registry_data_error"
    APP_PROBLEM = "app_problem"


class ReportStatus(StrEnum):
    """Where the report stands in triage."""

    OPEN = "open"
    REVIEWED = "reviewed"
    CLOSED = "closed"


class ProblemReport(Base):
    """One submitted report.

    Guests can file these, so `user_id` is nullable and the endpoint is rate
    limited per IP — it is the only unauthenticated write in the system.
    """

    __tablename__ = "problem_reports"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('suspected_quality_issue', 'registry_data_error', 'app_problem')",
            name="ck_problem_reports_kind",
        ),
        CheckConstraint(
            "status IN ('open', 'reviewed', 'closed')",
            name="ck_problem_reports_status",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # Short, human-quotable, and shown on the confirmation screen so someone can
    # read it down a phone line.
    reference: Mapped[str] = mapped_column(String(20), nullable=False, unique=True, index=True)

    kind: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    # Untrusted free text. Length-capped at the edge and again here, stored as
    # data, and never interpolated into a query or an LLM prompt (§3.6).
    description: Mapped[str] = mapped_column(Text, nullable=False)

    # Context, all optional — whichever screen the person came from.
    batch_number: Mapped[str | None] = mapped_column(String(100), nullable=True)
    scan_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("verification_logs.id", ondelete="SET NULL"),
        nullable=True,
    )
    batch_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("cdsco_alerts.id", ondelete="SET NULL"),
        nullable=True,
    )

    # Null for a guest report. CASCADE so account deletion takes it: the person
    # asked us to erase what we hold about them, and a report they filed is part
    # of that (§3.9).
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    # Optional, and never required — a guest can report without giving one. It
    # is the only personal data this table holds by itself.
    contact_email: Mapped[str | None] = mapped_column(String(255), nullable=True)

    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default=ReportStatus.OPEN.value, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )

    user: Mapped[Optional["User"]] = relationship("User")

    def __repr__(self) -> str:
        return f"<ProblemReport(reference='{self.reference}', kind='{self.kind}')>"
