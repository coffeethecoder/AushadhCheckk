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
    """Test POST /scan/manual with an existing recalled batch returns RECALLED."""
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

    assert data["verdict"] == "RECALLED"
    assert data["batchNumber"] == batch_num
    assert data["drugName"] == med.brand_name
    assert data["manufacturer"] == mfg.name
    assert "alerts" in data
    assert len(data["alerts"]) == 1
    assert data["alerts"][0]["nsqReason"] == "Failed disintegration test"
    assert data["alerts"][0]["testingLab"] == "Central Drugs Testing Laboratory, Mumbai"
    assert data["alerts"][0]["source"]["documentName"] == f"API Recall Doc {uniq}.pdf"
    assert "verifiedAt" in data
    assert "latencyMs" in data


@pytest.mark.asyncio
async def test_api_manual_fake_batch_unverified(client: AsyncClient):
    """Test POST /scan/manual with unknown batch returns UNVERIFIED."""
    uniq = uuid.uuid4().hex[:8].upper()
    fake_batch = f"FAKE-{uniq}"

    response = await client.post("/scan/manual", json={"batchNumber": fake_batch})

    assert response.status_code == 200
    data = response.json()

    assert data["verdict"] == "UNVERIFIED"
    assert data["batchNumber"] == fake_batch
    assert data["alerts"] == []
    assert data["batch"] is None
    assert "not found" in data["disclaimer"].lower()


@pytest.mark.asyncio
async def test_api_manual_empty_batch_invalid_input(client: AsyncClient):
    """Test POST /scan/manual with empty/whitespace batch returns INVALID_INPUT."""
    response = await client.post("/scan/manual", json={"batchNumber": "   "})

    assert response.status_code == 200
    data = response.json()

    assert data["verdict"] == "INVALID_INPUT"
    assert "Invalid or empty batch number" in data["disclaimer"]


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

    assert data["verdict"] == "RECALLED"
    assert data["batchNumber"] == batch_num
    assert len(data["alerts"]) == 1
    assert data["alerts"][0]["nsqReason"] == "Failed assay of paracetamol"
    assert data["alerts"][0]["testingLab"] == "CDL Kolkata"
