"""CLI script to run deterministic, idempotent CDSCO seed ingestion into PostgreSQL."""

import asyncio
import sys
from pathlib import Path

# Add backend directory to sys.path
backend_dir = Path(__file__).resolve().parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.db import AsyncSessionLocal  # noqa: E402
from app.services.ingestion_service import CDSCOIngestionService  # noqa: E402


async def main() -> int:
    seed_file = backend_dir / "data" / "cdsco" / "sample_nsq_records.json"
    if not seed_file.exists():
        sys.stderr.write(f"Error: Seed file not found at {seed_file}\n")
        return 1

    sys.stdout.write("==========================================\n")
    sys.stdout.write("CDSCO Seed Import\n")
    sys.stdout.write("==========================================\n\n")

    async with AsyncSessionLocal() as session:
        service = CDSCOIngestionService(session)
        stats = await service.ingest_file(seed_file)

        sys.stdout.write("Source:\n")
        sys.stdout.write(f"  Authority: {stats.authority}\n")
        sys.stdout.write(f"  Document:  {stats.document_name}\n")
        sys.stdout.write(f"  Source Record Created: {stats.source_created}\n\n")

        sys.stdout.write(f"Records processed: {stats.records_processed}\n\n")

        sys.stdout.write("Medicines:\n")
        sys.stdout.write(f"  Created:  {stats.medicines_created}\n")
        sys.stdout.write(f"  Existing: {stats.medicines_existing}\n\n")

        sys.stdout.write("Manufacturers:\n")
        sys.stdout.write(f"  Created:  {stats.manufacturers_created}\n")
        sys.stdout.write(f"  Existing: {stats.manufacturers_existing}\n\n")

        sys.stdout.write("Batches:\n")
        sys.stdout.write(f"  Created:  {stats.batches_created}\n")
        sys.stdout.write(f"  Existing: {stats.batches_existing}\n\n")

        sys.stdout.write("Alerts:\n")
        sys.stdout.write(f"  Created:  {stats.alerts_created}\n")
        sys.stdout.write(f"  Existing: {stats.alerts_existing}\n\n")

        sys.stdout.write(f"Skipped: {stats.skipped}\n")
        sys.stdout.write(f"Errors:  {len(stats.errors)}\n")

        if stats.errors:
            sys.stdout.write("\nError Details:\n")
            for err in stats.errors:
                sys.stdout.write(f"  - {err}\n")

        sys.stdout.write("\nImport completed successfully.\n")
        return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

