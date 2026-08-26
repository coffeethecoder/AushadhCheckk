"""Public registry API router — the queryable interface CDSCO does not provide.

All endpoints here are public and unauthenticated by design (P11): the alert
data is already published by a regulator, and putting a login in front of it
would defeat the point of the product.
"""

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BeforeValidator
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import InvalidInputError, NotFoundError
from app.core.geo import VALID_ZONES
from app.db import get_db
from app.schemas.registry import (
    RecallAnalyticsResponse,
    RegistryFacets,
    RegistryStats,
    SearchResults,
    SearchSort,
)
from app.schemas.verification import BatchRecordOut, Coverage, DrugProfile, ManufacturerProfile
from app.services.profile_service import ProfileService
from app.services.registry_service import RegistryService

router = APIRouter(prefix="/batches", tags=["registry"])

DbSession = Annotated[AsyncSession, Depends(get_db)]


def _blank_to_none(value: object) -> object:
    """Treat an empty query parameter as absent.

    `?from=` conventionally means "no filter", but a bare `date | None` rejects
    the empty string with a 422. Cleared filters and hand-built URLs both hit
    this, so normalise it rather than making every caller strip the key.
    """
    return None if isinstance(value, str) and not value.strip() else value


OptionalDate = Annotated[date | None, BeforeValidator(_blank_to_none)]


@router.get("/stats", response_model=RegistryStats, summary="Landing-page counters")
async def stats(db: DbSession) -> RegistryStats:
    """Registry size and freshness."""
    return await RegistryService(db).stats()


@router.get(
    "/stats/recalls",
    response_model=RecallAnalyticsResponse,
    summary="Recall analytics for graphs and dashboard",
    description="Aggregated monthly, state, zone, and time-series recall metrics from published CDSCO alerts.",
)
async def recall_analytics(
    db: DbSession,
    date_from: Annotated[OptionalDate, Query(alias="from")] = None,
    date_to: Annotated[OptionalDate, Query(alias="to")] = None,
    state: Annotated[str | None, Query(max_length=100)] = None,
    zone: Annotated[str | None, Query(max_length=50)] = None,
) -> RecallAnalyticsResponse:
    """Aggregated recall analytics with optional date, state, and zone filters."""
    if date_from and date_to and date_from > date_to:
        raise InvalidInputError("'from' date cannot be after 'to' date.")

    canonical_zone: str | None = None
    if zone and zone.strip():
        z_clean = zone.strip().lower()
        matched_zone = next((z for z in VALID_ZONES if z.lower() == z_clean), None)
        if not matched_zone:
            valid_list = ", ".join(sorted(VALID_ZONES))
            raise InvalidInputError(f"Invalid zone '{zone}'. Must be one of: {valid_list}")
        canonical_zone = matched_zone

    return await RegistryService(db).recall_analytics(
        date_from=date_from,
        date_to=date_to,
        state=state.strip() if state and state.strip() else None,
        zone=canonical_zone,
    )


@router.get("/recent", response_model=list[BatchRecordOut], summary="Newest alerts")
async def recent(
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 5,
) -> list[BatchRecordOut]:
    """Most recently published CDSCO alerts, newest first."""
    return await RegistryService(db).recent(limit)


@router.get("/coverage", response_model=Coverage, summary="What a search covers")
async def coverage(db: DbSession) -> Coverage:
    """The quantified "we completed a search" line, on its own.

    `/scan/verify` already returns this inline so State B costs no extra round
    trip. This standalone form exists for P11 and for the "what did you check
    against?" link, which need the same numbers without running a verification
    to obtain them.
    """
    return await RegistryService(db).coverage()


@router.get("/facets", response_model=RegistryFacets, summary="Distinct filter values")
async def facets(db: DbSession) -> RegistryFacets:
    """Values for the P11 filter dropdowns. Changes only on ingest."""
    return await RegistryService(db).facets()


@router.get("/search", response_model=SearchResults, summary="Search published alerts")
async def search(
    db: DbSession,
    q: Annotated[str | None, Query(max_length=200)] = None,
    manufacturer: Annotated[str | None, Query(max_length=255)] = None,
    reason: Annotated[str | None, Query(max_length=255)] = None,
    lab: Annotated[str | None, Query(max_length=255)] = None,
    date_from: Annotated[OptionalDate, Query(alias="from")] = None,
    date_to: Annotated[OptionalDate, Query(alias="to")] = None,
    sort: SearchSort = SearchSort.PUBLISHED_DESC,
    page: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> SearchResults:
    """Full-text search over published alerts.

    `sort` is an enum, so an unknown value is a 422 before any SQL is built, and
    the repository maps it to a hard-coded column object rather than passing a
    string through (CLAUDE.md §3.3). `limit` is bounded here *and* clamped in the
    repository — an unbounded limit is a denial of service on its own.
    """
    return await RegistryService(db).search(
        q=q,
        manufacturer=manufacturer,
        reason=reason,
        lab=lab,
        date_from=date_from,
        date_to=date_to,
        sort=sort.value,
        page=page,
        limit=limit,
    )


@router.get(
    "/profile/manufacturer",
    response_model=ManufacturerProfile,
    summary="Manufacturer alert history (State B, zone 2)",
)
async def manufacturer_profile(
    db: DbSession,
    name: Annotated[str, Query(min_length=1, max_length=255)],
    months: Annotated[int, Query(ge=1, le=120)] = 24,
) -> ManufacturerProfile:
    """A manufacturer's published alert history.

    The name is a query parameter rather than a path segment: CDSCO publishes
    manufacturer strings containing slashes, commas and full postal addresses,
    which do not survive a path cleanly.

    Counts and dates only — never a score or grade (Invariant I2a).
    """
    profile = await ProfileService(db).manufacturer_profile(name, period_months=months)
    if profile is None:
        raise NotFoundError("Manufacturer not recognised")
    return profile


@router.get(
    "/profile/drug",
    response_model=DrugProfile,
    summary="Drug alert history (State B, zone 3)",
)
async def drug_profile(
    db: DbSession,
    name: Annotated[str, Query(min_length=1, max_length=255)],
) -> DrugProfile:
    """Alert history for one medicine across every manufacturer."""
    profile = await ProfileService(db).drug_profile(name)
    if profile is None:
        raise NotFoundError("Medicine not recognised")
    return profile


@router.get("/{record_id}", response_model=BatchRecordOut, summary="One registry record")
async def get_record(record_id: uuid.UUID, db: DbSession) -> BatchRecordOut:
    """One record with full provenance (P10). Public and shareable."""
    record = await RegistryService(db).get(record_id)
    if record is None:
        raise NotFoundError("Record not found")
    return record
