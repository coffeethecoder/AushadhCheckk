"""Tests for PostgreSQL database models, connection, and health endpoint."""

import uuid
from datetime import date

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import check_db_connection
from app.main import app
from app.models import (
    Batch,
    CDSCOAlert,
    Manufacturer,
    Medicine,
    Source,
    VerificationLog,
)


@pytest.mark.asyncio
async def test_health_endpoint():
    """Verify /health endpoint returns status ok."""
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as ac:
        response = await ac.get("/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}


@pytest.mark.asyncio
async def test_db_connection_probe():
    """Verify active database connectivity with asyncpg."""
    connected = await check_db_connection()
    assert connected is True


@pytest.mark.asyncio
async def test_core_models_crud_flow(db_session: AsyncSession):
    """Verify CRUD operations and relational integrity across all 6 core tables."""
    session = db_session

    # 1. Create Medicine
    med = Medicine(
        brand_name="Test Med 500mg",
        generic_name="Paracetamol",
        composition="Paracetamol 500mg",
        dosage_form="Tablet",
        strength="500mg",
    )
    session.add(med)

    # 2. Create Manufacturer
    mfg = Manufacturer(
        name="Test Pharma Ltd",
        license_no="L-12345/2026",
        state="Maharashtra",
        address="Plot 42, MIDC, Mumbai",
    )
    session.add(mfg)
    await session.flush()

    # 3. Create Batch
    test_batch_num = f"B-{uuid.uuid4().hex[:8].upper()}"
    batch = Batch(
        batch_number=test_batch_num,
        medicine_id=med.id,
        manufacturer_id=mfg.id,
        manufacturing_date=date(2025, 1, 1),
        expiry_date=date(2027, 1, 1),
    )
    session.add(batch)

    # 4. Create Source
    src = Source(
        authority="CDSCO",
        document_name="Drug_Alert_Jan_2026.pdf",
        pdf_url="https://cdsco.gov.in/test.pdf",
        file_hash="abc123hash",
        month_year="January 2026",
        status="completed",
    )
    session.add(src)
    await session.flush()

    # 5. Create CDSCO Alert
    alert = CDSCOAlert(
        batch_id=batch.id,
        source_id=src.id,
        drug_name_reported="Test Med 500mg",
        manufacturer_reported="Test Pharma Ltd",
        nsq_reason="Fails dissolution test",
        testing_lab="Central Drugs Laboratory, Kolkata",
        alert_date=date(2026, 1, 15),
        source_page=3,
    )
    session.add(alert)

    # 6. Create Verification Log
    log = VerificationLog(
        batch_input=test_batch_num,
        drug_input="Test Med",
        manufacturer_input="Test Pharma",
        ocr_confidence=0.96,
        verdict="recalled",
        matched_batch_id=batch.id,
    )
    session.add(log)
    await session.commit()

    # Query and assert relationships
    stmt = select(Batch).where(Batch.id == batch.id)
    result = await session.execute(stmt)
    saved_batch = result.scalar_one()

    assert saved_batch.batch_number == test_batch_num
    assert saved_batch.medicine_id == med.id
    assert saved_batch.manufacturer_id == mfg.id

    # Query verification log
    log_stmt = select(VerificationLog).where(VerificationLog.id == log.id)
    log_res = await session.execute(log_stmt)
    saved_log = log_res.scalar_one()
    assert saved_log.verdict == "recalled"
    assert saved_log.matched_batch_id == batch.id
