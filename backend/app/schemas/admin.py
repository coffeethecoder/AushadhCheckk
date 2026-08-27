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


class MonthlyAlerts(CamelModel):
    """Alerts published in one calendar month, with the running registry total.

    Derived from `CDSCOAlert.alert_date` — the date CDSCO published the finding,
    not the date we ingested it. Those differ by years for the back-catalogue,
    and the publication date is the one that describes the registry.
    """

    month: str  # "2026-08"
    alerts: int
    cumulative: int


class IngestSource(CamelModel):
    """One ingested source document."""

    document_name: str
    ingested_at: datetime
    status: str
    alerts: int
    month_year: str | None = None


class AdminActivity(CamelModel):
    """Real ingest and publication history for the dashboard panels.

    Split from `AdminStats` because these are list aggregates rather than
    counters, and because the dashboard previously drew this section from
    hardcoded sample arrays — a monthly ingest cadence that never happened, and
    a review-queue depth that contradicted the queue page one click away.
    """

    alerts_by_month: list[MonthlyAlerts]
    recent_ingests: list[IngestSource]
