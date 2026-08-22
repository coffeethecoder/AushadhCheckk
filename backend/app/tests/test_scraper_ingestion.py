"""Tests for CDSCO scraper ingestion pipeline integration."""

import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.batch import Batch
from app.models.cdsco_alert import CDSCOAlert
from app.schemas.verification import VerificationRequest, VerificationVerdict
from app.services.ingestion_service import CDSCOIngestionService
from app.services.verification_service import VerificationService


@pytest.mark.asyncio
async def test_1_scraper_dict_conversion_and_ingestion(db_session: AsyncSession):
    """Test 1: Scraper records dictionary is converted and ingested with full relational mapping."""
    uniq = uuid.uuid4().hex[:6].upper()
    batch_num = f"SCRAPE-{uniq}"
    drug_name = f"Scraped Drug {uniq} 500mg"
    mfg_name = f"M/s Scraped Pharma {uniq} Ltd."

    scraper_records = [
        {
            "drug_name": drug_name,
            "batch_number": batch_num,
            "manufacturer": mfg_name,
            "mfg_date": "2025-01-01",
            "exp_date": "2027-01-01",
            "nsq_result": "Failed dissolution test",
            "reporting_lab": "CDSCO lab",
            "reported_by": "CDL Kolkata",
            "source_month": "Jan-2025",
        }
    ]

    service = CDSCOIngestionService(db_session)
    metadata = {
        "authority": "CDSCO",
        "document_name": f"Live Scraper Test Doc {uniq}",
        "filename": "cdsco_scraper",
        "month_year": "Jan-2025",
    }
    stats = await service.ingest_records(scraper_records, metadata=metadata, dry_run=False)

    assert stats.records_processed == 1
    assert stats.medicines_created == 1
    assert stats.manufacturers_created == 1
    assert stats.batches_created == 1
    assert stats.alerts_created == 1
    assert stats.skipped == 0
    assert len(stats.errors) == 0

    # Verify relational links in database
    stmt = (
        select(CDSCOAlert)
        .options(
            selectinload(CDSCOAlert.batch).selectinload(Batch.medicine),
            selectinload(CDSCOAlert.batch).selectinload(Batch.manufacturer),
            selectinload(CDSCOAlert.source),
        )
        .join(Batch, CDSCOAlert.batch_id == Batch.id)
        .where(Batch.batch_number == batch_num)
    )
    res = await db_session.execute(stmt)
    alert = res.scalar_one_or_none()

    assert alert is not None
    assert alert.batch.medicine.brand_name == drug_name.upper()
    assert alert.batch.manufacturer.name == f"SCRAPED PHARMA {uniq} LTD."
    assert alert.testing_lab == "CDL Kolkata"
    assert alert.source_reference == "CDSCO lab"
    assert alert.source.document_name == f"Live Scraper Test Doc {uniq}"


@pytest.mark.asyncio
async def test_2_scraper_ingestion_is_idempotent(db_session: AsyncSession):
    """Test 2: Ingesting scraper output twice does not create duplicate entities."""
    uniq = uuid.uuid4().hex[:6].upper()
    batch_num = f"SCRAPE-IDEM-{uniq}"

    scraper_records = [
        {
            "drug_name": f"Scraped Idem Drug {uniq}",
            "batch_number": batch_num,
            "manufacturer": f"Scraped Idem Mfg {uniq}",
            "mfg_date": "2025-01-01",
            "exp_date": "2027-01-01",
            "nsq_result": "Failed assay",
            "reporting_lab": "State lab",
            "reported_by": "RDTL Guwahati",
            "source_month": "Feb-2025",
        }
    ]

    service = CDSCOIngestionService(db_session)
    metadata = {
        "authority": "CDSCO",
        "document_name": f"Idempotent Scraper Doc {uniq}",
        "filename": "cdsco_scraper",
        "file_hash": f"hash-scraper-{uniq}",
        "month_year": "Feb-2025",
    }

    # First run (creates)
    stats1 = await service.ingest_records(scraper_records, metadata=metadata, dry_run=False)
    assert stats1.alerts_created == 1
    assert stats1.batches_created == 1

    # Second run (skips duplicates)
    stats2 = await service.ingest_records(scraper_records, metadata=metadata, dry_run=False)
    assert stats2.alerts_created == 0
    assert stats2.alerts_existing == 1
    assert stats2.batches_created == 0
    assert stats2.batches_existing == 1
    assert stats2.sources_created == 0
    assert stats2.sources_existing == 1


@pytest.mark.asyncio
async def test_3_scraper_malformed_records_handled_safely(db_session: AsyncSession):
    """Test 3: Malformed scraper records (missing fields, inverted dates) are handled gracefully."""
    uniq = uuid.uuid4().hex[:6].upper()

    scraper_records = [
        # Record 1: missing drug name (should skip)
        {
            "drug_name": "",
            "batch_number": f"B1-{uniq}",
            "manufacturer": "Mfg Co",
            "nsq_result": "Failed dissolution",
        },
        # Record 2: missing batch number (should skip)
        {
            "drug_name": "Valid Drug",
            "batch_number": "",
            "manufacturer": "Mfg Co",
            "nsq_result": "Failed dissolution",
        },
        # Record 3: expiry before manufacturing (should keep alert, nullify expiry)
        {
            "drug_name": f"Date Anomaly Drug {uniq}",
            "batch_number": f"BANOM-{uniq}",
            "manufacturer": f"Mfg Anom {uniq}",
            "mfg_date": "2025-06-01",
            "exp_date": "2024-05-01",
            "nsq_result": "Failed sterility",
        },
    ]

    service = CDSCOIngestionService(db_session)
    stats = await service.ingest_records(scraper_records, dry_run=False)

    assert stats.records_processed == 3
    assert stats.skipped == 2
    assert stats.date_anomalies == 1
    assert stats.alerts_created == 1
    assert stats.batches_created == 1


@pytest.mark.asyncio
async def test_4_verification_engine_works_on_scraper_ingested_records(db_session: AsyncSession):
    """Test 4: VerificationService correctly verifies batches ingested via the scraper."""
    uniq = uuid.uuid4().hex[:6].upper()
    batch_num = f"SCRAPE-VERIFY-{uniq}"

    scraper_records = [
        {
            "drug_name": f"Amoxicillin 500mg {uniq}",
            "batch_number": batch_num,
            "manufacturer": f"Cipla {uniq} Ltd",
            "mfg_date": "2025-01-01",
            "exp_date": "2027-01-01",
            "nsq_result": "Assay of Amoxicillin fails specification (71%)",
            "reporting_lab": "CDSCO lab",
            "reported_by": "Central Drugs Laboratory, Kolkata",
            "source_month": "Mar-2025",
        }
    ]

    ingest_service = CDSCOIngestionService(db_session)
    await ingest_service.ingest_records(scraper_records, dry_run=False)

    # Now verify using VerificationService
    verify_service = VerificationService(db_session)
    response = await verify_service.verify(VerificationRequest(batch_number=batch_num))

    assert response.verdict == VerificationVerdict.RECALLED
    assert response.batch_number == batch_num
    assert len(response.alerts) == 1
    assert response.alerts[0].nsq_reason == "Assay of Amoxicillin fails specification (71%)"
    assert response.alerts[0].testing_lab == "Central Drugs Laboratory, Kolkata"
    assert response.alerts[0].source_reference == "CDSCO lab"
