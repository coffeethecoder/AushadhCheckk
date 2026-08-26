"""Demonstrate the backward channel end to end, in under a minute.

The backward channel is the thing this product does that nothing else does: a
patient who already holds recalled stock is never told by anyone, and we tell
them. It is also the hardest part to show live, because in reality it fires when
CDSCO publishes a monthly PDF — which is not something a demo can wait for.

    # who is currently enrolled, and on which batches
    .venv/bin/python scripts/demo_backward_channel.py --list

    # publish a synthetic alert for one of those batches and notify
    .venv/bin/python scripts/demo_backward_channel.py AM825005

    # put everything back, so the demo can be rehearsed again
    .venv/bin/python scripts/demo_backward_channel.py --undo

The demo is then: scan a strip, get `no_alert_on_record`, tap "notify me",
run this, refresh the alerts page. The notification is there.

WHY THIS GOES THROUGH THE REAL INGEST
It calls `IngestionService.ingest_records()` — the same function the monthly
scraper calls — rather than writing rows itself. So the alert that appears is a
genuine registry record with a genuine source document behind it, the row passes
the same Pydantic validation every other row passes (Invariant I3), and it is
traceable to a source exactly as I7 requires. The sweep that delivers it is the
same `AlertService.sweep()` the real ingest runs, not a demo-only code path.

If it were faked, the demo would prove nothing about the system. Being asked
"is that real or hardcoded?" in Q&A is a question worth being able to answer
with the code open.

SAFETY
The synthetic source is tagged with a document name no real CDSCO ingest uses,
which is the only thing `--undo` deletes. It refuses to run against a database
whose URL does not look local unless `--force` is passed, because publishing a
fake recall into a real registry is not a mistake worth making twice.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import UTC, datetime
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import delete, select

from app.config import settings
from app.db import AsyncSessionLocal
from app.models.cdsco_alert import CDSCOAlert
from app.models.monitoring import MonitoredBatch
from app.models.source import Source
from app.models.user import User
from app.services.ingestion_service import CDSCOIngestionService

# The tag that marks a source as ours. `--undo` deletes exactly the rows behind
# this name and nothing else, so it can never take a real ingest with it.
DEMO_DOCUMENT = "DEMO — Synthetic NSQ Alert (backward channel demonstration)"


def _looks_local(url: str) -> bool:
    return any(host in url for host in ("localhost", "127.0.0.1", "@postgres", "@db"))


async def list_monitored() -> int:
    """Show what is enrolled, so the presenter can pick a batch that will fire."""
    async with AsyncSessionLocal() as session:
        rows = (
            await session.execute(
                select(MonitoredBatch, User.email)
                .join(User, User.id == MonitoredBatch.user_id)
                .order_by(MonitoredBatch.created_at.desc())
                .limit(25)
            )
        ).all()

    if not rows:
        print("No batches are being monitored yet.")
        print("Scan a strip and tap 'notify me about this batch' first.")
        return 1

    print(f"{'batch':<20}{'enrolled':<22}{'medicine':<28}user")
    for monitored, email in rows:
        enrolled = monitored.created_at.strftime("%Y-%m-%d %H:%M")
        drug = (monitored.drug_name or "—")[:26]
        print(f"{monitored.batch_number:<20}{enrolled:<22}{drug:<28}{email}")
    print(f"\n{len(rows)} enrolment(s). Pass one of these batch numbers to publish an alert.")
    return 0


async def publish(batch_number: str, reason: str) -> int:
    """Publish a synthetic alert for `batch_number` through the real ingest."""
    async with AsyncSessionLocal() as session:
        watchers = (
            (
                await session.execute(
                    select(MonitoredBatch).where(MonitoredBatch.batch_number == batch_number)
                )
            )
            .scalars()
            .all()
        )

        if not watchers:
            print(f"Nobody is monitoring '{batch_number}'.")
            print("Run with --list to see enrolled batches, or enrol this one in the app first.")
            print("Publishing anyway — the alert will exist, but no notification will be sent.")

        record = {
            "drug_name": watchers[0].drug_name if watchers else "Demonstration Medicine",
            "batch_no": batch_number,
            "manufacturer": (watchers[0].manufacturer if watchers else None)
            or "Demonstration Pharmaceuticals Pvt. Ltd.",
            "nsq_reason": reason,
            # Today, so the sweep's `source.ingested_at > monitored.created_at`
            # predicate holds and the enrolment is genuinely earlier.
            "alert_date": datetime.now(UTC).strftime("%Y-%m-%d"),
            "tested_by": "Demonstration Testing Laboratory",
            "source_reference": DEMO_DOCUMENT,
        }

        service = CDSCOIngestionService(session)
        stats = await service.ingest_records(
            [record],
            metadata={
                "document_name": DEMO_DOCUMENT,
                "authority": "CDSCO",
                "filename": "demo_backward_channel",
                "month_year": datetime.now(UTC).strftime("%m-%Y"),
            },
        )
        await session.commit()

    print(f"Published a synthetic alert for batch {batch_number}.")
    print(f"  reason              {reason}")
    print(f"  batches created     {stats.batches_created}  (existing: {stats.batches_existing})")
    print(f"  alerts created      {stats.alerts_created}  (existing: {stats.alerts_existing})")
    print(f"  stocked items flagged {stats.inventory_flagged}")
    print(f"  NOTIFICATIONS SENT  {stats.alerts_delivered}")

    if stats.alerts_delivered:
        print("\nRefresh the alerts page — the notification is waiting there.")
    elif watchers:
        print(
            "\nNo notification was sent. The sweep only delivers alerts published AFTER "
            "the enrolment, so if this batch was already recalled the user was told at "
            "scan time instead. Enrol a fresh batch and try again."
        )
    return 0


async def undo() -> int:
    """Remove the synthetic source and everything that hangs off it.

    Alerts first: `cdsco_alerts.source_id` is ON DELETE RESTRICT, so the source
    cannot go while they reference it. Deleting the alerts cascades to the
    delivered notifications, which is what makes the demo repeatable.
    """
    async with AsyncSessionLocal() as session:
        sources = (
            (await session.execute(select(Source).where(Source.document_name == DEMO_DOCUMENT)))
            .scalars()
            .all()
        )

        if not sources:
            print("Nothing to undo — no synthetic alert is currently published.")
            return 0

        source_ids = [s.id for s in sources]
        alerts = await session.execute(
            delete(CDSCOAlert).where(CDSCOAlert.source_id.in_(source_ids))
        )
        await session.execute(delete(Source).where(Source.id.in_(source_ids)))
        await session.commit()

    print(f"Removed {alerts.rowcount or 0} synthetic alert(s) and {len(sources)} source(s).")
    print("Delivered notifications went with them. The demo can be run again.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch_number", nargs="?", help="the batch to publish an alert for")
    parser.add_argument("--list", action="store_true", help="show enrolled batches")
    parser.add_argument("--undo", action="store_true", help="remove the synthetic alert")
    parser.add_argument(
        "--reason",
        default="Assay — active ingredient outside the specified limits",
        help="the NSQ finding to publish",
    )
    parser.add_argument(
        "--force", action="store_true", help="allow running against a non-local database"
    )
    args = parser.parse_args()

    if not _looks_local(settings.DATABASE_URL) and not args.force:
        print("Refusing to run: DATABASE_URL does not look local.", file=sys.stderr)
        print("This publishes a fake recall. Pass --force if you are certain.", file=sys.stderr)
        return 2

    if args.list:
        return asyncio.run(list_monitored())
    if args.undo:
        return asyncio.run(undo())
    if not args.batch_number:
        parser.print_help()
        return 2
    return asyncio.run(publish(args.batch_number, args.reason))


if __name__ == "__main__":
    raise SystemExit(main())
