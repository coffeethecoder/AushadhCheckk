"""API tests for the public registry endpoints (/batches/*)."""

import uuid
from datetime import date

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.alert_repo import AlertRepository
from app.repositories.batch_repo import BatchRepository
from app.repositories.manufacturer_repo import ManufacturerRepository
from app.repositories.medicine_repo import MedicineRepository
from app.repositories.source_repo import SourceRepository


async def _make_alert(db_session: AsyncSession, uniq: str, reason: str = "Failed dissolution"):
    """Create one published alert with full provenance."""
    med, _ = await MedicineRepository(db_session).get_or_create(f"Reg Drug {uniq}")
    mfg, _ = await ManufacturerRepository(db_session).get_or_create(f"Reg Pharma {uniq} Ltd")
    batch, _ = await BatchRepository(db_session).get_or_create(
        batch_number=f"REG-{uniq}",
        medicine_id=med.id,
        manufacturer_id=mfg.id,
    )
    source, _ = await SourceRepository(db_session).get_or_create(
        authority="CDSCO",
        document_name=f"Reg Doc {uniq}.pdf",
        file_hash=f"reg-hash-{uniq}",
    )
    alert, _ = await AlertRepository(db_session).get_or_create(
        batch_id=batch.id,
        source_id=source.id,
        drug_name_reported=med.brand_name,
        manufacturer_reported=mfg.name,
        nsq_reason=reason,
        alert_date=date(2025, 6, 1),
        testing_lab=f"Lab {uniq}",
    )
    await db_session.commit()
    return alert, batch, med, mfg


@pytest.mark.asyncio
async def test_search_finds_record_and_returns_contract_shape(
    client: AsyncClient, db_session: AsyncSession
):
    """A search hit carries the fields the P11 table and P10 page render."""
    uniq = uuid.uuid4().hex[:8].upper()
    _alert, batch, med, _mfg = await _make_alert(db_session, uniq)

    response = await client.get("/batches/search", params={"q": med.brand_name})
    assert response.status_code == 200
    data = response.json()

    assert data["total"] >= 1
    assert data["page"] == 1
    row = next(r for r in data["results"] if r["batchNumber"] == batch.batch_number)
    assert row["drugName"] == med.brand_name
    assert row["nsqReason"] == "Failed dissolution"
    # Invariant I7 — provenance travels with every record.
    assert row["source"]["checksum"] == f"reg-hash-{uniq}"


@pytest.mark.asyncio
async def test_manufacturer_filter_matches_across_cdsco_spellings(
    client: AsyncClient, db_session: AsyncSession
):
    """The maker filter must survive CDSCO's inconsistent spelling of one company.

    CDSCO packs the company name and its full postal address into a single
    field, and spells the same company differently between filings:

        Argon Remedies Pvt Ltd, Sarvarkhera, Moradabad Road, ...
        Argon Remedies Pvt. Ltd., Sarverkhera, Moradabad Road, ...
        M/s.Argon Remedies Pvt. Ltd., Sarverkhera. Moradabad Road, ...

    The batch-detail page passes one stored value straight back in to ask for
    "other alerts from this manufacturer". Under a plain substring match that
    returned only the single filing the string came from, so a manufacturer with
    21 published alerts was rendered as having none — a false clean record,
    which is the failure mode §2 cares most about.
    """
    uniq = uuid.uuid4().hex[:8].upper()
    med, _ = await MedicineRepository(db_session).get_or_create(f"Spelling Drug {uniq}")
    mfg, _ = await ManufacturerRepository(db_session).get_or_create(f"Spelling Pharma {uniq}")
    source, _ = await SourceRepository(db_session).get_or_create(
        authority="CDSCO",
        document_name=f"Spelling Doc {uniq}.pdf",
        file_hash=f"spelling-hash-{uniq}",
    )

    # The same company, as three different filings would record it.
    spellings = [
        f"Spelling Pharma {uniq} Pvt Ltd, Sarvarkhera, Moradabad Road, Kashipur-244713.",
        f"Spelling Pharma {uniq} Pvt. Ltd., Sarverkhera, Moradabad Road, Kashipur (UK)",
        f"M/s.Spelling Pharma {uniq} Pvt. Ltd., Sarverkhera. Kashipur, U S Nagar",
    ]
    for index, reported in enumerate(spellings):
        batch, _ = await BatchRepository(db_session).get_or_create(
            batch_number=f"SPELL-{uniq}-{index}",
            medicine_id=med.id,
            manufacturer_id=mfg.id,
        )
        await AlertRepository(db_session).get_or_create(
            batch_id=batch.id,
            source_id=source.id,
            drug_name_reported=med.brand_name,
            manufacturer_reported=reported,
            nsq_reason="Failed dissolution",
            alert_date=date(2025, 6, 1),
            testing_lab=f"Lab {uniq}",
        )
    await db_session.commit()

    # Every spelling — including a whole stored value handed back verbatim —
    # must find all three filings, not just its own.
    for reported in spellings:
        response = await client.get("/batches/search", params={"manufacturer": reported})
        assert response.status_code == 200
        assert response.json()["total"] == 3, f"missed siblings for: {reported}"

    # The bare entity name works too — that is what a person types into P11.
    response = await client.get(
        "/batches/search", params={"manufacturer": f"Spelling Pharma {uniq}"}
    )
    assert response.json()["total"] == 3

    # The filter must still discriminate: a different company is not swept in
    # just because punctuation was normalised away.
    response = await client.get("/batches/search", params={"manufacturer": f"Unrelated {uniq}"})
    assert response.json()["total"] == 0


