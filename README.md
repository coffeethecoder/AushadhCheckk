# AushadhCheck

A delivery and lookup layer over CDSCO's Not-of-Standard-Quality (NSQ) drug alert data.

CDSCO publishes recall alerts through a portal built for regulators, not a queryable
API for retail. AushadhCheck pulls that data (the `filteredNsqDrugTable` JSON endpoint,
covering Jan-2019 to present) into a queryable batch registry, lets a pharmacist or
patient scan a medicine strip with a phone camera, and verifies the batch against
published alerts in under two seconds.

It also closes a link that does not exist today: a patient who already holds recalled
stock is never told. Every scan registers that batch against the user, and every
subsequent CDSCO ingest re-checks prior scans and notifies affected users — the
**backward channel**, and the core differentiator.

**Team:** Codyssey top (SIH26_89) · HealthTech (CV & NLP) · Software Edition

> **Status: scaffold.** The tree, tooling, and CI are in place. Application code is not
> written yet. See [the work breakdown](docs/AushadhCheck_Work_Breakdown.md) §10 for build order.

---

## Read before writing code

1. **[CLAUDE.md](CLAUDE.md)** — architectural invariants (§2) and the security
   specification (§3). These are not preferences.
2. **[docs/AushadhCheck_Work_Breakdown.md](docs/AushadhCheck_Work_Breakdown.md)** — full
   layer, folder, and page specification.
3. **docs/Round2_Response.md** — required for any work on P7 State B. The zone copy and
   endpoint shapes there are deliberate.

The three that bite hardest:

- **I1** — the recall verdict is a deterministic registry lookup. No model output may
  reach a verdict field.
- **I2** — exactly three verdict states: `recalled`, `no_alert_on_record`,
  `not_in_registry`. `no_alert_on_record` is amber, never green, and never worded as an
  all-clear. There is deliberately **no green in the palette**.
- **IDOR is the most likely vulnerability in this codebase.** Every resource fetch by ID
  filters by owner in the same query.

---

## Quick start

Six steps from a fresh clone to a working stack. Do them in order — most setup problems
are step 2 or step 4 skipped.

### 1. Prerequisites

Node 20+, Python **3.12** specifically (`pandas` needs ≥3.11, `numpy` needs ≥3.12, and the
pinned wheel set is verified against cp312), and PostgreSQL 15+.

```bash
brew install node python@3.12 libmagic postgresql@17
```

On Windows: install Node and Python 3.12 from their sites, and PostgreSQL from
postgresql.org (its installer bundles **pgAdmin**, which is the easiest way to browse the
tables later). Docker is an alternative to installing Postgres — see step 3 — but it is
never required.

### 2. Create BOTH `.env` files

**This is the step people miss.** Both are gitignored, so a fresh clone has neither, and
copying only the root one is not enough.

```bash
cp .env.example .env && cp backend/.env.example backend/.env
```

Windows: `copy .env.example .env` then `copy backend\.env.example backend\.env`.

Why two: the root `.env` is shared config and points `DATABASE_URL` at host `postgres` —
the Docker Compose service name, which only resolves **inside** Docker. `backend/.env`
overrides it with `localhost` for running natively. With only the root file you get:

```
[AushadhCheck WARNING] Could not establish initial connection to PostgreSQL.
```

With neither, the backend refuses to import at all.

Then generate a real `JWT_SECRET` — the example ships a placeholder the code deliberately
rejects, so auth would fail:

```bash
python3 -c "import secrets,pathlib,re; p=pathlib.Path('.env'); p.write_text(re.sub(r'^JWT_SECRET=.*$','JWT_SECRET='+secrets.token_urlsafe(48),p.read_text(),flags=re.M))"
```

To give yourself the admin dashboard, sign up normally, then promote that account:

```bash
cd backend && .venv/bin/python scripts/make_admin.py you@example.com
```

Sign-up never grants admin: nothing proves you own the address you register with, so an
allowlist would hand admin to whoever registered the address first (CLAUDE.md §3.2).

