"""Pharmacist inventory tests (P12-P15, CLAUDE.md §3.2).

Two things are under test.

**Ownership.** This is the largest by-id surface in the codebase — a stock list,
a bulk check and a per-item action all address rows by id. Every test that holds
another pharmacy's id holds a REAL, VALID one; only the owner predicate inside
the query stops it working.

**Invariant I1.** A stocked item's status is a deterministic registry lookup, and
a status is never invented from what a client sends.
"""

import uuid
from datetime import UTC, date, datetime

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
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


async def _pharmacist(client: AsyncClient, prefix: str = "pharma") -> str:
    """Register a pharmacist account, leaving `client` signed in as it."""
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
    email = f"patient-{uuid.uuid4().hex[:8]}@example.com"
    response = await client.post(
        "/auth/register",
        json={"name": "Patient", "email": email, "password": GOOD_PASSWORD, "role": "patient"},
    )
    assert response.status_code == 201
    return email


async def _login(client: AsyncClient, email: str) -> None:
    assert (
        await client.post("/auth/login", json={"email": email, "password": GOOD_PASSWORD})
    ).status_code == 200


async def _recalled_batch(db: AsyncSession) -> tuple[str, str]:
    """Put one genuinely recalled batch in the registry. Returns (batch, maker)."""
    unique = uuid.uuid4().hex[:8].upper()
    batch_number = f"RECALL{unique}"
    maker = f"MEDCURE PHARMA {unique}"

    medicine = Medicine(brand_name=f"Amoxicillin 500mg {unique}")
    manufacturer = Manufacturer(name=maker)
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
            manufacturer_reported=maker,
            nsq_reason="Failed dissolution test",
            alert_date=date(2026, 8, 1),
        )
    )
    await db.commit()
    return batch_number, maker


