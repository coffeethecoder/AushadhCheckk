"""API tests for scan and verification endpoints (/scan/manual, /scan/verify)."""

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


@pytest.mark.asyncio
async def test_api_manual_recalled_batch(client: AsyncClient, db_session: AsyncSession):
    """POST /scan/manual on a batch with a published alert returns `recalled`."""
    uniq = uuid.uuid4().hex[:6].upper()
    batch_num = f"APIMAN-REC-{uniq}"

    med_repo = MedicineRepository(db_session)
    mfg_repo = ManufacturerRepository(db_session)
    batch_repo = BatchRepository(db_session)
    src_repo = SourceRepository(db_session)
    alert_repo = AlertRepository(db_session)

    med, _ = await med_repo.get_or_create(f"API Recalled Drug {uniq}")
    mfg, _ = await mfg_repo.get_or_create(f"API Recalled Pharma {uniq} Ltd")
    batch, _ = await batch_repo.get_or_create(
        batch_number=batch_num,
        medicine_id=med.id,
        manufacturer_id=mfg.id,
    )
    source, _ = await src_repo.get_or_create(
        authority="CDSCO",
        document_name=f"API Recall Doc {uniq}.pdf",
        file_hash=f"api-hash-{uniq}",
    )
    _alert, _ = await alert_repo.get_or_create(
        batch_id=batch.id,
        source_id=source.id,
        drug_name_reported=med.brand_name,
        manufacturer_reported=mfg.name,
        nsq_reason="Failed disintegration test",
        alert_date=date(2025, 2, 1),
        testing_lab="Central Drugs Testing Laboratory, Mumbai",
    )
    await db_session.commit()

    # Call /scan/manual with frontend camelCase format
    response = await client.post("/scan/manual", json={"batchNumber": batch_num})

    assert response.status_code == 200
    data = response.json()

    # Exactly the three states the frontend switches on (Invariant I2).
    assert data["verdict"] == "recalled"
    assert data["batchNumber"] == batch_num
    assert data["drugName"] == med.brand_name
    assert data["manufacturer"] == mfg.name

    # State A carries the matched record the P7 banner renders.
    record = data["matchedRecord"]
    assert record is not None
    assert record["nsqReason"] == "Failed disintegration test"
    assert record["testingLab"] == "Central Drugs Testing Laboratory, Mumbai"
    assert record["source"]["checksum"] == f"api-hash-{uniq}"

    # Fields the frontend reads unconditionally.
    assert data["id"]
    assert "verifiedAt" in data
    assert "latencyMs" in data
    # A guest is never enrolled — there would be nobody to notify. The count
    # beside it is the GLOBAL "N batches currently monitored" figure from Zone 5,
    # not this caller's, so it moves with the database and must not be asserted
    # as a literal.
    assert data["monitoring"]["enrolled"] is False
    assert isinstance(data["monitoring"]["monitoredBatchCount"], int)


@pytest.mark.asyncio
async def test_api_manual_unmatched_batch_is_no_alert_on_record(client: AsyncClient):
    """An unmatched batch is `no_alert_on_record` — the common case, not an error.

    There is deliberately no "safe" or "clean" verdict: we found no published
    alert, which is not the same as the medicine being fine (Invariant I2).
    """
    uniq = uuid.uuid4().hex[:8].upper()
    fake_batch = f"FAKE-{uniq}"

    response = await client.post("/scan/manual", json={"batchNumber": fake_batch})

    assert response.status_code == 200
    data = response.json()

    assert data["verdict"] == "no_alert_on_record"
    assert data["batchNumber"] == fake_batch
    assert data["matchedRecord"] is None
    # State B quantifies the search so "we found nothing" reads as "we looked".
    assert data["coverage"] is not None
    assert data["coverage"]["totalBatchRecords"] >= 0


@pytest.mark.asyncio
async def test_api_manual_empty_batch_is_not_in_registry(client: AsyncClient):
    """An unusable batch number is `not_in_registry` — no search was possible."""
    response = await client.post("/scan/manual", json={"batchNumber": "   "})

    assert response.status_code == 200
    data = response.json()

    assert data["verdict"] == "not_in_registry"
    assert data["matchedRecord"] is None


