"""Diagnose a database connection, and say which part is wrong.

    .venv/bin/python scripts/check_db.py

Reads DATABASE_URL from the environment (or backend/.env). Prints the host it
resolved, the driver arguments derived from the URL, and — when the connection
fails — the actual exception rather than a bare False.

`app.db.check_db_connection()` returns False for every failure, which is right
for a startup probe and useless for working out why. This separates the cases:
a wrong password, a project that is still provisioning, a host that does not
resolve, and a network path that is blocked all look identical otherwise.

Never prints the password.
"""

from __future__ import annotations

import asyncio
import sys
import urllib.parse as urlparse
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import asyncpg

from app.config import settings

TIMEOUT_SECONDS = 15

# Literal queries, not an interpolated table name. A table identifier cannot be
# passed as a bound parameter, so the only safe form is one written out in full
# (CLAUDE.md §3.3). These are the five tables the registry copy populates.
REGISTRY_COUNTS: dict[str, str] = {
    "batches": "select count(*) from public.batches",
    "cdsco_alerts": "select count(*) from public.cdsco_alerts",
    "manufacturers": "select count(*) from public.manufacturers",
    "medicines": "select count(*) from public.medicines",
    "sources": "select count(*) from public.sources",
}


def _describe(url: str) -> tuple[str, int | None, str, str]:
    parsed = urlparse.urlparse(url)
    return (
        parsed.hostname or "?",
        parsed.port,
        parsed.username or "?",
        (parsed.path or "/").lstrip("/") or "?",
    )


def _diagnose(exc: Exception) -> str:
    """Map the failure to the thing to actually go and change."""
    name = type(exc).__name__
    text = str(exc).lower()

    if isinstance(exc, asyncpg.InvalidPasswordError) or "password authentication failed" in text:
        return (
            "The password is wrong.\n"
            "  Reset it in Supabase (Database Settings -> Reset password), then re-run\n"
            "  the export with the new value. Percent-encode @ : / ? # [ ] % if present."
        )
    if "does not exist" in text and "role" in text:
        return (
            "The username is wrong.\n"
            "  For a Supabase pooler it looks like postgres.<project-ref>, not plain postgres."
        )
    if "tenant/user" in text and "not found" in text:
        return (
            "Supabase's pooler does not know this project.\n"
            "  Most likely the project is PAUSED (free tier pauses after ~1 week idle):\n"
            "  open it in the Supabase dashboard and click Restore. Otherwise the\n"
            "  project-ref in the username or the pooler region in the host is wrong."
        )
    if isinstance(exc, TimeoutError | asyncio.TimeoutError) or "timeout" in text:
        return (
            "Connected to nothing within the timeout.\n"
            "  A newly created Supabase project needs a minute or two before it accepts\n"
            "  connections. If it persists, the direct (db.*.supabase.co) host is IPv6-only\n"
            "  on the free tier — use the pooler host instead."
        )
    if isinstance(exc, OSError) and ("name or service not known" in text or "nodename" in text):
        return "The hostname does not resolve. Re-copy the URI from Supabase's Connect panel."
    if "ssl" in text or "certificate" in text:
        return "TLS negotiation failed. Supabase requires TLS; keep sslmode=require in the URI."
    return f"Unrecognised failure ({name}). The message above is the whole truth we have."


async def main() -> int:
    raw = settings.DATABASE_URL
    if not raw:
        print("DATABASE_URL is not set in this shell or in backend/.env.")
        print("  export DATABASE_URL='postgresql://...'")
        return 2

    host, port, user, database = _describe(raw)
    print(f"  host     {host}")
    print(f"  port     {port}")
    print(f"  user     {user}")
    print(f"  database {database}")
    print(f"  driver   {settings.database_connect_args}")

    if port == 5432 and "pooler." in host:
        print("  mode     session pooler — right for migrations")
    elif port == 6543:
        print("  mode     transaction pooler — right for the running app")
    elif "supabase.co" in host:
        print("  mode     direct — IPv6 only on the Supabase free tier")
    print()

    parsed = urlparse.urlparse(raw)
    try:
        conn = await asyncpg.connect(
            host=host,
            port=port,
            user=user,
            password=urlparse.unquote(parsed.password or ""),
            database=database,
            # Whatever the URL asked for, not a hardcoded "require" — otherwise
            # this cannot test a local Postgres, which rejects the SSL upgrade.
            ssl=settings.database_connect_args.get("ssl", "prefer"),
            timeout=TIMEOUT_SECONDS,
        )
    except Exception as exc:
        print(f"  FAILED   {type(exc).__name__}")
        print(f"           {exc}")
        print()
        print(_diagnose(exc))
        return 1

    try:
        version = await conn.fetchval("select version()")
        tables = await conn.fetchval(
            "select count(*) from information_schema.tables where table_schema = 'public'"
        )
        counts: dict[str, int | None] = {}
        if tables:
            for table, query in REGISTRY_COUNTS.items():
                try:
                    counts[table] = await conn.fetchval(query)
                except Exception:
                    counts[table] = None
    finally:
        await conn.close()

    print("  CONNECTED")
    print(f"  server   {str(version).split(' on ')[0]}")
    print(f"  tables   {tables} in public schema")

    if tables == 0:
        print("\n  Schema is empty — run: .venv/bin/python -m alembic upgrade head")
        return 0

    print("\n  registry")
    for table, n in counts.items():
        shown = "missing" if n is None else f"{n:,}"
        print(f"    {table:<14} {shown:>9}")

    # An empty registry is the failure that looks like a working app: every scan
    # comes back not_in_registry and nothing says why.
    if not counts.get("cdsco_alerts"):
        print("\n  Registry is EMPTY. Every scan will return not_in_registry.")
        print("  Load it with the pg_dump/psql copy, or scripts/seed_cdsco.py --commit")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