async def _add(client: AsyncClient, batch: str, *, maker: str = "Generic Pharma", qty: int = 10):
    response = await client.post(
        "/inventory",
        json={
            "drugName": f"Medicine {batch}",
            "batchNumber": batch,
            "manufacturer": maker,
            "quantity": qty,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


# ---------------------------------------------------------------------------
# Authorization
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_patient_cannot_touch_inventory(client: AsyncClient):
    """A patient account is not a pharmacy. 403 on every route."""
    await _patient(client)

    assert (await client.get("/inventory")).status_code == 403
    assert (await client.get("/pharmacy/summary")).status_code == 403
    assert (await client.get("/pharmacy/relevant-alerts")).status_code == 403
    assert (
        await client.post(
            "/inventory",
            json={
                "drugName": "X",
                "batchNumber": "B1",
                "manufacturer": "M",
                "quantity": 1,
            },
        )
    ).status_code == 403


@pytest.mark.asyncio
async def test_inventory_requires_a_session(client: AsyncClient):
    assert (await client.get("/inventory")).status_code == 401


# ---------------------------------------------------------------------------
# Ownership — the id is real and known; only the query predicate stops it.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_one_pharmacy_cannot_see_anothers_stock(client: AsyncClient):
    """A stock list is commercially sensitive before recalls even enter into it."""
    victim = await _pharmacist(client, "victim")
    item = await _add(client, "OWNED-0001")

    await _pharmacist(client, "attacker")

    listing = (await client.get("/inventory")).json()
    assert listing["total"] == 0
    assert listing["results"] == []

    # A real id belonging to the other pharmacy.
    assert (
        await client.patch(f"/inventory/{item['id']}", json={"quantity": 999})
    ).status_code == 404
    assert (await client.delete(f"/inventory/{item['id']}")).status_code == 404

    # Untouched for its owner.
    await _login(client, victim)
    mine = (await client.get("/inventory")).json()
    assert mine["total"] == 1
    assert mine["results"][0]["quantity"] == 10


@pytest.mark.asyncio
async def test_bulk_check_cannot_probe_another_pharmacys_items(client: AsyncClient):
    """A mixed id list must not leak one row while returning another."""
    await _pharmacist(client, "owner")
    theirs = await _add(client, "PROBE-0001")

    await _pharmacist(client, "prober")
    mine = await _add(client, "PROBE-0002")

    response = await client.post("/inventory/check", json={"ids": [mine["id"], theirs["id"]]})
    assert response.status_code == 200
    returned = {row["id"] for row in response.json()}
    assert returned == {mine["id"]}, "ids the caller does not own are simply absent"


@pytest.mark.asyncio
async def test_deleting_an_account_takes_its_stock(client: AsyncClient, db_session: AsyncSession):
    """DPDP erasure covers the pharmacy stock list too."""
    await _pharmacist(client, "closing")
    await _add(client, "CLOSING-0001")

    before = (
        await db_session.execute(
            select(func.count())
            .select_from(InventoryItem)
            .where(InventoryItem.batch_number == "CLOSING-0001")
        )
    ).scalar_one()
    assert before == 1

    assert (
        await client.request("DELETE", "/account", json={"password": GOOD_PASSWORD})
    ).status_code == 204

    db_session.expire_all()
    after = (
        await db_session.execute(
            select(func.count())
            .select_from(InventoryItem)
            .where(InventoryItem.batch_number == "CLOSING-0001")
        )
    ).scalar_one()
    assert after == 0, "stock must go with the account"


# ---------------------------------------------------------------------------
# The check itself (Invariant I1, I2)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_recalled_batch_is_flagged_with_its_reason(
    client: AsyncClient, db_session: AsyncSession
):
    """A stocked batch carrying a published alert is flagged, with a link to it."""
    batch_number, maker = await _recalled_batch(db_session)
    await _pharmacist(client, "flagged")

    item = await _add(client, batch_number, maker=maker)

    assert item["status"] == "flagged"
    assert item["nsqReason"] == "Failed dissolution test"
    assert item["batchId"] is not None, "Invariant I7: the flag links to the registry record"
    assert item["lastCheckedAt"] is not None

    # And that id is the one the public registry endpoint accepts.
    record = await client.get(f"/batches/{item['batchId']}")
    assert record.status_code == 200
    assert record.json()["nsqReason"] == "Failed dissolution test"


@pytest.mark.asyncio
async def test_unmatched_batch_is_not_reported_as_clear(client: AsyncClient):
    """`no_alert_on_record`, never anything that reads as cleared (Invariant I2)."""
    await _pharmacist(client, "unmatched")
    item = await _add(client, f"NOALERT-{uuid.uuid4().hex[:6].upper()}")

    assert item["status"] == "no_alert_on_record"
    assert item["nsqReason"] is None
    assert item["batchId"] is None


@pytest.mark.asyncio
async def test_unsearchable_batch_is_unverified(client: AsyncClient):
    """A batch we could not search is unverified — we know nothing about it."""
    await _pharmacist(client, "junkbatch")
    item = await _add(client, "---")

    assert item["status"] == "unverified"


@pytest.mark.asyncio
async def test_summary_has_no_reassuring_total(client: AsyncClient, db_session: AsyncSession):
    """The dashboard reports flagged and unverified. There is no "clear" count."""
    batch_number, maker = await _recalled_batch(db_session)
    await _pharmacist(client, "summary")
    await _add(client, batch_number, maker=maker)
    await _add(client, f"CLEAN-{uuid.uuid4().hex[:6].upper()}")

    body = (await client.get("/pharmacy/summary")).json()

    assert body["totalItems"] == 2
    assert body["flagged"] == 1
    assert body["lastFullCheckAt"] is not None
    assert not any(key in body for key in ("safe", "clear", "ok", "noAlertOnRecord")), (
        "no field on this screen may total up to a reassuring number (Invariant I2)"
    )


@pytest.mark.asyncio
async def test_relevant_alerts_are_filtered_to_stocked_manufacturers(
    client: AsyncClient, db_session: AsyncSession
):
    """Without the stock filter this is just the public feed."""
    batch_number, maker = await _recalled_batch(db_session)
    await _pharmacist(client, "relevant")

    # Nothing stocked yet — an empty list, not the general feed.
    assert (await client.get("/pharmacy/relevant-alerts")).json() == []

    await _add(client, batch_number, maker=maker)
    alerts = (await client.get("/pharmacy/relevant-alerts")).json()
    assert any(a["manufacturer"] == maker for a in alerts)


# ---------------------------------------------------------------------------
# Bulk (P14)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_bulk_check_writes_nothing(client: AsyncClient, db_session: AsyncSession):
    """Checking a CSV must not silently become the pharmacy's stock list."""
    batch_number, maker = await _recalled_batch(db_session)
    await _pharmacist(client, "bulkcheck")

    response = await client.post(
        "/inventory/bulk-check",
        json={
            "rows": [
                {
                    "rowNumber": 1,
                    "batchNumber": batch_number,
                    "drugName": "Amoxicillin 500mg",
                    "manufacturer": maker,
                    "quantity": 20,
                    "error": None,
                },
                {
                    "rowNumber": 2,
                    "batchNumber": "UNKNOWN-1",
                    "drugName": "Something",
                    "manufacturer": "Other",
                    "quantity": 5,
                    "error": None,
                },
            ]
        },
    )
    assert response.status_code == 200
    rows = response.json()
    assert rows[0]["verdict"] == "recalled"
    assert rows[0]["nsqReason"] == "Failed dissolution test"
    assert rows[1]["verdict"] == "no_alert_on_record"

    assert (await client.get("/inventory")).json()["total"] == 0, "check must not write"


@pytest.mark.asyncio
async def test_bulk_check_does_not_pretend_to_check_unparseable_rows(client: AsyncClient):
    """A row the parser could not read is not a row we can report on."""
    await _pharmacist(client, "badrow")

    rows = (
        await client.post(
            "/inventory/bulk-check",
            json={
                "rows": [
                    {
                        "rowNumber": 1,
                        "batchNumber": "",
                        "drugName": None,
                        "manufacturer": None,
                        "quantity": None,
                        "error": "Missing batch number",
                    }
                ]
            },
        )
    ).json()

    assert rows[0]["verdict"] == "not_in_registry"
    assert rows[0]["batchId"] is None


@pytest.mark.asyncio
async def test_import_rechecks_server_side_and_ignores_client_verdict(
    client: AsyncClient, db_session: AsyncSession
):
    """A client-supplied verdict decides whether a box leaves a shelf. Don't trust it.

    The client here claims a genuinely recalled batch is fine. The server must
    re-check and flag it anyway.
    """
    batch_number, maker = await _recalled_batch(db_session)
    await _pharmacist(client, "liar")

    response = await client.post(
        "/inventory/bulk",
        json={
            "rows": [
                {
                    "rowNumber": 1,
                    "batchNumber": batch_number,
                    "drugName": "Amoxicillin 500mg",
                    "manufacturer": maker,
                    "quantity": 12,
                    # The lie.
                    "verdict": "no_alert_on_record",
                    "batchId": None,
                    "nsqReason": None,
                }
            ]
        },
    )
    assert response.status_code == 200
    assert response.json()["imported"] == 1

    stored = (await client.get("/inventory")).json()["results"][0]
    assert stored["status"] == "flagged", "the server's own lookup decides, not the payload"
    assert stored["nsqReason"] == "Failed dissolution test"


@pytest.mark.asyncio
async def test_reimporting_updates_rather_than_duplicates(client: AsyncClient):
    """Re-importing a CSV is routine; a stock list that doubles is unusable."""
    await _pharmacist(client, "reimport")
    batch = f"REIMPORT-{uuid.uuid4().hex[:6].upper()}"

    await _add(client, batch, qty=10)
    await _add(client, batch, qty=25)

    listing = (await client.get("/inventory")).json()
    assert listing["total"] == 1
    assert listing["results"][0]["quantity"] == 25


# ---------------------------------------------------------------------------
# Actions (P15)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_action_is_recorded_on_the_item(client: AsyncClient, db_session: AsyncSession):
    """What the pharmacist did is recorded. The app never suggests it (I6)."""
    batch_number, maker = await _recalled_batch(db_session)
    await _pharmacist(client, "action")
    item = await _add(client, batch_number, maker=maker)

    response = await client.patch(f"/inventory/{item['id']}", json={"action": "quarantined"})
    assert response.status_code == 200
    assert response.json()["action"] == "quarantined"
    assert response.json()["status"] == "flagged", "an action does not change the finding"


@pytest.mark.asyncio
async def test_correcting_a_batch_number_rechecks_it(client: AsyncClient, db_session: AsyncSession):
    """The batch number is the lookup key, so editing it invalidates the status.

    A stale `flagged` on a corrected number is a false alarm; a stale clear one
    is worse.
    """
    batch_number, maker = await _recalled_batch(db_session)
    await _pharmacist(client, "typo")

    # Typed wrong first, so it looks clean.
    item = await _add(client, f"{batch_number}X", maker=maker)
    assert item["status"] == "no_alert_on_record"

    fixed = await client.patch(f"/inventory/{item['id']}", json={"batchNumber": batch_number})
    assert fixed.status_code == 200
    assert fixed.json()["status"] == "flagged"
    assert fixed.json()["nsqReason"] == "Failed dissolution test"


@pytest.mark.asyncio
async def test_negative_quantity_is_rejected(client: AsyncClient):
    """A negative quantity is a data-entry error, not a stock level."""
    await _pharmacist(client, "negative")

    response = await client.post(
        "/inventory",
        json={
            "drugName": "X",
            "batchNumber": "NEG-1",
            "manufacturer": "M",
            "quantity": -5,
        },
    )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_status_filter_is_allowlisted(client: AsyncClient):
    """An unknown status is a 422 before any SQL is built."""
    await _pharmacist(client, "filter")

    assert (await client.get("/inventory", params={"status": "flagged"})).status_code == 200
    assert (await client.get("/inventory", params={"status": "safe"})).status_code == 422, (
        "there is no 'safe' status, and asking for one is an error"
    )


# ---------------------------------------------------------------------------
# The pharmacist half of the backward channel
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_ingest_flags_stock_already_on_the_shelf(
    client: AsyncClient, db_session: AsyncSession
):
    """A chemist learns their stock was flagged without having to ask.

    This is the pharmacist counterpart to the patient backward channel: stock
    entered before an alert existed is re-checked on every ingest.
    """
    from app.services.ingestion_service import CDSCOIngestionService

    unique = uuid.uuid4().hex[:8].upper()
    batch_number = f"SHELF{unique}"

    await _pharmacist(client, "shelf")
    item = await _add(client, batch_number, maker=f"LATER PHARMA {unique}")
    assert item["status"] == "no_alert_on_record", "nothing published about it yet"

    # CDSCO publishes, and we ingest it.
    stats = await CDSCOIngestionService(db_session).ingest_records(
        records=[
            {
                "s_no": 1,
                "drug_name": f"Amoxicillin 500mg {unique}",
                "batch_no": batch_number,
                "manufacturer": f"LATER PHARMA {unique}",
                "nsq_reason": "Failed dissolution test",
                "alert_date": "2026-08-01",
            }
        ],
        metadata={"document_name": f"NSQ_Shelf_{unique}.pdf"},
        file_hash=uuid.uuid4().hex,
    )
    assert stats.alerts_created == 1
    assert stats.inventory_flagged >= 1, "stock on the shelf must be re-checked"

    updated = (await client.get("/inventory")).json()["results"][0]
    assert updated["status"] == "flagged"
    assert updated["nsqReason"] == "Failed dissolution test"
    assert updated["batchId"] is not None


@pytest.mark.asyncio
async def test_ingest_never_clears_an_existing_flag(client: AsyncClient, db_session: AsyncSession):
    """The sweep only ever flags.

    A published alert is not withdrawn in our data model, so an item losing its
    flag could only mean a matching failure — and silently clearing a flag on
    stock someone is holding is the worst outcome this system can produce.
    """
    from app.repositories.inventory_repo import InventoryRepository

    batch_number, maker = await _recalled_batch(db_session)
    await _pharmacist(client, "keepflag")
    item = await _add(client, batch_number, maker=maker)
    assert item["status"] == "flagged"

    await InventoryRepository(db_session).flag_newly_alerted()
    await db_session.commit()

    still = (await client.get("/inventory")).json()["results"][0]
    assert still["status"] == "flagged"
    assert still["nsqReason"] == "Failed dissolution test"