### 3. Install dependencies

```bash
./setup.sh
```

Checks prerequisites, installs the frontend, and creates a virtualenv per Python service.
Safe to re-run. `./setup.sh --frontend` does frontend only; `./setup.sh --ml` also builds
`ml-service` (heavy: torch + paddle, several GB) — skipped by default since only the L3
owner needs it.

On Windows, do it by hand:

```bash
cd frontend && npm ci && cd ..\backend && python -m venv .venv && .venv\Scripts\pip install -r requirements-dev.txt
```

### 4. Start Postgres and create the databases

Either the container:

```bash
docker compose up -d postgres redis
```

…or a native install (`brew services start postgresql@17`), in which case create the
database yourself and set `DATABASE_URL` in `backend/.env` to your own role —
`backend/.env.example` lists the three common forms:

```bash
createdb aushadhcheck && createdb aushadhcheck_test
```

`aushadhcheck_test` is separate on purpose: the suite commits, and it **refuses to run**
against a database whose name does not end in `_test` so it can never write into your dev
data. With Docker, create it inside the container:

```bash
docker compose exec postgres createdb -U aushadhcheck aushadhcheck_test
```

### 5. Create the schema and load the registry

```bash
cd backend && .venv/bin/python -m alembic upgrade head
```

```bash
.venv/bin/python scripts/seed_cdsco.py --commit
```

That loads ~6,400 real CDSCO NSQ records. Without it you get a running API over an empty
registry, and every scan returns `no_alert_on_record`. Windows: `.venv\Scripts\python.exe`
in place of `.venv/bin/python`.

### Monthly CDSCO refresh

`.github/workflows/ingest-cron.yml` runs on GitHub's hosted runner at 02:00 IST
on the 2nd of every month. It fetches the complete CDSCO JSON feed and commits
changed `backend/data/cdsco/nsq_data.json` and `nsq_data.csv`, while retaining a
90-day workflow artifact. Your laptop does not need to be online.

Test it from **Actions -> Ingest Cron -> Run workflow**. Add the hosted database
connection string as the `INGEST_DATABASE_URL` repository or environment secret.
It should use a restricted ingestion database user, include TLS where the
provider supports it, and use the SQLAlchemy async form
`postgresql+asyncpg://...`. The workflow runs Alembic migrations and then the
idempotent `seed_cdsco.py --commit` command before committing the refreshed feed.
The repository must allow workflows to write contents, and workflow changes must
be merged into the default branch before the schedule can run.

The hosted database is now refreshed in the same monthly run. The database
ingestion service is idempotent, so repeating that command does not create
duplicate alerts. If no hosted database is configured, the workflow fails before
committing the feed rather than reporting a partially completed refresh.

### 5b. Demo data and demo scripts

Optional for development, **required before demoing**. All are idempotent.

```bash
cd backend

# A pharmacy with real flagged stock: 15 items, 6 matching published alerts.
# Feeds /pharmacy, /pharmacy/inventory and /pharmacy/flagged.
.venv/bin/python scripts/seed_demo_inventory.py --clear

# Show the backward channel end to end in under a minute.
# Scan and enrol a batch in the app first, then pass that batch number.
.venv/bin/python scripts/demo_backward_channel.py --list        # enrolled batches
.venv/bin/python scripts/demo_backward_channel.py <BATCH>       # publish + notify
.venv/bin/python scripts/demo_backward_channel.py --undo        # reset and repeat

# Plain-language explanations, if OPENROUTER_API_KEY is set (see below).
.venv/bin/python scripts/warm_explanations.py --status
.venv/bin/python scripts/warm_explanations.py --limit 10
```

`seed_demo_inventory.py` needs a **pharmacist account to own the stock**, since
inventory is per-user and lives in the database, not in the repo. Register one in
the app first (`/register`, role *pharmacist*), then either use
`pharmacy-demo@example.com` or pass `--email you@example.com`. Running it against
a fresh database without that account exits with a message saying so.

