"""Pydantic schemas for the public registry endpoints (P1, P10, P11)."""

from datetime import datetime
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
