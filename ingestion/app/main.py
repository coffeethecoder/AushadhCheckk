"""Ingestion worker entrypoint (cron).

Scaffold state: does nothing and exits 0.

Intended run order: discover -> download (allowlisted hosts, public-IP check)
-> store raw PDF + checksum immutably -> parse -> normalise -> validate
-> commit valid rows, queue the rest for review.

Never fetches a URL derived from user input, and every LLM-extracted row goes to
the review queue rather than the registry (Invariants I3, I7 · CLAUDE.md §3.5).
"""

import sys


def main() -> int:
    """Run one ingest cycle. Returns a process exit code."""
    # TODO: wire scraper -> parser -> normalise -> validate -> loader.
    return 0


if __name__ == "__main__":
    sys.exit(main())
