"""Pytest fixtures for async database testing.

The suite runs against a SEPARATE database and refuses to start otherwise.

It used to build its engine straight from `settings.async_database_url` — the
development database — and the tests commit, so every run left accounts and
registry rows behind. That inflated the registry counters the landing page
quotes and, had DATABASE_URL ever pointed at something real, would have written
there (CLAUDE.md §3.8: the dev database never holds real user data).
"""

import os
import re
from collections.abc import AsyncGenerator

import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.config import settings

# Import every model module so `Base.metadata` is fully populated before
# create_all — a model that is never imported is silently not created.
from app.models import (  # noqa: F401
    batch,
    cdsco_alert,
    inventory,
    manufacturer,
    medicine,
    monitoring,
    report,
    review,
    source,
    user,
    verification_log,
)
from app.models.base import Base


def _test_database_url() -> str:
    """Resolve the test database URL, and refuse anything that is not one.

    Precedence: TEST_DATABASE_URL, else the configured database name with a
    `_test` suffix. The suffix check is a guard rail, not decoration — without
    it a stray environment variable silently points the suite at real data.
    """
    explicit = os.getenv("TEST_DATABASE_URL")
    url = explicit or re.sub(
        r"/([^/?]+)(\?|$)", r"/\1_test\2", settings.async_database_url, count=1
    )

    db_name = url.rsplit("/", 1)[-1].split("?")[0]
    if not db_name.endswith("_test"):
        raise RuntimeError(
            f"Refusing to run tests against database {db_name!r}: the name must end in '_test'.\n"
            "The suite commits, so pointing it at a development or production "
            "database would write test accounts and registry rows into real data.\n"
            "Set TEST_DATABASE_URL, or create the *_test database."
        )
    return url


TEST_DATABASE_URL = _test_database_url()


@pytest_asyncio.fixture(scope="session")
async def _schema() -> AsyncGenerator[None, None]:
    """Build the schema once per run, and tear it down at the end.

    `create_all` is used deliberately here — CLAUDE.md §3.10 bans it *outside*
    tests. Schema changes still ship as Alembic migrations; this only mirrors
    them for an ephemeral database.
    """
    engine = create_async_engine(TEST_DATABASE_URL, poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    await engine.dispose()

    yield

    engine = create_async_engine(TEST_DATABASE_URL, poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest_asyncio.fixture(autouse=True)
async def _isolate_shared_state() -> AsyncGenerator[None, None]:
    """Clear Redis-backed limiter budgets and cached aggregations per test.

    A no-op when REDIS_URL is empty, which is the default. It matters when the
    suite is run against a real Redis: that state is process-independent by
    design, so without this it leaks across tests and the failures look like
    unrelated 429s and stale counts.
    """
    from app.core.cache import cache
    from app.core.rate_limit import clear_all_limiters_async

    cache.reset()
    await clear_all_limiters_async()
    yield
    await clear_all_limiters_async()
    await cache.close()


@pytest_asyncio.fixture
async def db_session(_schema: None) -> AsyncGenerator[AsyncSession, None]:
    """Yield a fresh async database session with NullPool for test isolation."""
    test_engine = create_async_engine(TEST_DATABASE_URL, poolclass=NullPool)
    test_session_maker = async_sessionmaker(
        bind=test_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autocommit=False,
        autoflush=False,
    )
    async with test_session_maker() as session:
        yield session
        await session.rollback()

    await test_engine.dispose()


@pytest_asyncio.fixture
async def client(db_session: AsyncSession) -> AsyncGenerator:
    """Yield an httpx AsyncClient bound to the FastAPI app with test db override."""
    from httpx import ASGITransport, AsyncClient

    from app.db import get_db
    from app.main import app

    async def _get_test_db():
        yield db_session

    previous = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = _get_test_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac

    # Restore rather than clear: clearing would drop overrides this fixture did
    # not install.
    if previous is None:
        app.dependency_overrides.pop(get_db, None)
    else:
        app.dependency_overrides[get_db] = previous
