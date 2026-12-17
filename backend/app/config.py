"""Application configuration using Pydantic Settings."""

from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import computed_field
from pydantic_settings import BaseSettings, SettingsConfigDict

# libpq query parameters that asyncpg does not accept as connect() kwargs.
# Managed Postgres providers (Supabase, Neon, Heroku) hand out libpq URLs that
# carry these; SQLAlchemy forwards unknown query params straight to the driver,
# so leaving them in fails at engine construction with an unexpected-keyword
# TypeError rather than anything that names the real problem.
_LIBPQ_ONLY_PARAMS = frozenset(
    {"sslmode", "channel_binding", "gssencmode", "target_session_attrs", "connect_timeout"}
)

# asyncpg understands libpq's sslmode vocabulary directly, so the value is
# passed straight through rather than reduced to a boolean.
#
# That distinction matters. libpq's `require` means "encrypt, but do not verify
# the certificate"; asyncpg's `ssl=True` means verify-full. Collapsing one to
# the other made every managed provider whose chain is not in the local trust
# store fail the handshake with CERTIFICATE_VERIFY_FAILED — Supabase's pooler
# among them. Honour what the URL actually asked for.
_SSL_MODES = frozenset({"disable", "allow", "prefer", "require", "verify-ca", "verify-full"})

# Anchored to this file, not the working directory: the backend is started from
# the repo root (uvicorn --app-dir backend), from backend/ (setup.sh), and from
# scripts/. Relative paths silently resolve to a different .env in each case,
# which shows up as a confusing "could not connect to PostgreSQL" instead of a
# config error.
_BACKEND_DIR = Path(__file__).resolve().parents[1]
_REPO_ROOT = _BACKEND_DIR.parent


