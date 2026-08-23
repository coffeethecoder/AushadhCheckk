"""Authentication tests (CLAUDE.md §3.1, §3.2)."""

import uuid

import pytest
from httpx import AsyncClient

from app.core.rate_limit import login_account_limiter, login_ip_limiter
from app.core.security import (
    hash_password,
    password_problem,
    verify_password,
    verify_password_constant_time,
)
from app.services.auth_service import AuthService

GOOD_PASSWORD = "correct-horse-battery"


@pytest.fixture(autouse=True)
def _reset_limiters():
    """The limiters are process-global, so one test's failures would otherwise
    spend the next test's budget."""
    login_account_limiter._events.clear()
    login_ip_limiter._events.clear()
    yield
    login_account_limiter._events.clear()
    login_ip_limiter._events.clear()


def _account(prefix: str) -> dict[str, str]:
    return {
        "name": "Test Person",
        "email": f"{prefix}-{uuid.uuid4().hex[:8]}@example.com",
        "password": GOOD_PASSWORD,
        "role": "patient",
    }


# --------------------------------------------------------------------------
# Password handling
# --------------------------------------------------------------------------


def test_password_is_hashed_with_argon2id_and_salted():
    """Never MD5, SHA-1 or an unsalted digest (§3.1)."""
    digest = hash_password(GOOD_PASSWORD)
    assert digest.startswith("$argon2id$")
    assert GOOD_PASSWORD not in digest
    # Same password, different salt each time.
    assert digest != hash_password(GOOD_PASSWORD)
    assert verify_password(GOOD_PASSWORD, digest)
    assert not verify_password("not-the-password", digest)


def test_password_policy_is_length_and_commonness_not_composition():
    """Minimum 12, common-password check, no arbitrary symbol rules (§3.1)."""
    assert password_problem("short") is not None
    assert password_problem("password123") is not None
    assert password_problem(GOOD_PASSWORD) is None
    # The password must not simply contain the account's own identifiers.
    assert password_problem("rohanverma12345", email="rohanverma@example.com") is not None


def test_absent_account_still_costs_a_verification():
    """A missing account must not answer faster than a wrong password.

    Otherwise response time is an enumeration oracle and the generic error
    message buys nothing.
    """
    assert verify_password_constant_time(GOOD_PASSWORD, None) is False


# --------------------------------------------------------------------------
# Registration and role assignment
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_register_creates_session_and_never_returns_the_hash(client: AsyncClient):
    """A successful registration signs the user in via httpOnly cookies."""
    response = await client.post("/auth/register", json=_account("reg"))
    assert response.status_code == 201

    body = response.json()
    assert body["role"] == "patient"
    assert "password" not in body
    assert "passwordHash" not in body

    # httpOnly so XSS cannot read it; never localStorage (§3.1).
    for name in ("ac_access", "ac_refresh"):
        cookie = next(c for c in response.cookies.jar if c.name == name)
        assert cookie.has_nonstandard_attr("HttpOnly")


@pytest.mark.asyncio
async def test_register_refuses_a_client_supplied_admin_role(client: AsyncClient):
    """Reject the whole request rather than silently downgrading (§3.2).

    A silent downgrade lets the client believe it succeeded.
    """
    payload = _account("admin-claim") | {"role": "admin"}
    assert (await client.post("/auth/register", json=payload)).status_code == 422


@pytest.mark.asyncio
async def test_admin_comes_from_the_server_side_allowlist(client: AsyncClient, monkeypatch):
    """Admin is granted by ADMIN_EMAILS, never by the request body."""
    from app.config import settings

    email = f"boss-{uuid.uuid4().hex[:8]}@aushadhcheck.com"
    monkeypatch.setattr(type(settings), "admin_emails", property(lambda _: frozenset({email})))

    payload = _account("promoted") | {"email": email, "role": "patient"}
    response = await client.post("/auth/register", json=payload)
    assert response.status_code == 201
    # Asked for patient, got admin — decided server-side.
    assert response.json()["role"] == "admin"


@pytest.mark.asyncio
async def test_pharmacist_requires_business_details(client: AsyncClient):
    """A pharmacist account without its licence is not usable."""
    bad = _account("ph") | {"role": "pharmacist"}
    assert (await client.post("/auth/register", json=bad)).status_code == 422

    good = _account("ph2") | {
        "role": "pharmacist",
        "pharmacyName": "Verma Medicals",
        "drugLicenseNumber": "MH-20B-12345",
        "pharmacyAddress": "12 Station Road, Pune",
    }
    response = await client.post("/auth/register", json=good)
    assert response.status_code == 201
    assert response.json()["pharmacy"]["licenseNumber"] == "MH-20B-12345"


# --------------------------------------------------------------------------
# Login
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_login_failure_is_identical_for_unknown_and_wrong_password(client: AsyncClient):
    """Never reveal whether the account exists (§3.1)."""
    account = _account("enum")
    await client.post("/auth/register", json=account)

    unknown = await client.post(
        "/auth/login", json={"email": "nobody@example.com", "password": GOOD_PASSWORD}
    )
    wrong = await client.post(
        "/auth/login", json={"email": account["email"], "password": "wrong-password-here"}
    )

    assert unknown.status_code == wrong.status_code == 401
    assert unknown.json()["detail"] == wrong.json()["detail"] == "Invalid email or password"


