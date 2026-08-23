"""Password hashing, JWT issuance and token helpers (CLAUDE.md §3.1)."""

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from app.config import settings

# Argon2id is argon2-cffi's default type. Never MD5, SHA-1, or an unsalted hash.
# Cost parameters come from config so they can be raised without a code change.
_hasher = PasswordHasher(
    time_cost=settings.ARGON2_TIME_COST,
    memory_cost=settings.ARGON2_MEMORY_COST,
    parallelism=settings.ARGON2_PARALLELISM,
)

# A short, high-signal list of the passwords that actually get tried first.
# Not a substitute for a full corpus (§3.1 asks for a common-password check);
# swap in a real list before production.
COMMON_PASSWORDS = frozenset(
    {
        "password",
        "password1",
        "password123",
        "passw0rd",
        "123456789012",
        "qwertyuiop",
        "qwerty123456",
        "letmein12345",
        "administrator",
        "welcome12345",
        "iloveyou1234",
        "aushadhcheck",
        "changemenow1",
    }
)


def hash_password(password: str) -> str:
    """Hash a password with Argon2id."""
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Check a password against its stored digest. Never raises on mismatch."""
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError, ValueError):
        return False


@lru_cache(maxsize=1)
def _dummy_hash() -> str:
    """An Argon2 digest of a random value, computed once.

    Verified against when no account matches, so a failed login costs the same
    whether or not the address exists.
    """
    return _hasher.hash(secrets.token_urlsafe(32))


def verify_password_constant_time(password: str, password_hash: str | None) -> bool:
    """Verify a password, spending the same work when the account is absent.

    A generic "invalid email or password" message is undone if a missing account
    answers in 5ms and a real one in 30ms — the clock becomes the enumeration
    oracle that §3.1's wording was meant to close. When `password_hash` is None
    we still run a full Argon2 verification against a throwaway digest and
    discard the result.
    """
    if password_hash is None:
        verify_password(password, _dummy_hash())
        return False
    return verify_password(password, password_hash)


def needs_rehash(password_hash: str) -> bool:
    """True when the digest predates the current Argon2 parameters."""
    try:
        return _hasher.check_needs_rehash(password_hash)
    except (InvalidHashError, ValueError):
        return False


def password_problem(password: str, *, email: str = "", name: str = "") -> str | None:
    """Return a human-readable reason the password is unacceptable, or None.

    Length and a common-password check only — no arbitrary composition rules
    (§3.1); forcing a symbol produces `Password1!`, not a stronger secret.
    """
    minimum = settings.MIN_PASSWORD_LENGTH
    if len(password) < minimum:
        return f"Password must be at least {minimum} characters."
    if password.lower() in COMMON_PASSWORDS:
        return "That password is too common. Choose something less predictable."
    local_part = email.split("@")[0].strip().lower()
    if local_part and len(local_part) >= 4 and local_part in password.lower():
        return "Password must not contain your email address."
    if name and len(name.strip()) >= 4 and name.strip().lower() in password.lower():
        return "Password must not contain your name."
    return None


def _secret() -> str:
    """The signing key, refused if it is missing or obviously a placeholder."""
    secret = settings.JWT_SECRET
    if not secret or len(secret) < 32:
        raise RuntimeError(
            "JWT_SECRET must be set to at least 32 bytes of random data.\n"
            "Generate one and write it into .env with:\n"
            "  python3 -c \"import secrets,pathlib,re; p=pathlib.Path('.env'); "
            "p.write_text(re.sub(r'^JWT_SECRET=.*$','JWT_SECRET='+secrets.token_urlsafe(48),"
            'p.read_text(),flags=re.M))"'
        )
    if secret.startswith("replace-me"):
        raise RuntimeError(
            "JWT_SECRET is still the placeholder from .env.example.\n"
            "Every sign-in will fail with a 500 until it is replaced. Generate one with:\n"
            "  python3 -c \"import secrets,pathlib,re; p=pathlib.Path('.env'); "
            "p.write_text(re.sub(r'^JWT_SECRET=.*$','JWT_SECRET='+secrets.token_urlsafe(48),"
            'p.read_text(),flags=re.M))"'
        )
    return secret


def assert_signing_key_usable() -> None:
    """Raise at startup if the signing key is unusable.

    Called from the app lifespan so a placeholder secret is a loud boot-time
    error rather than a 500 on whoever first tries to register.
    """
    _secret()


def create_access_token(user_id: uuid.UUID, role: str) -> str:
    """Issue a short-lived access token.

    15 minutes by default: the window in which a leaked token is useful (§3.1).
    """
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "role": role,
        "iat": now,
        "exp": now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES),
        "typ": "access",
    }
    return jwt.encode(payload, _secret(), algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> dict[str, Any] | None:
    """Verify and decode an access token. Returns None on any failure.

    Signature, expiry and token type are all checked. A refresh token presented
    as an access token is rejected by the `typ` claim.
    """
    try:
        payload: dict[str, Any] = jwt.decode(token, _secret(), algorithms=[settings.JWT_ALGORITHM])
    except jwt.PyJWTError:
        return None
    if payload.get("typ") != "access":
        return None
    return payload


def generate_refresh_token() -> str:
    """A cryptographically random opaque refresh token."""
    return secrets.token_urlsafe(48)


def hash_refresh_token(token: str) -> str:
    """Hash a refresh token for storage.

    SHA-256 rather than Argon2: this is a 48-byte random value with no guessable
    structure, so slow hashing buys nothing, and refresh happens often enough
    that the cost would be felt. Storing the hash means a database leak does not
    yield usable sessions.
    """
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def refresh_expiry() -> datetime:
    """Absolute expiry for a newly issued refresh token."""
    return datetime.now(UTC) + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)


def generate_reset_token() -> str:
    """A cryptographically random password-reset token (§3.1).

    `secrets.token_urlsafe`, not `random` — this value is the sole credential
    for taking over an account until it expires, so a predictable generator
    would be a full account-takeover primitive.
    """
    return secrets.token_urlsafe(32)


def hash_reset_token(token: str) -> str:
    """Hash a reset token for storage.

    Same reasoning as refresh tokens: SHA-256 is right for a high-entropy random
    value, and storing only the digest means a database leak yields no usable
    reset links.
    """
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def reset_expiry() -> datetime:
    """Absolute expiry for a reset token — 15 minutes by default (§3.1)."""
    return datetime.now(UTC) + timedelta(minutes=settings.PASSWORD_RESET_TOKEN_EXPIRE_MINUTES)
