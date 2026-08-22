"""CLI script to run deterministic, idempotent CDSCO seed/full ingestion into PostgreSQL."""

import argparse
import asyncio
import sys
from pathlib import Path

# Add backend directory to sys.path
backend_dir = Path(__file__).resolve().parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.db import AsyncSessionLocal  # noqa: E402
from app.services.ingestion_service import CDSCOIngestionService  # noqa: E402


def print_stats(stats, mode: str) -> None:
    """Format and print ingestion summary statistics."""
    sys.stdout.write("==========================================\n")
    sys.stdout.write(f"CDSCO Ingestion ({mode.upper()})\n")
    sys.stdout.write("==========================================\n\n")

    sys.stdout.write("Source:\n")
    sys.stdout.write(f"  Authority: {stats.authority}\n")
    sys.stdout.write(f"  Document:  {stats.document_name}\n")
    sys.stdout.write(f"  Sources Created:  {stats.sources_created}\n")
    sys.stdout.write(f"  Sources Existing: {stats.sources_existing}\n\n")

    sys.stdout.write("Records:\n")
    sys.stdout.write(f"  Total:     {stats.records_total}\n")
    sys.stdout.write(f"  Processed: {stats.records_processed}\n")
    sys.stdout.write(f"  Skipped:   {stats.skipped}\n")
    sys.stdout.write(f"  Errors:    {len(stats.errors)}\n\n")

    sys.stdout.write("Medicines:\n")
    sys.stdout.write(f"  Created:   {stats.medicines_created}\n")
    sys.stdout.write(f"  Existing:  {stats.medicines_existing}\n\n")

    sys.stdout.write("Manufacturers:\n")
    sys.stdout.write(f"  Created:   {stats.manufacturers_created}\n")
    sys.stdout.write(f"  Existing:  {stats.manufacturers_existing}\n\n")

    sys.stdout.write("Batches:\n")
    sys.stdout.write(f"  Created:   {stats.batches_created}\n")
    sys.stdout.write(f"  Existing:  {stats.batches_existing}\n\n")

    sys.stdout.write("Alerts:\n")
    sys.stdout.write(f"  Created:   {stats.alerts_created}\n")
    sys.stdout.write(f"  Existing:  {stats.alerts_existing}\n\n")

    sys.stdout.write("Data Quality Observations:\n")
    sys.stdout.write(f"  Missing mfg_date:  {stats.missing_mfg_dates}\n")
    sys.stdout.write(f"  Missing exp_date:  {stats.missing_exp_dates}\n")
    sys.stdout.write(f"  Date anomalies (exp < mfg): {stats.date_anomalies}\n\n")

    if stats.errors:
        sys.stdout.write("Error Details (First 10):\n")
        for err in stats.errors[:10]:
            sys.stdout.write(f"  - {err}\n")
        sys.stdout.write("\n")

    if mode == "dry-run":
        sys.stdout.write(
            "DRY-RUN completed. Database was NOT modified (transaction rolled back).\n"
        )
    else:
        sys.stdout.write("COMMIT completed. Database records committed successfully.\n")
    sys.stdout.write("==========================================\n")


async def main() -> int:
    parser = argparse.ArgumentParser(description="CDSCO Dataset Ingestion Engine")
    parser.add_argument(
        "--file",
        type=str,
        default=str(backend_dir / "data" / "cdsco" / "nsq_data.json"),
        help="Path to dataset JSON file",
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--dry-run",
        action="store_true",
        default=True,
        help="Validate and simulate ingestion without committing to PostgreSQL (default)",
    )
    group.add_argument(
        "--commit",
        action="store_true",
        help="Execute actual database ingestion and commit records to PostgreSQL",
    )

    args = parser.parse_args()
    seed_file = Path(args.file)

    if not seed_file.exists():
        sys.stderr.write(f"Error: Dataset file not found at {seed_file}\n")
        return 1

    dry_run_mode = not args.commit

    async with AsyncSessionLocal() as session:
        service = CDSCOIngestionService(session)
        stats = await service.ingest_file(seed_file, dry_run=dry_run_mode)
        print_stats(stats, mode="dry-run" if dry_run_mode else "commit")

    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
