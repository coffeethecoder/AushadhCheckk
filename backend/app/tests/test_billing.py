"""Point-of-sale bill check (Round 2.1 feedback).

Catching a recalled batch at the counter, before the sale completes.

Two things are under test. **The guard**, because a bill reveals what a pharmacy
stocks and sells and the endpoint is not free to call. And **Invariant I1** — the
verdict on a bill line is the same deterministic registry lookup as everywhere
else, delegated to the same service, never re-derived here.
"""

import uuid
from datetime import UTC, date, datetime

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.rate_limit import clear_all_limiters
from app.models.batch import Batch
from app.models.cdsco_alert import CDSCOAlert
from app.models.inventory import InventoryItem
from app.models.manufacturer import Manufacturer
from app.models.medicine import Medicine
from app.models.source import Source

GOOD_PASSWORD = "correct-horse-battery"


@pytest.fixture(autouse=True)
def _reset_limiters():
    clear_all_limiters()
    yield
    clear_all_limiters()


async def _pharmacist(client: AsyncClient, prefix: str = "till") -> str:
    email = f"{prefix}-{uuid.uuid4().hex[:8]}@example.com"
    response = await client.post(
        "/auth/register",
        json={
            "name": "Chemist",
            "email": email,
            "password": GOOD_PASSWORD,
            "role": "pharmacist",
            "pharmacyName": "Corner Chemist",
            "drugLicenseNumber": "MH-12345",
        },
    )
    assert response.status_code == 201
    return email


async def _patient(client: AsyncClient) -> str:
    email = f"buyer-{uuid.uuid4().hex[:8]}@example.com"
    response = await client.post(
        "/auth/register",
        json={"name": "Buyer", "email": email, "password": GOOD_PASSWORD},
    )
    assert response.status_code == 201
    return email


async def _recalled_batch(db: AsyncSession) -> str:
    """Put one genuinely recalled batch in the registry."""
    unique = uuid.uuid4().hex[:8].upper()
    batch_number = f"BILL{unique}"

    medicine = Medicine(brand_name=f"Amoxicillin 500mg {unique}")
    manufacturer = Manufacturer(name=f"MEDCURE PHARMA {unique}")
    db.add_all([medicine, manufacturer])
    await db.flush()

    batch = Batch(
        batch_number=batch_number, medicine_id=medicine.id, manufacturer_id=manufacturer.id
    )
    source = Source(
        authority="CDSCO",
        document_name=f"NSQ_{unique}.pdf",
        file_hash=uuid.uuid4().hex,
        ingested_at=datetime.now(UTC),
    )
    db.add_all([batch, source])
    await db.flush()
    db.add(
        CDSCOAlert(
            batch_id=batch.id,
            source_id=source.id,
            drug_name_reported=medicine.brand_name,
            manufacturer_reported=manufacturer.name,
            nsq_reason="Failed dissolution test",
            alert_date=date(2026, 8, 1),
        )
    )
    await db.commit()
    return batch_number


def _bill(*batch_numbers: str) -> dict:
    return {
        "billReference": "INV-2026-0417",
        "lines": [
            {"lineNumber": i, "batchNumber": b, "drugName": "Something", "quantity": 1}
            for i, b in enumerate(batch_numbers, start=1)
        ],
    }


# ---------------------------------------------------------------------------
# The guard
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_bill_check_needs_a_pharmacist(client: AsyncClient):
    """A bill is commercially sensitive and the lookup is not free.

    Hiding the page in React is not the control; this is (§3.2).
    """
    anonymous = await client.post("/pharmacy/bill/check", json=_bill("ANYTHING"))
    assert anonymous.status_code == 401

    await _patient(client)
    as_patient = await client.post("/pharmacy/bill/check", json=_bill("ANYTHING"))
    assert as_patient.status_code == 403


# ---------------------------------------------------------------------------
# The answer
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_recalled_line_is_flagged(client: AsyncClient, db_session: AsyncSession):
    """The whole point: the counter learns before the sale completes."""
    recalled = await _recalled_batch(db_session)
    await _pharmacist(client)

    body = (await client.post("/pharmacy/bill/check", json=_bill(recalled))).json()

    assert body["recalledCount"] == 1
    assert body["lines"][0]["verdict"] == "recalled"
    assert body["lines"][0]["nsqReason"] == "Failed dissolution test"


@pytest.mark.asyncio
async def test_the_three_verdicts_are_counted_separately(
    client: AsyncClient, db_session: AsyncSession
):
    """`no_alert_on_record` is NOT a clearance and is never merged with anything.

    A bill that mixes all three states has to report all three, because "we
    found no alert" and "we could not look this up" are different facts and the
    person at the till is entitled to both (Invariant I2).
    """
    recalled = await _recalled_batch(db_session)
    await _pharmacist(client)

    body = (
        await client.post("/pharmacy/bill/check", json=_bill(recalled, "NOSUCHBATCH99", ""))
    ).json()

    assert body["recalledCount"] == 1
    assert body["noAlertCount"] == 1
    assert body["notInRegistryCount"] == 1
    # No boolean, no "safe", no overall pass/fail field.
    assert "safe" not in body
    assert not any(isinstance(v, bool) for v in body.values())


@pytest.mark.asyncio
async def test_checking_a_bill_writes_nothing(client: AsyncClient, db_session: AsyncSession):
    """A bill check is a question, not a transaction.

    Quietly turning a pharmacy's invoice into their stock list would be both
    surprising and wrong — the sale is their system's to record.
    """
    recalled = await _recalled_batch(db_session)
    await _pharmacist(client)

    before = len((await db_session.execute(select(InventoryItem))).scalars().all())
    await client.post("/pharmacy/bill/check", json=_bill(recalled))
    await db_session.commit()
    after = len((await db_session.execute(select(InventoryItem))).scalars().all())

    assert after == before


@pytest.mark.asyncio
async def test_the_bill_reference_is_echoed_not_interpreted(
    client: AsyncClient, db_session: AsyncSession
):
    """It is the pharmacy's invoice number, returned so the slip can be filed.

    Never used as a key or looked up — it is their reference, not ours.
    """
    recalled = await _recalled_batch(db_session)
    await _pharmacist(client)

    body = (await client.post("/pharmacy/bill/check", json=_bill(recalled))).json()
    assert body["billReference"] == "INV-2026-0417"
    assert body["registryUpdatedAt"] is not None


@pytest.mark.asyncio
async def test_a_bill_is_bounded(client: AsyncClient):
    """A hundred lines is already a large counter transaction.

    The cap also stops this becoming an unmetered bulk-lookup channel (§3.3).
    """
    await _pharmacist(client)

    too_many = {
        "lines": [{"lineNumber": i, "batchNumber": f"B{i}", "quantity": 1} for i in range(1, 202)]
    }
    assert (await client.post("/pharmacy/bill/check", json=too_many)).status_code == 422

    empty = await client.post("/pharmacy/bill/check", json={"lines": []})
    assert empty.status_code == 422
