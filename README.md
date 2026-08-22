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

**Team:** Codyssey (SIH26_89) · HealthTech (CV & NLP) · Software Edition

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
cp .env.example .env
No Docker needed. One command:

```bash
./setup.sh
```

That checks prerequisites, creates `.env` with a generated `JWT_SECRET`, installs the
frontend, and creates a virtualenv per Python service. Safe to re-run.

Prerequisites it will tell you about if missing:

```bash
brew install node python@3.12 libmagic postgresql@17
```

Python **3.12** specifically — `pandas` needs ≥3.11, `numpy` needs ≥3.12, and the pinned
wheel set is verified against cp312.

Then start Postgres and set `DATABASE_URL` in `.env`. Easiest is the container — unlike
MongoDB, Postgres runs fine on Docker Desktop:

```bash
docker compose up -d postgres redis
```

Or run Postgres natively with `brew services start postgresql@17` and point `DATABASE_URL`
at it.

### Running it

```bash
cd frontend && npm run dev
```

```bash
cd backend && source .venv/bin/activate && uvicorn app.main:app --reload
```

Frontend on http://localhost:5173, backend health on http://localhost:8000/health.

Other setup modes:

```bash
./setup.sh --frontend    # frontend only
./setup.sh --ml          # also ml-service (heavy: torch + paddle, several GB)
```

`ml-service` is skipped by default — only the L3 owner needs it, and it is late in the
build order.

**Docker is parked.** The Dockerfiles and compose files are written and verified but are
not part of the daily loop. See [docs/DOCKER.md](docs/DOCKER.md) — it also records three
dependency traps worth knowing about.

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

```
frontend/     React + TypeScript + Tailwind v4 (Vite)
backend/      FastAPI — routers/ -> services/ -> repositories/
ml-service/   PaddleOCR, YOLOv8, embeddings. Assists extraction and matching only.
ingestion/    CDSCO JSON API fetch -> normalise -> validate -> load
              (exploration/ = discovery scripts, legacy_pdf_parser/ = unused, see docs)
infra/         nginx reverse proxy, certbot, operational scripts
docs/         specification and L7 evidence
```

Layer map, page specifications (P1–P22), and build order are in the work breakdown.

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
| **Added `frontend/eslint.config.js`, `.prettierrc.json`, `nginx.conf`** | Needed for `npm run lint`/`format`, and the frontend build context cannot reach `infra/`. `infra/nginx/nginx.conf` remains the edge reverse proxy.                               |
| **Added `.pre-commit-config.yaml`**                                     | §1 requires pre-commit hooks but does not name the file.                                                                                                                         |
| **P22 and P4 split into one folder per route**                          | `pages/` now has 27 folders matching 27 routes, rather than 22 matching P-numbers.                                                                                               |
| **`paddlepaddle` pinned to 3.2.2, `numpy` to 2.3.5**                    | 3.3.1 ships no arm64 wheel; `paddlex` caps numpy below 2.4. See [docs/DOCKER.md](docs/DOCKER.md).                                                                                |
| **PostgreSQL, not MongoDB**                                             | Team decision, 2026-08-21. Gives real full-text search for P11 and proper joins for the P7 State B aggregations. `CLAUDE.md` is updated; the work breakdown's §3 "Collections" is not yet.  |
| **CI builds no Docker images**                                           | Removed while the project runs natively. The Dockerfiles still work — see [docs/DOCKER.md](docs/DOCKER.md).                                                                       |
| **Added `setup.sh`**                                                    | One-command onboarding, replacing the `docker compose up` path.

| **Direct CDSCO JSON API, not PDF parsing**                              | `cdscoonline.gov.in/CDSCO/filteredNsqDrugTable` returns JSON for Jan-2019–present via a session + GET. PDF table extraction is unimplemented; see `ingestion/legacy_pdf_parser/README.md`. |                                                                                                                  |

---

## Data source

Alert data is derived from published [CDSCO](https://cdsco.gov.in) NSQ reports, fetched
directly from the `filteredNsqDrugTable` JSON endpoint (Jan-2019 to present). Every
registry record carries the source API query (month/source/tab parameters) and fetch
timestamp, so any claim this app makes can be traced back to when and how it was
retrieved.

AushadhCheck is an informational tool. It does not give medical advice and is not a
substitute for regulatory or clinical judgement.
