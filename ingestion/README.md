# Ingestion

Fetches CDSCO's Not-of-Standard-Quality alerts and hands them to the registry.

```bash
cd ingestion && .venv/bin/python -m app.main
```

Writes `nsq_data.json` and `nsq_data.csv` into `INGEST_OUTPUT_DIR` (default
`backend/data/cdsco`). `.github/workflows/ingest-cron.yml` runs it monthly and
loads the result with `backend/scripts/seed_cdsco.py`.

## Where the work actually happens

The Work Breakdown sketched this service as eight packages — `parser/`,
`normalise/`, `validate/`, `loader/`, `llm_fallback/` and so on. It was written
before we knew what CDSCO actually publishes, and the shape did not survive
contact with the source.

**CDSCO exposes a JSON endpoint, not just monthly PDFs.** `cdscoonline.gov.in`
serves the NSQ table directly, so there is no PDF to parse, no layout to
reconstruct and no LLM fallback to reach for. Those packages were deleted rather
than left as empty folders implying work that will never be needed in this form.

What remains, and where the rest of it went:

| Sketched as | Actually lives in |
|---|---|
| `scraper/discovery.py`, `downloader.py` | `scraper/cdsco_client.py` — one client against the portal's JSON |
| `parser/`, `normalise/` | `scraper/cdsco_client.py::row_to_record`, and `backend/app/core/normalization.py` |
| `validate/`, `loader/`, `llm_fallback/` | `backend/app/services/ingestion_service.py` |

Validation and loading sit in the backend on purpose: they need the database
session, the models and the review queue, and splitting them across a process
boundary would have meant duplicating all three.

**Invariant I3 still holds.** Every row is validated before it reaches the
registry, and a row that fails goes to the review queue for a human rather than
being dropped — `ingestion_service.py` around the `_enqueue_for_review` calls.
An unparsed alert is a missed recall, so nothing is silently discarded.

## Known gap

There is no host allowlist (an empty `allowlist.py` stub was removed rather
than left pretending). CLAUDE.md §3.5 asks for a host
allowlist and a resolved-IP check before any fetch. Every URL in
`cdsco_client.py` is built from a hardcoded `BASE` constant with parameters
passed separately, so no user input can redirect the host — but `requests`
follows redirects by default, and the guard is the thing that would stop a
redirect into link-local address space. Left deliberately rather than faked.
