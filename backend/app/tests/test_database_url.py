"""Connection-URL handling for managed Postgres (Supabase).

Both cases here failed at engine construction before, and neither failed in a
way that named the real cause:

`sslmode=require` is libpq-only. SQLAlchemy forwards unknown query parameters
straight to the driver, so it arrived at `asyncpg.connect()` as an unexpected
keyword and raised a TypeError about asyncpg — not about the URL.

Supabase's transaction pooler on port 6543 does not support prepared
statements, which asyncpg uses by default. That surfaces as intermittent
`prepared statement already exists` errors under concurrency, which a quiet
test run does not reproduce.
"""

from app.config import Settings

SUPABASE_POOLER = (
    "postgresql://postgres.abcdefgh:pw@aws-0-ap-south-1.pooler.supabase.com:6543/postgres"
    "?sslmode=require"
)
SUPABASE_DIRECT = "postgresql://postgres:pw@db.abcdefgh.supabase.co:5432/postgres?sslmode=require"
LOCAL = "postgresql://postgres:pw@localhost:5432/aushadhcheck"


def _settings(url: str) -> Settings:
    return Settings(DATABASE_URL=url, JWT_SECRET="x" * 32)


def test_libpq_only_params_are_lifted_out_of_the_url():
    """asyncpg rejects sslmode as a keyword; it must not survive in the query."""
    s = _settings(SUPABASE_DIRECT)
    assert "sslmode" not in s.async_database_url
    assert s.async_database_url.startswith("postgresql+asyncpg://")
    assert s.database_connect_args["ssl"] == "require"


def test_sslmode_is_passed_through_not_collapsed_to_a_bool():
    """`require` means encrypt WITHOUT verifying — asyncpg's ssl=True means verify-full.

    Collapsing the two made Supabase's pooler fail the handshake with
    CERTIFICATE_VERIFY_FAILED, because its chain is not in the local trust
    store. asyncpg speaks libpq's vocabulary, so the mode is handed over as-is.
    """
    for mode in ("require", "verify-ca", "verify-full", "prefer", "allow"):
        args = _settings(f"{LOCAL}?sslmode={mode}").database_connect_args
        assert args["ssl"] == mode, f"{mode} was rewritten to {args['ssl']!r}"


def test_an_unknown_sslmode_is_dropped_rather_than_forwarded():
    """A typo must not reach asyncpg as an unrecognised ssl value."""
    assert "ssl" not in _settings(f"{LOCAL}?sslmode=banana").database_connect_args


def test_pooler_disables_the_statement_cache():
    """Port 6543 is Supabase's transaction pooler — no prepared statements."""
    args = _settings(SUPABASE_POOLER).database_connect_args
    assert args["statement_cache_size"] == 0
    assert args["prepared_statement_cache_size"] == 0


def test_direct_connection_keeps_the_statement_cache():
    """Port 5432 is a real session; disabling the cache there costs performance."""
    args = _settings(SUPABASE_DIRECT).database_connect_args
    assert "statement_cache_size" not in args


def test_local_url_is_untouched_and_needs_no_ssl():
    """The local development path must not change (§3.9 applies to remote)."""
    s = _settings(LOCAL)
    assert s.async_database_url == "postgresql+asyncpg://postgres:pw@localhost:5432/aushadhcheck"
    assert s.database_connect_args == {}


def test_heroku_style_scheme_is_normalised():
    """`postgres://` is still handed out by some providers and by older docs."""
    s = _settings("postgres://u:p@host:5432/db")
    assert s.async_database_url.startswith("postgresql+asyncpg://")


def test_sslmode_disable_is_honoured_not_ignored():
    """Silently upgrading to TLS would hide a misconfigured host."""
    assert _settings(LOCAL + "?sslmode=disable").database_connect_args["ssl"] == "disable"


def test_unrelated_query_params_survive():
    """Only libpq-only keys are stripped; real driver options must pass through."""
    s = _settings(LOCAL + "?sslmode=require&application_name=aushadhcheck")
    assert "application_name=aushadhcheck" in s.async_database_url
    assert "sslmode" not in s.async_database_url


# ---------------------------------------------------------------------------
# Cross-site cookies. The frontend on Vercel and the API on a container host
# are different sites, so the session cookie policy has to change with them.
# ---------------------------------------------------------------------------


def test_samesite_none_requires_secure():
    """Browsers discard SameSite=None without Secure — fail at startup instead."""
    import pytest

    s = Settings(
        DATABASE_URL=LOCAL,
        JWT_SECRET="x" * 32,
        APP_ENV="development",
        COOKIE_SAMESITE="none",
        COOKIE_SECURE=False,
    )
    with pytest.raises(ValueError, match="requires Secure"):
        _ = s.cookie_samesite


def test_samesite_none_is_allowed_with_secure():
    """The cross-site deployment combination must actually be reachable."""
    s = Settings(
        DATABASE_URL=LOCAL,
        JWT_SECRET="x" * 32,
        APP_ENV="production",
        COOKIE_SAMESITE="none",
    )
    assert s.cookie_samesite == "none"
    assert s.cookies_secure is True


def test_unknown_samesite_is_rejected():
    """A typo here would otherwise reach Set-Cookie and be dropped silently."""
    import pytest

    s = Settings(DATABASE_URL=LOCAL, JWT_SECRET="x" * 32, COOKIE_SAMESITE="Strictly")
    with pytest.raises(ValueError, match="must be"):
        _ = s.cookie_samesite


def test_local_default_is_unchanged():
    """Development over http://localhost must keep working exactly as before."""
    s = Settings(DATABASE_URL=LOCAL, JWT_SECRET="x" * 32, APP_ENV="development")
    assert s.cookie_samesite == "strict"
    assert s.cookies_secure is False