@pytest.mark.asyncio
async def test_login_is_rate_limited_per_account(client: AsyncClient):
    """5 attempts per account per window, then 429 (§3.1)."""
    account = _account("throttle")
    await client.post("/auth/register", json=account)

    creds = {"email": account["email"], "password": "wrong-password-here"}
    for _ in range(5):
        assert (await client.post("/auth/login", json=creds)).status_code == 401

    limited = await client.post("/auth/login", json=creds)
    assert limited.status_code == 429
    assert "Retry-After" in limited.headers


@pytest.mark.asyncio
async def test_successful_login_clears_the_account_budget(client: AsyncClient):
    """A user who mistyped twice should not still be carrying those attempts."""
    account = _account("forgiven")
    await client.post("/auth/register", json=account)

    for _ in range(3):
        await client.post(
            "/auth/login", json={"email": account["email"], "password": "wrong-password-here"}
        )

    ok = await client.post(
        "/auth/login", json={"email": account["email"], "password": GOOD_PASSWORD}
    )
    assert ok.status_code == 200
    assert not login_account_limiter.is_limited(account["email"].lower())


# --------------------------------------------------------------------------
# Sessions
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_me_is_401_for_a_guest_not_404(client: AsyncClient):
    """401 is the documented guest answer; the frontend renders the public
    landing page from it (api-contract.md)."""
    client.cookies.clear()
    assert (await client.get("/auth/me")).status_code == 401


@pytest.mark.asyncio
async def test_refresh_rotates_and_reuse_revokes_the_family(client: AsyncClient, db_session):
    """Rotation on every use; replaying a spent token kills the whole family.

    We cannot tell the thief from the victim, so both sessions end (§3.1).
    """
    account = _account("rotate")
    await client.post("/auth/register", json=account)
    stolen = client.cookies.get("ac_refresh")

    first = await client.post("/auth/refresh")
    assert first.status_code == 200
    rotated = client.cookies.get("ac_refresh")
    assert rotated != stolen, "refresh token was not rotated"

    # Replay the spent token.
    replay = await client.post("/auth/refresh", cookies={"ac_refresh": stolen})
    assert replay.status_code == 401

    # The legitimate token must now be dead too.
    assert (await client.post("/auth/refresh", cookies={"ac_refresh": rotated})).status_code == 401


@pytest.mark.asyncio
async def test_logout_revokes_server_side(client: AsyncClient):
    """Clearing the cookie alone is not logout (§3.1)."""
    account = _account("logout")
    await client.post("/auth/register", json=account)
    token = client.cookies.get("ac_refresh")

    assert (await client.post("/auth/logout")).status_code == 204
    # The token is dead even though we still hold it.
    assert (await client.post("/auth/refresh", cookies={"ac_refresh": token})).status_code == 401


@pytest.mark.asyncio
async def test_profile_patch_cannot_change_role_or_email(client: AsyncClient, db_session):
    """Role changes happen only through an admin action (§3.2)."""
    account = _account("patch")
    created = (await client.post("/auth/register", json=account)).json()

    response = await client.patch(
        "/auth/me",
        json={"name": "Renamed", "language": "hi", "role": "admin", "email": "new@example.com"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "Renamed"
    assert body["language"] == "hi"
    # The injected fields were ignored, not honoured.
    assert body["role"] == created["role"] == "patient"
    assert body["email"] == account["email"]


@pytest.mark.asyncio
async def test_change_password_ends_every_session(client: AsyncClient):
    """A password change is the response to a suspected compromise."""
    account = _account("pwchange")
    await client.post("/auth/register", json=account)
    token = client.cookies.get("ac_refresh")

    response = await client.post(
        "/auth/change-password",
        json={"currentPassword": GOOD_PASSWORD, "newPassword": "another-valid-passphrase"},
    )
    assert response.status_code == 204
    assert (await client.post("/auth/refresh", cookies={"ac_refresh": token})).status_code == 401


@pytest.mark.asyncio
async def test_change_password_requires_the_current_one(client: AsyncClient):
    """Otherwise a hijacked session could lock the real owner out silently."""
    await client.post("/auth/register", json=_account("pwguard"))
    response = await client.post(
        "/auth/change-password",
        json={"currentPassword": "not-the-real-one", "newPassword": "another-valid-passphrase"},
    )
    assert response.status_code == 401


# --------------------------------------------------------------------------
# Role resolution
# --------------------------------------------------------------------------


def test_resolve_role_never_trusts_the_request(monkeypatch):
    """A domain rule would be self-assignable; the allowlist is exact."""
    from app.config import settings
    from app.models.user import UserRole

    monkeypatch.setattr(
        type(settings),
        "admin_emails",
        property(lambda _: frozenset({"real.admin@aushadhcheck.com"})),
    )

    assert AuthService.resolve_role("real.admin@aushadhcheck.com", "patient") is UserRole.ADMIN
    # Same domain, not on the list — the exact-match rule is what closes the hole.
    assert AuthService.resolve_role("attacker@aushadhcheck.com", "patient") is UserRole.PATIENT
    assert AuthService.resolve_role("someone@example.com", "pharmacist") is UserRole.PHARMACIST
