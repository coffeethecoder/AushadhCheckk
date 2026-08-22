"""CLI script to test live/sample CDSCO scraper data ingestion into PostgreSQL."""

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

# Add paths for backend and repo_root
backend_dir = Path(__file__).resolve().parent.parent
repo_root = backend_dir.parent

if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))
if str(repo_root) not in sys.path:
    sys.path.insert(1, str(repo_root))

from app.db import AsyncSessionLocal  # noqa: E402
from app.services.ingestion_service import CDSCOIngestionService  # noqa: E402


def fetch_scraper_sample(limit: int = 10) -> list[dict[str, Any]]:
    """Fetch sample records from live CDSCO scraper or fallback sample."""
    try:
        from ingestion.app.scraper.cdsco_client import fetch_live_records  # type: ignore

        records = fetch_live_records(limit=limit)
        if records and len(records) > 0:
            return records
    except Exception as err:
        sys.stdout.write(f"Live portal fetch unavailable ({err}); using local sample feed.\n")

    # Fallback to local verified sample feed
    sample_file = backend_dir / "data" / "cdsco" / "nsq_data.json"
    if sample_file.exists():
        with sample_file.open("r", encoding="utf-8") as f:
            data = json.load(f)
        records = []
        n = min(limit, len(data.get("drug_name", [])))
        for i in range(n):
            records.append(
                {
                    "drug_name": data["drug_name"][i],
                    "batch_number": data["batch_number"][i],
                    "manufacturer": data["manufacturer"][i],
                    "mfg_date": data["mfg_date"][i],
                    "exp_date": data["exp_date"][i],
                    "nsq_result": data["nsq_result"][i],
                    "reporting_lab": data["reporting_lab"][i],
                    "reported_by": data["reported_by"][i],
                    "source_month": data["source_month"][i],
                }
            )
        return records

    return []


async def run_scraper_ingestion(limit: int = 10, dry_run: bool = False) -> int:
    """Run scraper ingestion through CDSCOIngestionService."""
    sys.stdout.write("==========================================\n")
    sys.stdout.write("CDSCO Scraper Test Import\n")
    sys.stdout.write("==========================================\n\n")

    records = fetch_scraper_sample(limit=limit)
    sys.stdout.write(f"Records fetched: {len(records)}\n\n")

    if not records:
        sys.stderr.write("Error: No records could be fetched from scraper.\n")
        return 1

    async with AsyncSessionLocal() as session:
        service = CDSCOIngestionService(session)
        metadata = {
            "authority": "CDSCO",
            "document_name": "CDSCO Live Scraper Feed (Test Sample)",
            "filename": "cdsco_live_scraper",
            "month_year": "2026",
        }
        stats = await service.ingest_records(records, metadata=metadata, dry_run=dry_run)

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

        sys.stdout.write(f"Errors: {len(stats.errors)}\n")
        if stats.errors:
            for err in stats.errors:
                sys.stdout.write(f"  - {err}\n")

        sys.stdout.write("\n==========================================\n")
        mode_str = "DRY-RUN (rolled back)" if dry_run else "COMMITTED to database"
        sys.stdout.write(f"Ingestion completed: {mode_str}\n")
        sys.stdout.write("==========================================\n")

    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Test CDSCO Scraper Ingestion")
    parser.add_argument(
        "--limit", type=int, default=10, help="Number of records to fetch and ingest"
    )
    parser.add_argument("--dry-run", action="store_true", help="Simulate without committing")
    args = parser.parse_args()

    return asyncio.run(run_scraper_ingestion(limit=args.limit, dry_run=args.dry_run))


if __name__ == "__main__":
    sys.exit(main())
