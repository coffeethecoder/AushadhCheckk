"""Pydantic schemas for the admin dashboard (P16)."""

from datetime import datetime

from app.schemas.verification import CamelModel


class VerdictSplit(CamelModel):
    """Scan volume broken down by verdict. No "safe" bucket (Invariant I2)."""

    recalled: int = 0
    no_alert_on_record: int = 0
    not_in_registry: int = 0


class AdminStats(CamelModel):
    """Operational counters for the admin dashboard.

    Anything not yet measured is `None`, never a stand-in number. An admin
    dashboard is where figures get screenshotted and quoted, so a plausible
    invented value is more dangerous here than an obvious blank.
    """

    registry_size: int
    alerts_published: int
    registry_updated_at: datetime | None = None

    total_scans: int
    scans_by_verdict: VerdictSplit

    accounts: int

    # Not measurable yet, and deliberately null rather than 0 — zero would read
    # as "measured, and the answer is none".
    #
    # `parse_accuracy` needs the ML pipeline and a labelled held-out set; the
    # round-1 feedback asked about CV accuracy and the honest answer today is
    # that it has not been measured.
    parse_accuracy: float | None = None
    # Needs the backward channel (alerts table + notification delivery).
    alerts_delivered: int | None = None
    review_queue_depth: int | None = None
