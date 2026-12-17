"""Promote an existing account to admin, with an audit record.

The only way to create an admin (CLAUDE.md §3.2). The account must already
exist — sign up normally first.

    .venv/bin/python scripts/make_admin.py you@example.com
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.db import AsyncSessionLocal
from app.services.auth_service import grant_admin


async def _main(email: str) -> int:
    async with AsyncSessionLocal() as session:
        if not await grant_admin(session, email):
            print(f"No account for {email}. Sign up first, then re-run.")
            return 1
        await session.commit()
    print(f"{email} is now an admin (audit record written).")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("email")
    raise SystemExit(asyncio.run(_main(parser.parse_args().email)))
