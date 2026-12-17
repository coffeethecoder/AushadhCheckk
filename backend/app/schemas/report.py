"""Pydantic schemas for problem reports (P14)."""

import uuid
from datetime import datetime

from pydantic import EmailStr, Field

from app.models.report import ReportKind, ReportStatus
from app.schemas.types import BatchNumber
from app.schemas.verification import CamelModel

# Long enough for a real account of a problem, short enough that the endpoint
# cannot be used as free storage. This is an unauthenticated write.
DESCRIPTION_MAX = 4000


class ReportRequest(CamelModel):
    """A submitted report. Works for guests — no auth required."""

    kind: ReportKind
    description: str = Field(min_length=1, max_length=DESCRIPTION_MAX)

    batch_number: BatchNumber | None = None
    scan_id: uuid.UUID | None = None
    batch_id: uuid.UUID | None = None
    contact_email: EmailStr | None = Field(default=None, max_length=255)


class ReportReceipt(CamelModel):
    """What the reporter gets back.

    `reference` is shown on the confirmation screen and may be read down a phone
    line, so it is short and unambiguous.
    """

    id: uuid.UUID
    reference: str


class ReportOut(CamelModel):
    """One report, for the admin triage list."""

    id: uuid.UUID
    reference: str
    kind: ReportKind
    description: str
    batch_number: str | None = None
    scan_id: uuid.UUID | None = None
    batch_id: uuid.UUID | None = None
    contact_email: str | None = None
    status: ReportStatus
    created_at: datetime


class ReportResults(CamelModel):
    """A page of reports."""

    results: list[ReportOut]
    total: int
    page: int
    limit: int