@pytest.mark.asyncio
async def test_search_rejects_sort_outside_the_allowlist(client: AsyncClient):
    """A sort value from the client must never reach SQL as a string (§3.3).

    An identifier cannot be parameterised, so anything outside the enum has to
    be refused before the query is built. `ORDER BY` looking harmless is exactly
    how injection lands in a codebase like this.
    """
    for bad in ("alert_date; DROP TABLE batches--", "id", "1", "alert_date ASC"):
        response = await client.get("/batches/search", params={"sort": bad})
        assert response.status_code == 422, f"{bad!r} was not rejected"

    for good in ("published_desc", "published_asc"):
        assert (await client.get("/batches/search", params={"sort": good})).status_code == 200


@pytest.mark.asyncio
async def test_search_query_metacharacters_are_treated_as_data(client: AsyncClient):
    """SQL metacharacters in `q` are a literal search term, never syntax."""
    response = await client.get("/batches/search", params={"q": "' OR 1=1--"})
    assert response.status_code == 200
    # A working injection would return the whole table; a bound parameter finds nothing.
    assert response.json()["total"] == 0


@pytest.mark.asyncio
async def test_search_limit_is_bounded(client: AsyncClient):
    """An unbounded limit is a denial of service even without injection (§3.3)."""
    assert (await client.get("/batches/search", params={"limit": 0})).status_code == 422
    assert (await client.get("/batches/search", params={"limit": 101})).status_code == 422
    assert (await client.get("/batches/search", params={"limit": -5})).status_code == 422

    ok = await client.get("/batches/search", params={"limit": 100})
    assert ok.status_code == 200
    assert len(ok.json()["results"]) <= 100


@pytest.mark.asyncio
async def test_search_blank_date_filter_means_unset(client: AsyncClient):
    """`?from=` is a cleared filter, not a malformed date."""
    assert (await client.get("/batches/search?from=&to=")).status_code == 200
    assert (await client.get("/batches/search?from=notadate")).status_code == 422


@pytest.mark.asyncio
async def test_get_record_returns_provenance_and_404s_when_absent(
    client: AsyncClient, db_session: AsyncSession
):
    """P10 is a citable artefact, so the source block must come back with it."""
    uniq = uuid.uuid4().hex[:8].upper()
    alert, batch, _med, _mfg = await _make_alert(db_session, uniq)

    response = await client.get(f"/batches/{alert.id}")
    assert response.status_code == 200
    data = response.json()
    assert data["batchNumber"] == batch.batch_number
    assert data["source"]["checksum"] == f"reg-hash-{uniq}"

    missing = await client.get(f"/batches/{uuid.uuid4()}")
    assert missing.status_code == 404


@pytest.mark.asyncio
async def test_stats_and_facets_are_real_numbers(client: AsyncClient, db_session: AsyncSession):
    """Landing-page counters come from the registry, never from a placeholder."""
    uniq = uuid.uuid4().hex[:8].upper()
    await _make_alert(db_session, uniq)

    stats = (await client.get("/batches/stats")).json()
    assert stats["batchRecords"] >= 1
    assert stats["alerts"] >= 1

    facets = (await client.get("/batches/facets")).json()
    assert isinstance(facets["manufacturers"], list)
    assert isinstance(facets["reasons"], list)
    assert isinstance(facets["labs"], list)