@pytest.mark.asyncio
async def test_api_manual_overlong_batch_is_rejected(client: AsyncClient):
    """An overlong batch number is refused at the edge, not at the database.

    `verification_logs.batch_input` is String(100); without the cap this reached
    Postgres and raised a truncation error as a 500 (CLAUDE.md §3.3).
    """
    response = await client.post("/scan/manual", json={"batchNumber": "A" * 5000})
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_nonsensical_batch_is_not_in_registry_not_a_completed_search(client: AsyncClient):
    """`---` is unparseable, not merely unmatched (Work Breakdown §445).

    Returning `no_alert_on_record` here would tell the user we checked 6,000+
    records for a string of hyphens — claiming a search that never meaningfully
    ran. Found by scripts/verdict_sweep.py.
    """
    for junk in ("---", "...", "///", "  --  "):
        response = await client.post("/scan/manual", json={"batchNumber": junk})
        assert response.status_code == 200
        assert response.json()["verdict"] == "not_in_registry", f"{junk!r} should not search"

    # A batch number with even one alphanumeric character IS searchable.
    searchable = await client.post("/scan/manual", json={"batchNumber": "A-1"})
    assert searchable.json()["verdict"] == "no_alert_on_record"


@pytest.mark.asyncio
async def test_api_verdicts_are_exactly_the_three_states(client: AsyncClient):
    """No response may carry a verdict outside the three states (Invariant I2)."""
    allowed = {"recalled", "no_alert_on_record", "not_in_registry"}

    for payload in ({"batchNumber": "   "}, {"batchNumber": "ZZZ-NOT-REAL-0001"}):
        response = await client.post("/scan/manual", json=payload)
        assert response.status_code == 200
        assert response.json()["verdict"] in allowed


@pytest.mark.asyncio
async def test_api_verify_with_frontend_payload(client: AsyncClient, db_session: AsyncSession):
    """Test POST /scan/verify with complete frontend confirmedFields payload."""
    uniq = uuid.uuid4().hex[:6].upper()
    batch_num = f"APIVERIFY-{uniq}"

    med_repo = MedicineRepository(db_session)
    mfg_repo = ManufacturerRepository(db_session)
    batch_repo = BatchRepository(db_session)
    src_repo = SourceRepository(db_session)
    alert_repo = AlertRepository(db_session)

    med, _ = await med_repo.get_or_create(f"Verified Drug {uniq}")
    mfg, _ = await mfg_repo.get_or_create(f"Verified Pharma {uniq} Ltd")
    batch, _ = await batch_repo.get_or_create(
        batch_number=batch_num,
        medicine_id=med.id,
        manufacturer_id=mfg.id,
    )
    source, _ = await src_repo.get_or_create(
        authority="CDSCO",
        document_name=f"Verified Doc {uniq}",
        file_hash=f"verify-hash-{uniq}",
    )
    _alert, _ = await alert_repo.get_or_create(
        batch_id=batch.id,
        source_id=source.id,
        drug_name_reported=med.brand_name,
        manufacturer_reported=mfg.name,
        nsq_reason="Failed assay of paracetamol",
        alert_date=date(2025, 3, 1),
        testing_lab="CDL Kolkata",
    )
    await db_session.commit()

    frontend_payload = {
        "scanId": str(uuid.uuid4()),
        "batchNumber": f"  api verify - {uniq.lower()}  ",
        "drugName": f"Verified Drug {uniq}",
        "manufacturer": f"Verified Pharma {uniq} Ltd",
        "mfgDate": "2025-01-01",
        "expDate": "2027-01-01",
    }

    response = await client.post("/scan/verify", json=frontend_payload)

    assert response.status_code == 200
    data = response.json()

    assert data["verdict"] == "recalled"
    assert data["batchNumber"] == batch_num
    assert data["matchedRecord"]["nsqReason"] == "Failed assay of paracetamol"
    assert data["matchedRecord"]["testingLab"] == "CDL Kolkata"
