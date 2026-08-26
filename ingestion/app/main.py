"""One-shot CDSCO JSON ingestion entrypoint for scheduled runners."""

import os
import sys

from app.scraper.cdsco_client import fetch_live_records, write_records


def main() -> int:
    """Fetch the complete CDSCO feed and write durable JSON/CSV exports."""
    try:
        records = fetch_live_records(limit=None, fail_on_error=True)
        if not records:
            raise RuntimeError(
                "CDSCO returned no usable records; refusing to overwrite the feed"
            )
        output_dir = os.environ.get("INGEST_OUTPUT_DIR", "backend/data/cdsco")
        write_records(records, output_dir)
        sys.stdout.write(f"Wrote {len(records)} CDSCO records to {output_dir}\n")
    except Exception as exc:
        sys.stderr.write(f"CDSCO ingestion failed: {type(exc).__name__}: {exc}\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