It reads `docs/sample-pharmacy-stock.csv` — the same file to upload when demoing
the bulk check at `/pharmacy/bulk-check`. Its headers are deliberately the ones a
pharmacy's own export would use, so column mapping auto-detects.

`demo_backward_channel.py` goes through the real ingestion service and the same
`AlertService.sweep()` the monthly cron runs, so what appears is a genuine
registry record — not a hand-inserted row. It refuses to run against a database
whose URL does not look local.

**Explanations are optional.** Without `OPENROUTER_API_KEY` the recalled screen
simply omits the "What that means" row — no error, and at most 1.2s of delay.
With a key, warm the cache first: free models rate-limit and rarely answer
inside the inline budget, but a cached answer is served in ~5ms. Warming needs
`REDIS_URL` set and Redis running, or nothing persists.

### 6. Run it

Three terminals. Postgres runs on its own (step 4).

```bash
cd backend && .venv/bin/python -m alembic upgrade head && .venv/bin/python -m uvicorn app.main:app --reload
```

```bash
cd ml-service && .venv/bin/python -m uvicorn app.main:app --port 8001
```

```bash
npm run dev --prefix frontend
```

The ml-service reads photos. Skip it and the app still works — manual entry and
every other screen are unaffected — but photo scans return "That check could not
be completed".

Note the `.venv/bin/python -m uvicorn` form for ml-service rather than a bare
`uvicorn`. A bare command takes whichever interpreter is first on `PATH`, and
starting it under the backend's venv gives a service that answers `/health` with
`ok` while being unable to read anything, because the OCR models load lazily.

Frontend on **http://localhost:5173** — that exact origin, since the backend's CORS
allowlist is pinned to it and any other port fails as a misleading "could not reach the
server".

Check all three before assuming it works:

| | expected |
| --- | --- |
| http://localhost:8000/health | `{"status":"ok"}` |
| http://localhost:8000/batches/stats | ~6,364 batch records |
| **http://localhost:8001/ready** | `{"status":"ready","ocr":true}` |

`/ready` is the one that matters for ml-service. `/health` answers before the
models load, by design, so it says `ok` even when the reader is broken.

Use `localhost`, not a LAN IP: the camera needs a secure context, `localhost`
counts as one, and `getUserMedia` fails **silently** over plain HTTP.

---

## Troubleshooting

