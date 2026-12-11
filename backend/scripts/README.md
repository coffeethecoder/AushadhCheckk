# backend/scripts

Operator command-line tools. Run each from `backend/` as
`.venv/bin/python scripts/<name>.py --help`. None of these runs inside the API.

| Script                     | When you need it                                                  |
| -------------------------- | ----------------------------------------------------------------- |
| **Setting up a database**  |                                                                   |
| `seed_cdsco.py`            | Load the CDSCO registry. Dry-run by default; `--commit` writes.   |
| `validate_cdsco.py`        | Check a CDSCO data file for bad rows without touching the database. |
| `ingest_live_sample.py`    | Pull a few records live from CDSCO and ingest them — a scraper smoke test. |
| `check_db.py`              | "Why won't it connect?" — names the failing part, never prints the password. |
| **Before a demo**          |                                                                   |
| `seed_demo_inventory.py`   | Give a pharmacist account the sample stock list, 6 items flagged. |
| `demo_backward_channel.py` | Publish a synthetic alert for an enrolled batch; `--undo` resets it. |
| `warm_explanations.py`     | Cache the plain-language explanations so recalled scans show them instantly. |
| **Checking it works**      |                                                                   |
| `verify_wiring.py`         | Call every endpoint and report what is actually connected.        |
| `verdict_sweep.py`         | Run the verification path across many real batches.               |
| `export_ocr_vocabulary.py` | Export registry names as a vocabulary file for the ml-service.    |
