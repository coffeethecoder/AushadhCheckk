"""Admin endpoint tests — role enforcement and honest reporting (§3.2, I2a)."""

import uuid

import pytest
from httpx import AsyncClient

from app.core.rate_limit import clear_all_limiters

GOOD_PASSWORD = "correct-horse-battery"


@pytest.fixture(autouse=True)
def _reset_limiters():
    clear_all_limiters()
    yield
    clear_all_limiters()


async def _register(client: AsyncClient, prefix: str, role: str = "patient") -> str:
    email = f"{prefix}-{uuid.uuid4().hex[:8]}@example.com"
    payload = {"name": "Person", "email": email, "password": GOOD_PASSWORD, "role": role}
    if role == "pharmacist":
        payload |= {"pharmacyName": "Test Chemist", "drugLicenseNumber": "MH-1"}
    assert (await client.post("/auth/register", json=payload)).status_code == 201
    return email


@pytest.mark.asyncio
async def test_admin_stats_requires_admin(client: AsyncClient, monkeypatch):
    """Patients and pharmacists get 403; only an admin gets through.

    Enforced by a FastAPI dependency, server-side. There is no implicit
    privilege inheritance — a pharmacist is not a junior admin (§3.2).
    """
    client.cookies.clear()
    assert (await client.get("/admin/stats")).status_code == 401, "guest must be 401"

    await _register(client, "patient")
    assert (await client.get("/admin/stats")).status_code == 403

    await _register(client, "pharmacist", role="pharmacist")
    assert (await client.get("/admin/stats")).status_code == 403

    from app.config import settings

    admin_email = f"admin-{uuid.uuid4().hex[:8]}@example.com"
    monkeypatch.setattr(
        type(settings), "admin_emails", property(lambda _: frozenset({admin_email}))
    )
    await client.post(
        "/auth/register",
        json={
            "name": "Admin",
            "email": admin_email,
            "password": GOOD_PASSWORD,
            "role": "patient",
        },
    )
    assert (await client.get("/admin/stats")).status_code == 200


@pytest.mark.asyncio
async def test_admin_stats_reports_nulls_not_invented_numbers(client: AsyncClient, monkeypatch):
    """Unmeasured figures are null, never a plausible stand-in.

    `parseAccuracy` is the one that matters: an admin dashboard is where numbers
    get screenshotted and quoted, and there is no measured CV accuracy yet.
    """
    from app.config import settings

    admin_email = f"admin2-{uuid.uuid4().hex[:8]}@example.com"
    monkeypatch.setattr(
        type(settings), "admin_emails", property(lambda _: frozenset({admin_email}))
    )
    await client.post(
        "/auth/register",
        json={
            "name": "Admin",
            "email": admin_email,
            "password": GOOD_PASSWORD,
            "role": "patient",
        },
    )

    body = (await client.get("/admin/stats")).json()

    # The LAST remaining null, and the one that matters most: an admin
    # dashboard is where figures get screenshotted and quoted, and there is no
    # labelled held-out set behind a CV accuracy number yet.
    assert body["parseAccuracy"] is None, "no measured accuracy exists — must not be a number"

    # What we CAN measure is a real count.
    assert isinstance(body["registrySize"], int)
    assert isinstance(body["alertsPublished"], int)
    # Both of these became measurable once the backward channel and the review
    # queue existed. A real 0 and a null mean different things on this page and
    # must not drift back into each other: 0 is "nothing has been delivered",
    # null is "we do not know".
    assert isinstance(body["alertsDelivered"], int)
    assert isinstance(body["reviewQueueDepth"], int)
    assert set(body["scansByVerdict"]) == {
        "recalled",
        "noAlertOnRecord",
        "notInRegistry",
    }, "no fourth bucket, and no 'safe' bucket (Invariant I2)"
