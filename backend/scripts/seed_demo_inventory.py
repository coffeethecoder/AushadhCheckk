"""Load a pharmacy's stock list from CSV, for demos and manual testing.

    .venv/bin/python scripts/seed_demo_inventory.py
    .venv/bin/python scripts/seed_demo_inventory.py --email me@example.com
    .venv/bin/python scripts/seed_demo_inventory.py --clear      # start fresh

Defaults to `docs/sample-pharmacy-stock.csv` and the `pharmacy-demo@example.com`
account. The sample deliberately mixes genuinely recalled batches drawn from the
registry with invented ones, so the Flagged Stock screen has something real to
show rather than a page of green.

WHY IT GOES THROUGH THE SERVICE
`InventoryService.bulk_check` then `bulk_import` — the same two calls the
pharmacist's own CSV upload makes. Writing rows directly would skip the
server-side re-check that `bulk_import` performs on every row, and that check is
the thing deciding whether a box gets pulled off a shelf (Invariant I1). A
seeded row must be exactly as trustworthy as an uploaded one.

The status on each row is therefore computed here, never taken from the file.
The CSV supplies what a pharmacy knows — batch, medicine, quantity — and the
registry supplies the verdict.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import delete, select

from app.db import AsyncSessionLocal
from app.models.inventory import InventoryItem, InventoryStatus
from app.models.user import User
from app.schemas.inventory import BulkRow
from app.services.inventory_service import InventoryService

DEFAULT_CSV = BACKEND_DIR.parent / "docs" / "sample-pharmacy-stock.csv"
DEFAULT_EMAIL = "pharmacy-demo@example.com"

# Real stock lists come out of whatever the pharmacy's software exports, so the
# header names vary. Same aliases the frontend parser uses (frontend/src/lib/csv.ts).
ALIASES = {
    "batch_number": ("batch", "batch number", "batch no", "batch_no", "b.no", "bno", "lot"),
    "drug_name": ("drug", "medicine", "drug name", "medicine name", "product", "item"),
    "manufacturer": ("manufacturer", "mfg", "company", "made by", "marketer"),
    "quantity": ("quantity", "qty", "units", "stock"),
}


def _column_map(headers: list[str]) -> dict[str, str]:
    found: dict[str, str] = {}
    for field, names in ALIASES.items():
        for header in headers:
            if header.strip().lower() in names:
                found[field] = header
                break
    return found


def read_rows(path: Path) -> list[BulkRow]:
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        columns = _column_map(reader.fieldnames or [])
        if "batch_number" not in columns:
            raise SystemExit(
                f"No batch-number column in {path.name}. "
                f"Found: {', '.join(reader.fieldnames or [])}"
            )

        rows: list[BulkRow] = []
        for number, record in enumerate(reader, start=1):
            batch = (record.get(columns["batch_number"]) or "").strip()
            if not batch:
                continue
            raw_qty = (record.get(columns.get("quantity", ""), "") or "").strip()
            rows.append(
                BulkRow(
                    row_number=number,
                    batch_number=batch,
                    drug_name=(record.get(columns.get("drug_name", ""), "") or "").strip() or None,
                    manufacturer=(record.get(columns.get("manufacturer", ""), "") or "").strip()
                    or None,
                    quantity=int(raw_qty) if raw_qty.isdigit() else None,
                )
            )
        return rows


async def run(email: str, csv_path: Path, clear: bool) -> int:
    rows = read_rows(csv_path)

    async with AsyncSessionLocal() as session:
        user = (await session.execute(select(User).where(User.email == email))).scalar_one_or_none()
        if user is None:
            print(f"No account for {email}.")
            print("Register a pharmacist in the app first, or pass --email.")
            return 1
        if user.role != "pharmacist":
            print(f"{email} is a '{user.role}', not a pharmacist — inventory is pharmacist-only.")
            return 1

        if clear:
            removed = await session.execute(
                delete(InventoryItem).where(InventoryItem.user_id == user.id)
            )
            await session.commit()
            print(f"Cleared {removed.rowcount or 0} existing item(s).\n")

        service = InventoryService(session)
        checked = await service.bulk_check(rows)
        result = await service.bulk_import(user.id, checked)

        stocked = (
            (await session.execute(select(InventoryItem).where(InventoryItem.user_id == user.id)))
            .scalars()
            .all()
        )

    flagged = [i for i in stocked if i.status == InventoryStatus.FLAGGED]
    print(
        f"{user.pharmacy_name or email}: imported {result.imported} item(s) from {csv_path.name}\n"
    )
    if flagged:
        print(f"  {len(flagged)} FLAGGED against published alerts:")
        for item in flagged:
            print(
                f"    {item.batch_number:<14}{item.drug_name[:34]:<36}{(item.nsq_reason or '')[:32]}"
            )
    else:
        print("  Nothing flagged. If that is unexpected, the registry may need re-seeding.")

    print(f"\n  Sign in as {email} and open /pharmacy/flagged.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--email", default=DEFAULT_EMAIL)
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV)
    parser.add_argument("--clear", action="store_true", help="empty this pharmacy's stock first")
    args = parser.parse_args()

    if not args.csv.exists():
        print(f"No such file: {args.csv}", file=sys.stderr)
        return 2
    return asyncio.run(run(args.email, args.csv, args.clear))


if __name__ == "__main__":
    raise SystemExit(main())