class Settings(BaseSettings):
    """Central application settings loaded strictly from environment and .env files."""

    model_config = SettingsConfigDict(
        # Later files win in pydantic-settings, so the repo-root .env (shared
        # defaults, Docker hostnames) is listed FIRST and backend/.env second —
        # the per-service file is the more specific one and must be able to
        # override it. With the order reversed, backend/.env was silently
        # ignored even though .env.example and the error below both point at it.
        env_file=(_REPO_ROOT / ".env", _BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # General
    APP_ENV: str = "development"
    LOG_LEVEL: str = "info"
    TIMEZONE: str = "Asia/Kolkata"

    # Server & Services
    BACKEND_HOST: str = "0.0.0.0"  # noqa: S104
    BACKEND_PORT: int = 8000
    # None = on in development, off everywhere else (§3.11). Set true to show the
    # API surface deliberately (the judging demo), then turn it back off.
    ENABLE_API_DOCS: bool | None = None
    CORS_ALLOWED_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"
    ML_SERVICE_URL: str = "http://localhost:8001"

    # PostgreSQL Connection (loaded from environment or .env, no hardcoded usernames)
    POSTGRES_USER: str | None = None
    POSTGRES_PASSWORD: str = ""
    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = 5432
    POSTGRES_DB: str = "aushadhcheck"
    DATABASE_URL: str | None = None

    # Database Pool Settings
    SQL_ECHO: bool = False
    DATABASE_POOL_SIZE: int = 20
    DATABASE_MAX_OVERFLOW: int = 10

    # Auth (CLAUDE.md §3.1). Names match the documented surface in .env.example
    # rather than introducing a parallel set.
    JWT_SECRET: str = ""
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30
    MIN_PASSWORD_LENGTH: int = 12

    # Session cookies (§3.1, §3.7).
    COOKIE_SECURE: bool = False
    COOKIE_SAMESITE: str = "strict"

    # Argon2id parameters. Raise, never lower.
    ARGON2_TIME_COST: int = 3
    ARGON2_MEMORY_COST: int = 65536
    ARGON2_PARALLELISM: int = 4

    # Login throttling (§3.1): per-account and a separate per-IP budget.
    # Header carrying the real client address for per-IP limits. Cloudflare
    # (in front of Render) sets CF-Connecting-IP. Set "" when not behind
    # Cloudflare, so the socket peer is used. Never X-Forwarded-For: spoofable.
    CLIENT_IP_HEADER: str = "cf-connecting-ip"
    RATE_LIMIT_LOGIN_PER_ACCOUNT: int = 5
    RATE_LIMIT_LOGIN_PER_IP: int = 20
    RATE_LIMIT_LOGIN_WINDOW_MINUTES: int = 15

    # Password reset (§3.1). Short-lived and single-use.
    PASSWORD_RESET_TOKEN_EXPIRE_MINUTES: int = 15
    # Reset requests are throttled too: without a limit, the endpoint is a free
    # way to send mail to any address on our behalf.
    RATE_LIMIT_RESET_PER_ACCOUNT: int = 3
    RATE_LIMIT_RESET_WINDOW_MINUTES: int = 60

    # Where the reset link points. The frontend route is /reset-password/:token.
    FRONTEND_BASE_URL: str = "http://localhost:5173"

    # Image upload (§3.4). Enforced here AND at the reverse proxy.
    UPLOAD_MAX_BYTES: int = 10 * 1024 * 1024
    UPLOAD_MAX_IMAGE_PIXELS: int = 40_000_000
    UPLOAD_MAX_DIMENSION: int = 8000
    RATE_LIMIT_UPLOAD_PER_USER_PER_HOUR: int = 30
    RATE_LIMIT_UPLOAD_PER_IP_PER_HOUR: int = 60

    # Redis. EMPTY MEANS DISABLED, which is the local-development default:
    # the app must run with nothing but Postgres. When set, it backs the rate
    # limiters (so budgets stop multiplying per worker) and caches the State B
    # aggregations. Losing Redis at runtime degrades both rather than failing —
    # see app/core/cache.py.
    REDIS_URL: str = ""
    REDIS_TIMEOUT_SECONDS: float = 0.25
    # Aggregations change only on ingest, so the key carries the ingest stamp
    # and this TTL is only a backstop against unbounded growth.
    CACHE_TTL_SECONDS: int = 6 * 60 * 60

    # ml-service. The timeout is a hard cap so a crafted image cannot pin a
    # worker indefinitely (§3.4).
    ML_SERVICE_URL: str = "http://localhost:8001"
    # OCR model inference can exceed 20 seconds on the first photo while the
    # local ML process warms its models. Keep a bounded timeout so a request
    # cannot hang indefinitely, but allow normal local inference to finish.
    ML_SERVICE_TIMEOUT_SECONDS: int = 60
    # Shared secret for the ml-service (X-ML-Token). Same value on both services.
    ML_SERVICE_TOKEN: str = ""

    # OpenRouter, for the plain-language explanation of an NSQ reason (P17).
    #
    # EMPTY KEY MEANS DISABLED, and that is the safe default: with no key the
    # explanation is simply absent and every other part of the result screen is
    # unchanged. Nothing here ever reaches the browser — the key is server-side
    # only, and there is no proxy endpoint that forwards arbitrary prompts
    # (CLAUDE.md §3.6).
    OPENROUTER_API_KEY: str = ""
    OPENROUTER_BASE_URL: str = "https://openrouter.ai/api/v1"
    OPENROUTER_MODEL: str = "anthropic/claude-sonnet-4.5"
    # Shared with the ingestion LLM fallback, so these are its limits. The
    # explanation is two sentences and overrides both at the call site — see
    # EXPLAIN_MAX_TOKENS below.
    OPENROUTER_MAX_TOKENS: int = 2048
    OPENROUTER_TIMEOUT_SECONDS: float = 45.0
    # The budget the verification path will wait inline. Deliberately far below
    # the timeout above: a recalled result must stay under the 2s claim, so a
    # slow explanation is dropped rather than allowed to delay the verdict.
    EXPLAIN_INLINE_BUDGET_SECONDS: float = 1.2
    # An explanation is two sentences. Anything longer is a model ignoring
    # instructions, which is exactly when we want to stop paying for tokens.
    EXPLAIN_MAX_TOKENS: int = 220
    # Explanations are cached by (reason, language) and change only when the
    # prompt or model does, so they live far longer than the aggregation cache.
    # Name matches the one already documented in .env.example — a setting the
    # template documents but the code does not read is worse than no setting.
    EXPLANATION_CACHE_TTL_SECONDS: int = 7 * 24 * 60 * 60

    # Outbound email. Empty SMTP_HOST means "log instead of send", which is the
    # development default — see app/core/mailer.py.
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM_EMAIL: str = "alerts@example.invalid"
    SMTP_FROM_NAME: str = "AushadhCheck"
    SMTP_USE_TLS: bool = True

    @computed_field
    @property
    def cookies_secure(self) -> bool:
        """Whether to set the `Secure` cookie flag.

        Honours COOKIE_SECURE, but force-enables it outside development: a
        Secure cookie is dropped over plain HTTP (so localhost would break), yet
        shipping without it anywhere real is exactly the mistake §3.7 forbids.
        Explicitly setting COOKIE_SECURE=false in production cannot silently win.
        """
        if self.APP_ENV.lower() in {"development", "dev", "test", "local"}:
            return self.COOKIE_SECURE
        return True

    @computed_field
    @property
    def api_docs_enabled(self) -> bool:
        """/docs, /redoc and /openapi.json: on in dev, off in production unless asked."""
        if self.ENABLE_API_DOCS is not None:
            return self.ENABLE_API_DOCS
        return self.APP_ENV.lower() in {"development", "dev", "test", "local"}

    @computed_field
    @property
    def cookie_samesite(self) -> str:
        """Validated SameSite policy, failing loudly on a combination browsers drop.

        `SameSite=None` is required when the frontend and the API are on
        different sites — Vercel plus a container host, for instance. Strict
        cookies are simply not attached to those requests, so login appears to
        succeed and every call after it is a 401. That is the failure this
        setting exists to allow fixing.

        But a browser rejects `SameSite=None` outright unless `Secure` is also
        set, which turns one silent auth failure into another. Raising here
        means the misconfiguration is a startup error naming both settings,
        rather than something diagnosed through a browser's cookie inspector.
        """
        value = self.COOKIE_SAMESITE.strip().lower()
        if value not in {"strict", "lax", "none"}:
            raise ValueError(
                f"COOKIE_SAMESITE must be 'strict', 'lax' or 'none' (got {self.COOKIE_SAMESITE!r})."
            )
        if value == "none" and not self.cookies_secure:
            raise ValueError(
                "COOKIE_SAMESITE=none requires Secure cookies, and browsers silently "
                "discard the cookie otherwise.\n"
                "Set COOKIE_SECURE=true and serve the API over HTTPS. "
                "For local development over http://localhost, keep COOKIE_SAMESITE=strict "
                "and run the frontend on the same origin via the Vite proxy."
            )
        return value

    @computed_field
    @property
    def cors_origins_list(self) -> list[str]:
        """Parse comma-separated CORS allowed origins.

        With `allow_credentials=True` the wildcard is invalid (§3.7), so a
        cross-site deployment must name its frontend origin exactly — scheme
        and host, no trailing slash, e.g. https://aushadhcheck.vercel.app
        """
        return [origin.strip() for origin in self.CORS_ALLOWED_ORIGINS.split(",") if origin.strip()]

    @computed_field
    @property
    def async_database_url(self) -> str:
        """Connection URL for asyncpg, with libpq-only parameters removed."""
        return self._database_url_and_args[0]

    @property
    def database_connect_args(self) -> dict[str, Any]:
        """Driver kwargs for create_async_engine(connect_args=...)."""
        return self._database_url_and_args[1]

    @property
    def _database_url_and_args(self) -> tuple[str, dict[str, Any]]:
        """Split the configured URL into an asyncpg URL and driver connect args.

        Two things happen here, both needed by managed Postgres:

        `sslmode` and friends are libpq-only. They are lifted out of the query
        string and translated, because asyncpg rejects them as keyword
        arguments and the resulting TypeError names the driver, not the URL.

        Supabase's transaction-mode pooler (port 6543) does not support
        prepared statements, which asyncpg uses by default. Left alone that
        surfaces as intermittent `prepared statement already exists` errors
        under concurrency — the kind that pass a quiet test run and fail in
        front of an audience. Disabling the statement cache is the documented
        fix, and costs nothing at our query volume.
        """
        url = self._raw_database_url()
        parsed = urlsplit(url)

        kept: list[tuple[str, str]] = []
        connect_args: dict[str, Any] = {}
        for key, value in parse_qsl(parsed.query, keep_blank_values=True):
            if key == "sslmode":
                mode = value.strip().lower()
                if mode in _SSL_MODES:
                    connect_args["ssl"] = mode
            elif key not in _LIBPQ_ONLY_PARAMS:
                kept.append((key, value))

        host = parsed.hostname or ""
        if parsed.port == 6543 or "pooler.supabase.com" in host:
            connect_args["statement_cache_size"] = 0
            # Also disable the prepared-statement cache SQLAlchemy keeps.
            connect_args.setdefault("prepared_statement_cache_size", 0)

        return urlunsplit(parsed._replace(query=urlencode(kept))), connect_args

    def _raw_database_url(self) -> str:
        """The configured URL with the scheme normalised to asyncpg."""
        if self.DATABASE_URL:
            url = self.DATABASE_URL.strip()
            if url.startswith("postgres://"):
                return url.replace("postgres://", "postgresql+asyncpg://", 1)
            if url.startswith("postgresql://"):
                return url.replace("postgresql://", "postgresql+asyncpg://", 1)
            return url

        if self.POSTGRES_USER:
            user = self.POSTGRES_USER.strip()
            auth = f"{user}:{self.POSTGRES_PASSWORD.strip()}" if self.POSTGRES_PASSWORD else user
            return f"postgresql+asyncpg://{auth}@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"

        raise ValueError(
            "\n[AushadhCheck Database Error] PostgreSQL configuration is missing.\n"
            "Please configure your credentials in backend/.env (copied from backend/.env.example):\n"
            "  POSTGRES_USER=<your_postgres_username>\n"
            "  POSTGRES_PASSWORD=<your_postgres_password>\n"
            "  POSTGRES_HOST=localhost\n"
            "  POSTGRES_PORT=5432\n"
            "  POSTGRES_DB=aushadhcheck\n"
            "Or set the DATABASE_URL environment variable."
        )

    @computed_field
    @property
    def sync_database_url(self) -> str:
        """Construct synchronous PostgreSQL connection URL for Alembic or sync utilities."""
        async_url = self.async_database_url
        if async_url.startswith("postgresql+asyncpg://"):
            return async_url.replace("postgresql+asyncpg://", "postgresql://", 1)
        return async_url


@lru_cache
def get_settings() -> Settings:
    """Cached singleton settings instance."""
    return Settings()


settings = get_settings()