| Symptom | Cause | Fix |
| --- | --- | --- |
| `PostgreSQL configuration is missing` at startup | no `.env` files | step 2 |
| `Could not establish initial connection to PostgreSQL` | only the root `.env`, so `DATABASE_URL` points at the Docker hostname `postgres` | create `backend/.env` too |
| `Address already in use` on 8000 or 5173 | a server is already running | `lsof -iTCP:8000 -sTCP:LISTEN -n -P` (Windows: `netstat -ano \| findstr :8000`) |
| Frontend starts on **5174** | 5173 was taken; CORS is pinned to 5173 | free 5173 and restart — Vite is set to `strictPort` so this should now fail loudly instead |
| "Could not reach the server" in the UI, backend clearly running, **common on Windows** | `uvicorn` binds `127.0.0.1` (IPv4 only) but the frontend calls `localhost`, which Windows often resolves to `::1` (IPv6) first — nothing is listening there | open `http://127.0.0.1:8000/health` and `http://localhost:8000/health`. If only the first works, switch **both** to `127.0.0.1` — browse to `http://127.0.0.1:5173` **and** set `VITE_API_BASE_URL=http://127.0.0.1:8000`. See the warning below about changing only one. |
| Login succeeds, then every request is 401 and you bounce to `/login` | The page host and the API host differ (`localhost:5173` calling `127.0.0.1:8000`, or the reverse). Session cookies are `SameSite=Strict`, and browsers treat `localhost` and `127.0.0.1` as **different sites**, so the cookie is silently withheld | make them match: both `localhost`, or both `127.0.0.1`. Never one of each. |
| "Could not reach the server", and the console names CORS | wrong origin (a different port, or `127.0.0.1` when only `localhost` is allowed) | use `http://localhost:5173`, or add the origin to `CORS_ALLOWED_ORIGINS` |
| Console shows a CORS error **and** a 500 | not a CORS problem — an unhandled server error carries no CORS headers, so the browser mislabels it. Check the backend terminal for the real traceback | usually a missing `JWT_SECRET` (step 2) or an un-migrated database (step 5) |
| `JWT_SECRET is still the placeholder` | step 2's secret generation skipped | run it |
| Every scan returns `no_alert_on_record` | registry empty | step 5's seed |
| `Refusing to run tests against database 'aushadhcheck'` | `pytest` pointed at the dev DB | `createdb aushadhcheck_test` |
| Photo scans fail with "That check could not be completed", but `:8001/health` says `ok` | ml-service started with the **wrong interpreter** — `/health` answers before the OCR models load, by design, so it reports healthy while unable to read anything | check `http://localhost:8001/ready`, not `/health`. It names the missing module (typically `No module named 'cv2'`). Restart with `cd ml-service && .venv/bin/python -m uvicorn app.main:app --port 8001` — the `.venv/bin/python -m` form matters, since bare `uvicorn` takes whichever is first on `PATH` |
| Recalled screen shows no "What that means" row | `OPENROUTER_API_KEY` unset, the reason is not cached, or the model missed the 1.2s budget | expected and harmless. To fix: set the key, start Redis, and run `scripts/warm_explanations.py` |

### Browsing the database

```bash
psql -d aushadhcheck -c "\dt"
```

`\d users` describes one table, `\q` quits. For a GUI, **pgAdmin** ships with the Windows
PostgreSQL installer; TablePlus and DBeaver also work. Connect to `localhost:5432`,
database `aushadhcheck`.

`verification_logs` holds scan history — health-adjacent personal data under the DPDP Act.
Fine to browse on local dev data; never paste it into a screenshot or a shared channel
once there are real users (§3.9).

**Docker is parked** as the daily loop — the Dockerfiles and compose files are written and
verified, but the native path above is what we use. See [docs/DOCKER.md](docs/DOCKER.md),
which also records three dependency traps worth knowing about.

---

## Checks

Run these before opening a PR — CI runs the same commands.

```bash
cd frontend && npm run format:check && npm run lint && npm run typecheck && npm run test && npm run build
```

```bash
cd backend && ruff check . && black --check . && pytest -q
```

Install the pre-commit hooks once per clone:

```bash
pip install pre-commit && pre-commit install
```

---

## Layout

Four services, each a top-level folder with its own `requirements*.txt` or
`package.json`. Production: **Vercel** (frontend) · **Render** (backend,
ml-service) · **Supabase** (Postgres). See [docs/DEPLOY.md](docs/DEPLOY.md).

```
frontend/              React + TypeScript + Tailwind v4 (Vite) — deployed on Vercel
  src/pages/           one folder per route (Scan, ScanResult, pharmacy/, admin/ …)
  src/components/      capture/ (camera) · result/ (verdict zones) · layout/ · ui/
  src/api/             typed client — every request goes through client.ts
  src/styles/index.css design tokens, the only hand-written CSS

backend/               FastAPI — deployed on Render
  app/routers/         HTTP only
  app/services/        business logic (the verdict lives in verification_service.py)
  app/repositories/    every database query — owner filters live here
  alembic/versions/    schema migrations — the only way the schema changes
  scripts/             operator CLIs: seeding, demo triggers, diagnostics
  data/cdsco/          the committed CDSCO feed the registry is seeded from

ml-service/            reads medicine photos — deployed on Render
  app/ocr/             engine_select.py picks one of:
                         field_extraction.py  RapidOCR + rules     (ocr-rules)
                         llm.py               RapidOCR + Qwen LLM  (ocr-llm)
                         hybrid.py            rules + LLM for drug name (ocr-hybrid, default)
  app/anomaly/         packaging observations (logo, text alignment) — never verdicts
  data/                12 ground-truth photos + brand logos
  scripts/             ocr_accuracy.py (the accuracy number) · demo_ocr.py · demo_llm.py

ingestion/             fetches the CDSCO feed — run monthly by .github/workflows/ingest-cron.yml
  app/scraper/         cdsco_client.py — one client against CDSCO's JSON endpoint
  exploration/         the probe that discovered that endpoint (provenance only)

docs/                  spec (Work Breakdown), API contract, deploy and Docker notes
```

