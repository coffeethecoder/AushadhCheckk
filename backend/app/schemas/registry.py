"""Pydantic schemas for the public registry endpoints (P1, P10, P11) and Recall Analytics."""

from datetime import date, datetime
from enum import StrEnum

from pydantic import Field

from app.schemas.verification import BatchRecordOut, CamelModel


class SearchSort(StrEnum):
    """Allowed sort orders.

    An enum, not a free string: a sort column arriving from the client must
    never reach SQL as text (CLAUDE.md §3.3). FastAPI rejects anything outside
    these two with a 422 before the query is built, and the repository maps the
    value to a hard-coded column object.
    """

    PUBLISHED_DESC = "published_desc"
    PUBLISHED_ASC = "published_asc"


class ZoneEnum(StrEnum):
    """CDSCO Regulatory Zones."""

    NORTH = "North"
    SOUTH = "South"
    EAST = "East"
    WEST = "West"
    CENTRAL = "Central"
    NORTH_EAST = "North-East"


class RegistryStats(CamelModel):
    """Landing-page counters (P1)."""

    batch_records: int
    alerts: int
    scans_performed: int
    batches_monitored: int
    registry_updated_at: datetime | None = None


class SearchResults(CamelModel):
    """One page of registry search results (P11)."""

    results: list[BatchRecordOut] = Field(default_factory=list)
    total: int
    page: int
    limit: int


class RegistryFacets(CamelModel):
    """Distinct filter values, so a dropdown can never offer a value that
    matches nothing. Changes only on ingest, so it is cacheable."""

    manufacturers: list[str] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)
    labs: list[str] = Field(default_factory=list)


class DateRangeOut(CamelModel):
    """Start and end date boundaries for query results."""

    from_: date | None = Field(default=None, alias="from")
    to: date | None = None


class MonthlyRecallCount(CamelModel):
    """Monthly aggregate count of published NSQ recall alerts."""

    month: str = Field(..., description="Calendar month in YYYY-MM format")
    count: int = Field(..., description="Total alerts published in this month")


class StateRecallCount(CamelModel):
    """State-level aggregate count of published NSQ recall alerts."""

    state: str = Field(..., description="Indian state name or 'Others / Unspecified'")
    zone: str = Field(..., description="CDSCO regulatory zone")
    count: int = Field(..., description="Total alerts for this state")


class ZoneRecallCount(CamelModel):
    """Zone-level aggregate count of published NSQ recall alerts."""

    zone: str = Field(
        ...,
        description="CDSCO regulatory zone (North, South, East, West, Central, North-East, Other)",
    )
    count: int = Field(..., description="Total alerts for this zone")


class TimeSeriesRecallCount(CamelModel):
    """Multi-dimensional monthly time series item grouped by month, state, and zone."""

    month: str = Field(..., description="Calendar month in YYYY-MM format")
    state: str = Field(..., description="Indian state name")
    zone: str = Field(..., description="CDSCO regulatory zone")
    count: int = Field(..., description="Alert count for this month, state, and zone")


class RecallAnalyticsResponse(CamelModel):
    """Complete aggregated response payload for the frontend recall graph/dashboard."""

    total_alerts: int = Field(..., description="Total alerts matching filter criteria")
    date_range: DateRangeOut = Field(..., description="Effective date range of matching alerts")
    monthly: list[MonthlyRecallCount] = Field(
        default_factory=list, description="Chronological monthly counts"
    )
    by_state: list[StateRecallCount] = Field(
        default_factory=list, description="Counts broken down by Indian state"
    )
    by_zone: list[ZoneRecallCount] = Field(
        default_factory=list, description="Counts broken down by CDSCO zone"
    )
    time_series: list[TimeSeriesRecallCount] = Field(
        default_factory=list, description="Combined month + state + zone series"
    )
