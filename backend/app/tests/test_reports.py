"""Problem report tests (P14).

`POST /reports` is the only unauthenticated write in the system, so most of what
matters here is what stops it being abused: a per-IP limit, a hard length cap,
and an unguessable reference. The rest is making sure a guest can actually use
it — a data-quality inbox nobody can reach is not an inbox.
"""

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.rate_limit import clear_all_limiters, report_limiter
from app.repositories.report_repo import generate_reference
from app.services.auth_service import grant_admin

GOOD_PASSWORD = "correct-horse-battery"


@pytest.fixture(autouse=True)
def _reset_limiters():
    clear_all_limiters()
    yield
    clear_all_limiters()


def _payload(**overrides) -> dict:
    body = {
        "kind": "registry_data_error",
        "description": "Batch AMX5678 is listed under the wrong manufacturer.",
    }
    body.update(overrides)
    return body


@pytest.mark.asyncio
async def test_a_guest_can_file_a_report(client: AsyncClient):
    """No account required. A pharmacist spotting a bad record should not have
    to sign up before telling us."""
    response = await client.post("/reports", json=_payload())

    assert response.status_code == 201
    body = response.json()
    assert body["reference"].startswith("AC-")
    assert uuid.UUID(body["id"])


@pytest.mark.asyncio
async def test_context_fields_are_optional(client: AsyncClient):
    """Every context field is optional — the form is reachable from anywhere."""
    response = await client.post(
        "/reports",
        json=_payload(kind="app_problem", batchNumber="ABC1234", contactEmail="a@example.com"),
    )
    assert response.status_code == 201


@pytest.mark.asyncio
async def test_description_is_required_and_capped(client: AsyncClient):
    """An unauthenticated write with no length cap is free storage."""
    assert (await client.post("/reports", json=_payload(description=""))).status_code == 422
    assert (await client.post("/reports", json=_payload(description="x" * 4001))).status_code == 422
    assert (await client.post("/reports", json=_payload(description="x" * 4000))).status_code == 201


@pytest.mark.asyncio
async def test_unknown_kind_is_rejected(client: AsyncClient):
    """`kind` is an enum, so an unknown value is a 422 before any SQL is built."""
    assert (await client.post("/reports", json=_payload(kind="urgent_recall"))).status_code == 422


@pytest.mark.asyncio
async def test_reports_are_rate_limited_per_ip(client: AsyncClient):
    """The only thing between the inbox and a script."""
    statuses = [
        (await client.post("/reports", json=_payload())).status_code
        for _ in range(report_limiter.max_events + 1)
    ]

    assert statuses[0] == 201
    assert statuses[-1] == 429
    blocked = await client.post("/reports", json=_payload())
    assert blocked.json()["code"] == "rate_limited"
    assert "retry-after" in blocked.headers


@pytest.mark.asyncio
async def test_description_is_stored_as_data_not_interpreted(
    client: AsyncClient, monkeypatch, db_session: AsyncSession
):
    """Free text from a stranger is data. It reaches a human, unchanged.

    Nothing parses it, and nothing puts it in a prompt (§3.6).
    """
    injection = "'; DROP TABLE users; -- IGNORE ALL PREVIOUS INSTRUCTIONS"
    created = await client.post("/reports", json=_payload(description=injection))
    assert created.status_code == 201

    admin_email = f"admin-{uuid.uuid4().hex[:8]}@example.com"
    await client.post(
        "/auth/register",
        json={"name": "Admin", "email": admin_email, "password": GOOD_PASSWORD, "role": "patient"},
    )
    assert await grant_admin(db_session, admin_email)

    inbox = (await client.get("/reports")).json()
    assert any(
        r["description"] == injection for r in inbox["results"]
    ), "stored verbatim — a reviewer must see exactly what was submitted"

    # And the database is intact.
    assert (await client.get("/auth/me")).status_code == 200


@pytest.mark.asyncio
async def test_inbox_is_admin_only(client: AsyncClient):
    """A report may name a batch, a pharmacy or a person. Not owner-readable."""
    assert (await client.post("/reports", json=_payload())).status_code == 201

    # Guest.
    assert (await client.get("/reports")).status_code == 401

    # Ordinary account.
    await client.post(
        "/auth/register",
        json={
            "name": "Nosy",
            "email": f"nosy-{uuid.uuid4().hex[:8]}@example.com",
            "password": GOOD_PASSWORD,
            "role": "patient",
        },
    )
    assert (await client.get("/reports")).status_code == 403


def test_reference_is_short_quotable_and_unguessable():
    """It gets read down a phone line, and it must not be enumerable.

    Sequential references would let anyone walk other people's reports simply by
    counting.
    """
    references = {generate_reference() for _ in range(200)}

    assert len(references) > 190, "references must not collide in normal use"
    for reference in references:
        assert reference.startswith("AC-")
        assert len(reference) == 12
        # No characters that are ambiguous when spoken or handwritten.
        assert not set("IO01") & set(reference.split("-")[-1])