Running it all locally: `docker compose up --build`, or natively per **Quick start** above.

---

## Conventions

- Conventional commits (`feat:`, `fix:`, `chore:`, `docs:`).
- Branches: `feat/<layer>-<short-desc>`, e.g. `feat/l1-pdf-table-parser`.
- One PR per logical change. PRs touching auth, upload, or the verification path need a
  second reviewer.
- The pre-merge checklist is CLAUDE.md §6.

---

## Deviations from the §1 tree

Recorded here so nobody has to rediscover them.

| Decision                                                                | Why                                                                                                                                                                             |
| ----------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Tailwind v4, tokens in `src/styles/index.css`**                       | v4 is CSS-first. `tailwind.config.js` is kept as a signpost only; the `verdict-*` colours required by I2 live in the `@theme` block.                                             |
| **TypeScript pinned to 5.9.3, not the latest 7.x**                      | `typescript-eslint` peers `typescript >=4.8.4 <6.1.0`. TS 7 would break linting.                                                                                                |
| **`requirements-dev.txt` per Python service**                           | Keeps pytest/ruff/black out of the runtime images.                                                                                                                              |
| **Added `frontend/eslint.config.js`, `.prettierrc.json`, `nginx.conf`** | Needed for `npm run lint`/`format`; `nginx.conf` serves the frontend when it runs as a container. |
| **Added `.pre-commit-config.yaml`**                                     | §1 requires pre-commit hooks but does not name the file.                                                                                                                         |
| **P22 and P4 split into one folder per route**                          | `pages/` now has 27 folders matching 27 routes, rather than 22 matching P-numbers.                                                                                               |
| **`paddlepaddle` pinned to 3.2.2, `numpy` to 2.3.5**                    | 3.3.1 ships no arm64 wheel; `paddlex` caps numpy below 2.4. See [docs/DOCKER.md](docs/DOCKER.md).                                                                                |
| **PostgreSQL, not MongoDB**                                             | Team decision, 2026-08-21. Gives real full-text search for P11 and proper joins for the P7 State B aggregations. `CLAUDE.md` is updated; the work breakdown's §3 "Collections" is not yet.  |
| **CI builds no Docker images**                                           | Removed while the project runs natively. The Dockerfiles still work — see [docs/DOCKER.md](docs/DOCKER.md).                                                                       |
| **Added `setup.sh`**                                                    | One-command onboarding, replacing the `docker compose up` path. |
| **Direct CDSCO JSON API, not PDF parsing**                              | `cdscoonline.gov.in/CDSCO/filteredNsqDrugTable` returns JSON for Jan-2019–present via a session + GET, so the PDF parser was never built. |
| **Vercel + Render + Supabase, not EC2**                                 | The EC2/nginx/certbot path (`infra/`, `docker-compose.prod.yml`) was removed; it is in git history if ever needed. |

---

## Data source

Alert data is derived from published [CDSCO](https://cdsco.gov.in) NSQ reports, fetched
directly from the `filteredNsqDrugTable` JSON endpoint (Jan-2019 to present). Every
registry record carries the source API query (month/source/tab parameters) and fetch
timestamp, so any claim this app makes can be traced back to when and how it was
retrieved.

AushadhCheck is an informational tool. It does not give medical advice and is not a
substitute for regulatory or clinical judgement.
