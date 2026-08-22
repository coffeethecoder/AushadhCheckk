# AushadhCheck — Complete Work Breakdown

**Team:** Codyssey (SIH26_89) · **Domain:** HealthTech (CV & NLP) · **Category:** Software Edition

**v2 — revised after Round 1 evaluation.** Five changes: P7 State B rebuilt as a six-zone risk-context page (§8); three registry aggregation endpoints added (§5); `/scan/verify` returns enriched State B data in one payload (§5); L7 evidence promoted from polish to blocking deliverable (§9); entity reconciliation and the State B rebuild pulled forward into Phase 3 (§10). Ingestion source changed from PDF parsing to the CDSCO JSON API — see §2. Everything else stands.

---

## 0. System Overview

AushadhCheck is a **delivery and lookup layer** over CDSCO's NSQ recall data. It has four independent moving parts that meet at a single API:

```
CDSCO PDFs ──▶ Ingestion Pipeline ──▶ Batch Registry (PostgreSQL)
                                            │
Medicine strip ──▶ Capture ──▶ OCR ──▶ Verification Engine ──▶ Result
                                            │
                                       Scan Records ──▶ Alert Engine ──▶ Notifications
```

**Non-negotiable architectural rule:** the recall verdict is a deterministic registry lookup. No LLM, no ML model, and no fuzzy score decides whether a batch is recalled. ML assists *matching* and *extraction* only.

**Layer map**

| Layer | Name | Owns |
|---|---|---|
| L0 | Infrastructure & DevOps | Docker, EC2, CI/CD, HTTPS, env config |
| L1 | Ingestion Pipeline | CDSCO PDF fetch, parse, validate, load |
| L2 | Data & Registry | PostgreSQL schema, indexes, Alembic migrations |
| L3 | CV & ML Services | OCR, preprocessing, YOLO, embeddings, fuzzy match |
| L4 | Backend API | Auth, scan, verify, inventory, admin endpoints |
| L5 | Alerts & Notification | Backward channel, re-check job, delivery |
| L6 | Frontend | All pages, capture UX, offline cache, i18n |
| L7 | Evidence & QA | Test sets, accuracy reporting, latency benchmarks |

---

## 1. L0 — Infrastructure & DevOps

### Tasks

**Repository structure**

```
aushadhcheck/
├── AGENTS.md                      # agent rules (Antigravity)
├── CLAUDE.md                      # agent rules (Claude Code)
├── README.md
├── docker-compose.yml             # local dev: all services + postgres + redis
├── docker-compose.prod.yml
├── .env.example                   # every var documented, no real values
├── .gitignore                     # .env, __pycache__, node_modules, models/
│
├── docs/
│   ├── AushadhCheck_Work_Breakdown.md
│   ├── Round2_Response.md         # State B spec + deck plan
│   ├── api-contract.md
│   └── evidence/                  # L7 results tables, failure modes
│
├── frontend/
│   ├── Dockerfile                 # multi-stage: build → nginx
│   ├── index.html
│   ├── package.json
│   ├── tailwind.config.js         # design tokens incl. verdict-* colours
│   ├── tsconfig.json
│   ├── vite.config.ts
│   ├── public/
│   │   ├── manifest.json
│   │   └── service-worker.js      # offline cache
│   └── src/
│       ├── main.tsx
│       ├── App.tsx
│       ├── api/                   # typed client, one file per resource
│       │   ├── client.ts          # base fetch, auth interceptor
│       │   ├── auth.ts  scan.ts  registry.ts  alerts.ts  inventory.ts  admin.ts
│       │   └── types.ts           # shared response types
│       ├── components/
│       │   ├── ui/                # Button, Card, Table, Badge, Modal
│       │   ├── capture/           # CameraView, QualityGate, OverlayGuide, UploadZone
│       │   ├── result/            # VerdictBanner, ManufacturerProfile,
│       │   │                      #   DrugHistory, PackagingChecks,
│       │   │                      #   MonitoringCard, LimitsPanel
│       │   └── layout/            # Header, Nav, AlertBell, Footer
│       ├── pages/                 # one folder per P-number in §8
│       │   ├── Landing/  Login/  Register/  ForgotPassword/
│       │   ├── Scan/  ScanConfirm/  ScanResult/
│       │   ├── History/  Alerts/  BatchDetail/  RegistrySearch/
│       │   ├── pharmacy/          # Dashboard, Inventory, BulkCheck, Flagged
│       │   ├── admin/             # Dashboard, ReviewQueue, IngestRuns, Registry
│       │   └── Settings/  About/  NotFound/
│       ├── contexts/              # AuthContext, LanguageContext, OfflineContext
│       ├── hooks/                 # useCamera, useQualityGate, useOfflineCache
│       ├── routes/                # router config, RoleGuard
│       ├── i18n/
│       │   ├── config.ts
│       │   └── locales/           # en.json, hi.json, mr.json
│       ├── lib/                   # imageResize, blurDetect, idb, format
│       └── styles/index.css       # Tailwind directives + token layer only
│
├── backend/
│   ├── Dockerfile
│   ├── requirements.txt           # pinned
│   ├── pyproject.toml             # ruff + black config
│   └── app/
│       ├── main.py                # FastAPI app, middleware, CORS, headers
│       ├── config.py              # pydantic-settings, env only
│       ├── db.py                  # async engine + session factory
│       ├── routers/               # HTTP layer only — no SQL/ORM queries here
│       │   ├── auth.py  scan.py  registry.py  alerts.py
│       │   ├── inventory.py  explain.py  admin.py  health.py
│       ├── services/              # business logic
│       │   ├── auth_service.py
│       │   ├── verification_service.py   # ← invariant I1 lives here
│       │   ├── profile_service.py        # manufacturer/drug aggregations
│       │   ├── alert_service.py          # backward channel
│       │   ├── inventory_service.py  explain_service.py
│       ├── repositories/          # all database access
│       │   ├── user_repo.py  batch_repo.py  scan_repo.py
│       │   ├── alert_repo.py  review_repo.py  inventory_repo.py
│       ├── schemas/               # pydantic request/response models
│       ├── core/
│       │   ├── security.py        # argon2, jwt, token rotation
│       │   ├── deps.py            # get_current_user, require_role
│       │   ├── upload.py          # magic bytes, re-encode, EXIF strip
│       │   ├── rate_limit.py  exceptions.py  cache.py
│       ├── clients/               # ml_client.py, openrouter_client.py
│       └── tests/
│           ├── test_auth.py  test_verification.py  test_upload_security.py
│           └── test_idor.py       # ownership filter regression tests
│
├── ml-service/
│   ├── Dockerfile                 # heavy: paddle, torch, opencv
│   ├── requirements.txt
│   ├── models/                    # gitignored — mounted volume
│   ├── data/
│   │   ├── brands/                # YOLO reference logos
│   │   └── drug_dictionary.txt    # spell validation
│   └── app/
│       ├── main.py                # /ml/preprocess /ocr /reconcile /anomalies /pipeline
│       ├── preprocessing/         # orient, deskew, glare, threshold, denoise
│       ├── quality/               # blur, exposure, glare gate
│       ├── ocr/                   # paddle wrapper, field extraction, patterns
│       ├── reconciliation/        # rapidfuzz shortlist → embedding rerank
│       ├── anomaly/               # yolo logo geometry, text validation
│       └── tests/
│
├── ingestion/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── samples/                   # real CDSCO PDFs — read before parsing
│   ├── raw/                       # immutable downloaded PDFs (gitignored)
│   └── app/
│       ├── main.py                # cron entrypoint
│       ├── scraper/               # cdsco discovery, downloader + allowlist
│       ├── parser/                # pymupdf tables, multipage, layout handling
│       ├── normalise/             # batch, dates, manufacturer, drug
│       ├── validate/              # pydantic row schema, sanity checks
│       ├── llm_fallback/          # openrouter, delimited prompt, schema check
│       ├── loader/                # registry commit, review queue, ingest run
│       └── tests/
│
├── infra/
│   ├── nginx/nginx.conf           # reverse proxy, security headers
│   ├── scripts/                   # seed.py, backup.sh, restore.sh, init_indexes.py
│   └── certbot/
│
└── .github/workflows/
    ├── ci.yml                     # lint → test → audit → build
    ├── deploy.yml
    └── ingest-cron.yml
```

- Branch protection on `main`; PR-based workflow
- Shared `.env.example` with every required variable documented
- Pre-commit hooks: linting (ESLint/Prettier for JS, Ruff/Black for Python)

**Containerisation**
- `Dockerfile` for frontend (multi-stage: build → nginx serve)
- `Dockerfile` for FastAPI backend
- `Dockerfile` for ML service (heavier image — PaddleOCR, YOLO, torch)
- `Dockerfile` for ingestion worker
- `docker-compose.yml` for local dev: all services + PostgreSQL + Redis
- `docker-compose.prod.yml` for EC2

**Deployment**
- AWS EC2 instance provisioning, security groups (80/443 open, 22 restricted)
- Nginx reverse proxy config, routing `/api` → backend, `/` → frontend
- **HTTPS via Let's Encrypt / Certbot — mandatory.** `getUserMedia` will not initialise without it; the camera silently fails on the demo laptop otherwise.
- Managed PostgreSQL (RDS, preferred over self-hosted for demo reliability) or containerised Postgres with a volume
- Persistent volume for model weights so they aren't re-downloaded on every deploy

**CI/CD**
- GitHub Actions: lint → test → build images → push → deploy on merge to `main`
- Separate workflow for the ingestion cron job
- Build-time environment injection for frontend API base URL

**Observability**
- Structured JSON logging across all services
- `/health` endpoint per service
- Error tracking (Sentry free tier or simple log aggregation)
- Basic request latency logging for the `<2s` claim

### Deliverables
- One-command local spin-up (`docker compose up`)
- Live HTTPS URL
- Green CI pipeline

---

## 2. L1 — Ingestion Pipeline

This is what makes the project real. Everything downstream is worthless if the registry is empty or wrong.

> **Updated 2026-08-22.** `cdscoonline.gov.in/CDSCO/filteredNsqDrugTable` returns
> structured JSON for Jan-2019–present via a plain session + GET, covering the full
> ingestion window without PDF table extraction. The PDF scraping/parsing tasks below
> describe the original plan and are **not implemented** — see
> `ingestion/legacy_pdf_parser/README.md`. Normalisation, validation, and the review
> queue still apply to the JSON path unchanged.

### Tasks

**Source acquisition**
- Scraper for CDSCO NSQ notifications listing page — discover new monthly PDF URLs
- Scraper for the CDSCO consumer NSQ alerts page
- Download + store raw PDFs (immutable archive — never re-download for reprocessing)
- Checksum each PDF; skip if already ingested
- Handle State Drug Control PDFs where format differs (stretch goal — flag as separate source type)

**Deterministic parsing (PyMuPDF)**
- Table detection and extraction from NSQ PDFs
- Column mapping: S.No, Drug Name, Batch No., Mfg Date, Exp Date, Manufacturer, Label Claim, Reason for NSQ, Tested By / Lab
- Handle multi-page tables with repeated headers
- Handle merged cells and wrapped text within cells
- Handle rotated/landscape pages

**Normalisation**
- Batch number normalisation: strip whitespace, unify case, handle `O`/`0` and `I`/`1` ambiguity by storing a canonical *and* a search-normalised form
- Date parsing across formats (`MM/YYYY`, `MM-YY`, `Jan-2025`, etc.)
- Manufacturer name normalisation: strip suffixes (Pvt, Ltd, Pharmaceuticals, Industries), unify punctuation
- Drug name normalisation: separate brand from salt/strength where possible

**Validation layer**
- Per-row schema validation (Pydantic model)
- Required-field checks: a row with no batch number is unusable → reject
- Sanity checks: expiry after manufacture, plausible date ranges, batch number character-set check
- Rows failing validation **never enter the registry** — they go to the review queue

**LLM fallback (OpenRouter)**
- Trigger condition: deterministic parser returns zero rows, or >30% of rows fail validation → layout has changed
- Send page text (never the whole document blindly — chunk by page) with a strict JSON-schema prompt
- Parse response, run the *same* validation layer on the output
- **All LLM-extracted rows land in the review queue with `source: llm_fallback` — never auto-committed**
- Log token usage and cost per run
- Hard timeout + retry limit; fall back to "manual review required" alert if it fails

**Review queue**
- Failed/uncertain rows written to a `review_queue` collection with the raw text, page number, source PDF, and failure reason
- Admin approve / edit / reject actions promote a row into the registry
- Bulk approve for rows that failed on one non-critical field

**Scheduling**
- Cron-driven monthly run (not agentic — predictable and demo-safe)
- Manual "run now" trigger from admin panel for the demo
- `IngestRun` record per execution: start time, PDFs processed, rows added, rows queued, rows rejected, duration, errors

### Deliverables
- Populated registry from all available CDSCO NSQ PDFs
- Ingestion run history visible in admin
- Documented parse success rate per PDF

---

## 3. L2 — Data & Registry

> **STALE — 2026-08-21.** This section describes MongoDB collections. The project moved to
> **PostgreSQL**; see `CLAUDE.md` §3.3 and §3.9 for the updated security rules and the
> README's deviations table for the decision. The shapes below are still the right *fields*
> and the right *relationships* — treat them as the data model, and translate to tables,
> foreign keys, enum types and indexes when L2 is built. Redesigning this into a relational
> schema is real design work and has not been done yet.

### Collections

**`users`**
```
_id, email, phone, password_hash, role: [patient|pharmacist|admin],
name, pharmacy_name?, pharmacy_license?, language_pref,
notification_prefs: {email, push, in_app},
created_at, last_login
```

**`batch_records`** — the registry
```
_id, batch_number, batch_number_normalised,
drug_name, drug_name_normalised, manufacturer, manufacturer_normalised,
label_claim, mfg_date, exp_date,
nsq_reason, tested_by_lab, alert_type: [nsq|recall|spurious],
source_api_query, source_fetched_at,
ingest_run_id, extraction_method: [deterministic|llm_fallback|manual],
verified_by_admin: bool, published_date, created_at
```
Indexes: `batch_number_normalised` (primary lookup), compound `(batch_number_normalised, manufacturer_normalised)`, text index on drug name, `published_date`

**`scans`** — every scan is a registration
```
_id, user_id?, session_id (for anonymous),
input_method: [camera|upload|manual],
image_url?, ocr_raw_text, ocr_confidence,
extracted: {batch, drug, manufacturer},
user_corrected: {batch, drug, manufacturer},
verdict: [recalled|no_alert_on_record|not_in_registry],
matched_batch_id?, match_score,
anomaly_flags: [], latency_ms, created_at, location?
```
Indexes: `user_id`, `extracted.batch` normalised, `created_at`

> Provenance is per-API-fetch, not per-PDF: `source_api_query` records the query hit
> (e.g. `month=Jan-2024&source=All&tab=nsq`), `source_fetched_at` the timestamp. There
> is no page number or document hash — the source is a live query, not a static file.

**`alerts`** — backward channel
```
_id, user_id, scan_id, batch_record_id,
triggered_by_ingest_run, status: [pending|sent|read|dismissed],
channel, sent_at, read_at, created_at
```

**`review_queue`**
```
_id, ingest_run_id, source_pdf, page_number, raw_text,
proposed_row: {}, failure_reason, extraction_method,
status: [pending|approved|rejected|edited],
reviewed_by, reviewed_at, created_at
```

**`ingest_runs`**
```
_id, started_at, completed_at, status, pdfs_discovered, pdfs_processed,
rows_extracted, rows_committed, rows_queued, rows_rejected,
llm_fallback_used, llm_tokens, errors: []
```

**`inventory`** — pharmacist stock
```
_id, pharmacy_user_id, batch_number, drug_name, manufacturer,
quantity, added_via: [manual|csv|scan], last_checked_at,
status: [clear|flagged|unverified], created_at
```

**`manufacturers`** — reference for entity reconciliation
```
_id, canonical_name, aliases: [], embedding: [float], logo_reference?
```

### Tasks
- Schema definition (Pydantic models mirrored in code)
- Index creation script — run at startup, idempotent
- Seed script for demo data
- Backup/export script for the registry (judges may ask about data durability)

---

## 4. L3 — CV & ML Services

Run as a **separate service** from the main API. Model loading is slow and memory-heavy; you don't want it blocking auth requests.

### Tasks

**Image preprocessing (OpenCV)**
- Auto-orientation correction (EXIF + detected text angle)
- Perspective correction / deskew for angled strip photos
- Glare detection and reduction — foil strips are highly reflective, this is the single biggest OCR failure cause
- Adaptive thresholding and contrast enhancement for low-light counter photos
- Denoising
- Resize to OCR-optimal resolution
- Return a preprocessing quality score alongside the processed image

**Quality gating (runs client-side first, server-side as backstop)**
- Laplacian variance for blur detection
- Brightness/histogram check for over- and under-exposure
- Glare hotspot detection
- Reject with a specific reason, not a generic failure — "too blurry", "glare on batch area", "move closer"

**OCR (PaddleOCR)**
- Text detection + recognition on the preprocessed image
- Per-token confidence scores returned
- Bounding boxes preserved for UI overlay highlighting
- Multi-language model config (English + Devanagari — Indian strips often carry both)

**Field extraction from OCR text**
- Regex + heuristic patterns for batch number (`B.No`, `Batch`, `LOT`, `B/N` prefixes and common formats)
- Date pattern extraction for MFG/EXP
- Manufacturer identification — usually the largest text block or near "Mfd by"
- Drug name extraction
- Return each field with a confidence score, marking low-confidence fields for mandatory user confirmation

**Entity reconciliation**
- Sentence-transformer embeddings for manufacturer and drug names
- RapidFuzz string similarity as a fast first pass
- Two-stage: fuzzy shortlist → embedding similarity rerank
- Configurable threshold; below threshold → treat as no match, never guess
- Match score exposed in the response and shown in the UI

**Packaging anomaly detection (YOLOv8)**
- Logo detection and geometry checks: aspect ratio, position relative to text blocks, colour profile
- Training data scoped to a **small set of high-volume brands you can photograph yourself** — do not claim general counterfeit detection
- Output is a **list of anomaly indicators with confidence**, not a genuine/fake verdict
- NLP/spell validation on label text: dictionary check against known drug names and manufacturer names for the misspellings typical of counterfeits
- Every anomaly output must be phrased as an observation, never a conclusion

**Service interface**
- `POST /ml/preprocess` → quality score + processed image
- `POST /ml/ocr` → text, fields, confidences, boxes
- `POST /ml/reconcile` → best match + score
- `POST /ml/anomalies` → flag list
- `POST /ml/pipeline` → single call running the whole chain (used by the app; the individual ones are for debugging and the demo)

---

## 5. L4 — Backend API (FastAPI)

### Auth
- `POST /auth/register` — patient or pharmacist, role-specific fields
- `POST /auth/login` → JWT access + refresh
- `POST /auth/refresh`
- `POST /auth/logout`
- `GET /auth/me`
- `PATCH /auth/me` — profile, language, notification prefs
- Password hashing (bcrypt/argon2), rate limiting on login
- Role-based dependency guards: `require_role("pharmacist")`, `require_role("admin")`

### Scan & verify
- `POST /scan/image` — multipart upload → ML pipeline → returns extracted fields for confirmation (does **not** verify yet)
- `POST /scan/verify` — takes confirmed fields → deterministic registry lookup → verdict
- `POST /scan/manual` — batch number only, skips ML entirely
- `GET /scan/history` — paginated, filterable by verdict
- `GET /scan/{id}` — full detail
- `DELETE /scan/{id}`

**Verification logic — explicit and auditable**
1. Normalise input batch number
2. Exact match on `batch_number_normalised` → if hit, confirm manufacturer/drug via reconciliation → verdict `recalled`
3. No exact batch match → verdict `no_alert_on_record`, with explicit copy that this is not a safety guarantee
4. Batch format unparseable or nonsensical → verdict `not_in_registry`
5. Attach anomaly flags separately from the verdict — never merged into it

**Enriched `no_alert_on_record` response.** When the verdict is State B, `/scan/verify` returns `manufacturer_profile`, `drug_profile`, `coverage`, and `packaging_checks` in the **same** response. The frontend renders all six State B zones from one payload — no follow-up round trips, so the `<2s` target survives the enrichment.

### Registry
- `GET /batches/search` — query by batch/drug/manufacturer, paginated
- `GET /batches/{id}` — full record with source PDF link and page
- `GET /batches/recent` — latest published alerts
- `GET /batches/stats` — counts for dashboards

**Aggregation endpoints (State B risk context).** All three compute from `batch_records` — no new data source. Cache in Redis keyed on ingest run ID; they change only on ingest.
- `GET /registry/manufacturer/{normalised_name}/profile` → canonical name, alert count, covered period, drugs affected, chronological alert list
- `GET /registry/drug/{normalised_name}/profile` → alert count, distinct manufacturer count, reason distribution, most common finding, since-date
- `GET /registry/coverage` → total batch records, total alerts ingested, last ingest date, earliest alert date, monitored batch count

### Alerts
- `GET /alerts` — user's alerts, unread first
- `PATCH /alerts/{id}/read`
- `PATCH /alerts/{id}/dismiss`
- `GET /alerts/unread-count`

### Inventory (pharmacist)
- `POST /inventory` — add single item
- `POST /inventory/bulk` — CSV upload, returns per-row parse result
- `GET /inventory` — list with status filters
- `PATCH /inventory/{id}`
- `DELETE /inventory/{id}`
- `POST /inventory/check-all` — run every item against the registry, return flagged set
- `GET /inventory/flagged`

### Explanation & i18n
- `POST /explain` — takes an NSQ reason + drug context → plain-language explanation via OpenRouter, in the user's language
- Cache explanations by `(nsq_reason, language)` — the same reasons recur constantly, so this is cheap and fast
- Strict system prompt: explain the finding only, never advise on whether to take the medicine, always end with a direction to consult a pharmacist or doctor

### Admin
- `GET /admin/review-queue` — paginated, filterable
- `POST /admin/review/{id}/approve`
- `POST /admin/review/{id}/reject`
- `PATCH /admin/review/{id}` — edit then approve
- `POST /admin/review/bulk-approve`
- `GET /admin/ingest-runs` — history
- `POST /admin/ingest/trigger` — manual run for the demo
- `GET /admin/stats` — registry size, scan volume, alert delivery, parse accuracy

### Cross-cutting
- Global exception handler returning consistent error shape
- Request/response Pydantic models for every endpoint
- CORS config
- Rate limiting on ML-heavy endpoints
- Auto-generated OpenAPI docs at `/docs` (free with FastAPI — show this to judges)

---

## 6. L5 — Alerts & Notification (Backward Channel)

**This is the differentiator. Give it real engineering, not a stub.**

### Tasks

**Re-check job**
- Triggered automatically at the end of every successful ingest run
- For each newly committed `batch_record`, query all `scans` for matching normalised batch numbers
- Also match on `(drug + manufacturer)` where batch is a near-match, flagged as a lower-confidence alert
- Deduplicate: one alert per user per batch, ever
- Create `alert` documents for every affected user

**Delivery**
- In-app notification (always — this is the baseline and always works in a demo)
- Web Push via service worker for browsers that support it
- Email fallback (SMTP or a free tier provider)
- Respect per-user notification preferences
- Alert content in the user's chosen language, with the plain-language explanation attached

**Pharmacist variant**
- Inventory items are re-checked on the same trigger
- Pharmacist gets an aggregated alert: "3 items in your inventory are now flagged" rather than three separate ones

**Demo affordance**
- Admin can trigger a synthetic ingest that injects a known batch, proving the backward channel end to end on stage in under a minute. Build this deliberately — it is the single most persuasive thing you can show.

---

## 7. L6 — Frontend (React + Tailwind)

### Cross-cutting frontend tasks

**Foundation**
- Vite + React + TypeScript setup
- Tailwind config with a defined design token set — colours, spacing scale, type scale. Pick a restrained palette; a health/regulatory product should look institutional, not startup-playful.
- Routing (React Router) with role-based route guards
- Auth context + token refresh interceptor
- API client layer with typed responses
- Global error boundary and toast system
- Loading skeletons for every async view — never a bare spinner on the result page

**Capture subsystem** *(the highest-risk frontend work — start early)*
- `getUserMedia` live preview with rear-camera preference (`facingMode: environment`)
- Overlay guide box directing the user to align the batch/expiry panel
- Real-time client-side quality gating: blur, glare, brightness — with live feedback text
- Capture button disabled until quality thresholds pass
- Client-side downscale to ~1600px long edge before upload
- Graceful fallback chain: live camera → `<input type="file" accept="image/*" capture="environment">` → plain file upload → manual entry
- Permission-denied and no-camera states handled explicitly with a clear path forward

**Offline & resilience**
- Service worker registration
- Cache the most recent N batch records (or a bloom filter of batch hashes for a compact offline check) in IndexedDB
- Offline banner; manual entry works offline against the cache
- Queue scans made offline, sync when connection returns
- Clear UI distinction between an online authoritative result and an offline cached result

**Internationalisation**
- i18n framework (react-i18next)
- English + Hindi at minimum, structure supporting more
- Language switcher in header and settings
- All result copy, especially the "no alert on record" disclaimer, professionally worded in every language

**Accessibility & responsiveness**
- Mobile-first; the patient flow is phone-primary
- The pharmacist dashboard is desktop-primary — treat it as a different layout, not a stretched mobile view
- Large tap targets (pharmacy counter, one-handed use)
- Semantic HTML, keyboard navigation, ARIA labels on the verdict banner
- High-contrast result colours that survive a projector

---

## 8. Complete Page Specifications

### **P1 — Landing / Home** `/`
**Purpose:** explain the product in ten seconds and route the user into a scan.

- Hero: one-line value statement + primary "Scan a medicine" CTA
- Live counters pulled from `/batches/stats`: batches in registry, alerts published, scans performed
- Three-step "how it works" strip
- Recent public alerts feed (latest CDSCO NSQ entries) — proves the registry is live
- Role split: "I'm a patient" / "I'm a pharmacist" entry points
- Footer: data source attribution to CDSCO, disclaimer, references
- **Guest scanning allowed** — do not gate the core flow behind signup; conversion prompt comes after the result

---

### **P2 — Register** `/register`
- Role selector (patient / pharmacist) as the first field — it changes the rest of the form
- Patient: name, email or phone, password, language preference
- Pharmacist: adds pharmacy name, drug license number, address
- Inline validation, password strength indicator
- Terms + data-use consent checkbox
- Link to login

### **P3 — Login** `/login`
- Email/phone + password
- "Remember me", forgot-password link
- Error states: wrong credentials, rate-limited, unverified account
- Redirect to the intended destination after login

### **P4 — Forgot / Reset Password** `/forgot-password`, `/reset-password/:token`
- Request form, confirmation state, reset form with token validation

---

### **P5 — Scan** `/scan` ← *the core page*
**Three input modes in one page, switchable via tabs:**

**Camera tab**
- Live video preview filling the viewport
- Overlay guide rectangle with corner markers
- Real-time quality indicator: a status pill reading "Hold steady", "Too dark", "Glare detected", "Ready"
- Capture button, enabled only on "Ready"
- Torch toggle where supported
- Retake / use-photo confirmation step

**Upload tab**
- Drag-and-drop zone + file picker
- Image preview with crop/rotate before submit
- Multi-image support (front and back of strip)
- Client-side size and format validation

**Manual tab**
- Batch number field (primary, autofocused)
- Optional drug name and manufacturer with autocomplete from the registry
- Submit directly to `/scan/manual`
- **This tab must work offline**

**Shared elements**
- Persistent tip strip: how to photograph a strip well
- Processing state with a real progress indication (preprocess → OCR → match), not an indeterminate spinner — the multi-second wait needs to feel accounted for

---

### **P6 — OCR Confirmation** `/scan/confirm`
**Purpose:** the user is the final authority on what the label says. Never verify against unconfirmed OCR.

- Captured image displayed with detected text regions highlighted
- Extracted fields as editable inputs: batch number, drug name, manufacturer, mfg date, exp date
- Per-field confidence indicator; low-confidence fields visually marked and focused first
- Tapping a field highlights its bounding box on the image
- "Looks wrong? Retake photo" secondary action
- Primary CTA: "Verify this batch"
- Batch number is mandatory; everything else optional

---

### **P7 — Verification Result** `/scan/result/:id` ← *the most important page in the product*

**Three visually distinct states. The design must make them impossible to confuse.**

**State A — Recalled** (red, unambiguous)
- Large banner: this batch has a published CDSCO alert
- Matched record: drug, batch, manufacturer, label claim
- NSQ reason, in technical terms
- **Plain-language explanation** of what that reason means, in the user's language
- Testing laboratory, alert publication date
- Link to the source CDSCO PDF, with page number — verifiable, not asserted
- Guidance: stop dispensing / do not consume, consult your pharmacist or doctor, return to point of purchase
- Actions: save to history, share, report to authority

**State B — No alert on record** (amber, deliberately not green) ← *revised after Round 1 evaluation*

> **Why this state carries the most design weight.** CDSCO NSQ alerts cover a small fraction of batches in circulation, so the overwhelming majority of real scans land here. A judge raised this directly: if State B is a shrug, the product is a shrug almost every time it is used. The fix is **not** to soften the wording or restyle it green — Invariant I2 stands. The fix is to make the state *informative*. It currently answers "is there an alert?" with "no". It must answer "what do we actually know about this batch, drug, and manufacturer?" — making it the most information-dense screen in the product.

Six zones, top to bottom:

**Zone 1 — Verdict banner**
- No published alert found for this batch. **This is not a certification of safety.**
- Quantified check line: "Checked batch ABC1234 against 14,320 batch records from 38 CDSCO NSQ alerts · registry updated 12 Aug 2026". The number matters — "we found nothing" reads as failure, "we checked 14,320 records" reads as a completed search.

**Zone 2 — Manufacturer risk profile** *(highest-value addition; computed from the existing registry, no new data source)*
- Canonical manufacturer name, alert count over an explicitly stated covered period, number of distinct drugs affected
- Chronological list of that manufacturer's prior alerts: date, drug, NSQ reason, link to record
- Zero alerts is itself a signal — state it explicitly rather than hiding the zone
- **No risk score or letter grade.** Counts and dates are facts; a grade is an assertion about a named company that we cannot defend from incomplete data. Show the data, let the pharmacist judge.
- Depends on entity reconciliation to map the OCR'd manufacturer to a canonical record — this makes reconciliation load-bearing rather than incidental

**Zone 3 — Drug-level history**
- Alert count for this drug across all manufacturers, since a stated date
- Distinct manufacturer count, most common NSQ finding with its frequency
- Surfaces recurring quality patterns per molecule — invisible in the current system

**Zone 4 — Packaging observations** *(where the CV output surfaces)*
- Show **all** checks run, passed and failed — logo geometry, batch/expiry format, label spelling, print alignment
- A list of passed checks is a legitimate statement about what was examined, not a safety claim
- Quote measured model accuracy and test-set size inline
- Invariant I5 holds: observations with confidence, never a counterfeit determination

**Zone 5 — Monitoring enrollment** *(the backward-channel on-ramp)*
- "CDSCO publishes new alerts monthly. If this batch is ever flagged, you'll be notified — even months from now."
- For guests, this is the primary CTA and the highest-value conversion moment in the app
- For logged-in users, enrollment is automatic and the card confirms it
- Show the live count of batches currently monitored

**Zone 6 — Limits of this check**
- Explicit list of what we cannot detect: untested batches, unreported quality issues, post-manufacture storage damage, state-authority alerts outside our sources
- Closes with direction to a pharmacist or doctor (Invariant I6)

**State C — Not in registry** (grey)
- The batch number could not be matched or parsed
- Possible reasons listed: OCR error, batch not covered by CDSCO NSQ data, unrecognised format
- Actions: retry scan, enter manually, search the registry directly

**Shared across all states**
- Timestamp and latency ("verified in 1.4s") — quietly proves your performance claim
- Registry freshness indicator ("registry updated 12 Aug 2026")
- Related alerts for the same drug or manufacturer

---

### **P8 — Scan History** `/history`
- Chronological list, verdict-coloured entries
- Filters: verdict, date range, drug
- Search by batch number
- Each row expands to the summary; tap through to the full result page
- Bulk delete
- Export to CSV
- Empty state routing to the scan page
- **Note visible to the user:** these scans are monitored against future alerts — this makes the backward channel legible instead of invisible

---

### **P9 — Alerts / Notifications** `/alerts`
- Unread-first list
- Each alert: which of *your* scanned batches is now flagged, when, why
- Direct link to the batch record and the original scan
- Mark read, dismiss, mark all read
- Filter by read/unread
- Empty state explaining how the monitoring works
- Header bell icon with unread badge, present on every authenticated page

---

### **P10 — Batch Record Detail** `/batch/:id`
- Full registry record, all fields
- Source provenance: PDF link, page number, ingest date, extraction method
- If the record came through review, show that it was admin-verified
- Other flagged batches from the same manufacturer
- Public and shareable — this page is a citable artefact

---

### **P11 — Registry Search** `/registry`
- Full-text search across drug, batch, manufacturer
- Filters: date range, manufacturer, alert type, testing lab
- Paginated results table
- Sort by publication date
- Result count and query echo
- Public, no auth needed — reinforces the "publication is not delivery" thesis by *being* the queryable interface CDSCO doesn't provide

---

### **P12 — Pharmacist Dashboard** `/pharmacy`
**Desktop-first layout.**

- Top stat cards: total inventory items, flagged, unverified, last full check
- **Prominent flagged-items panel** — this is what a pharmacist opens the app for
- Recent scans by this pharmacy
- Quick actions: new scan, bulk check, add stock
- Registry freshness indicator
- Recent CDSCO alerts relevant to stocked manufacturers

### **P13 — Inventory Management** `/pharmacy/inventory`
- Table: drug, batch, manufacturer, quantity, status, last checked
- Inline add row
- Edit and delete
- Status filter chips
- Sort on every column
- Bulk select → check, delete, export
- Pagination or virtualised scroll for large stock lists

### **P14 — Bulk Check** `/pharmacy/bulk-check`
- CSV upload with a downloadable template
- Column mapping UI if headers don't match
- Pre-import preview with per-row validation errors
- Run check → progress indicator
- Results split into flagged / clear / unverified
- Export results
- Option to import the checked list into inventory

### **P15 — Flagged Stock** `/pharmacy/flagged`
- Dedicated view of every flagged item
- Per item: matched alert, reason, source PDF, date flagged
- Action tracking: mark as quarantined / returned / disposed
- Print-friendly view — pharmacies keep paper records for inspection
- Export for regulatory submission

---

### **P16 — Admin Dashboard** `/admin`
- Registry size, growth over time
- Last ingest run summary with status
- Review queue depth (with an urgency indicator if it's growing)
- Scan volume and verdict distribution
- Alert delivery stats
- Parsing accuracy against the held-out test set
- Manual "trigger ingest" button

### **P17 — Parse Review Queue** `/admin/review`
- Queue list with failure reason and extraction method badges (`deterministic` / `llm_fallback`)
- Split view: raw PDF page text on one side, proposed structured row on the other
- Editable fields, approve / reject / edit-and-approve
- Bulk approve for a filtered subset
- Keyboard shortcuts — this is repetitive work and speed matters
- Filter by ingest run, failure reason, source PDF

### **P18 — Ingest Run History** `/admin/ingest-runs`
- Table of all runs: date, PDFs processed, rows committed/queued/rejected, duration, LLM fallback used
- Drill into a run: per-PDF breakdown, error log
- Re-run a failed PDF

### **P19 — Registry Management** `/admin/registry`
- Search and edit registry records
- Manual record creation for alerts published outside the standard PDF format
- Soft delete with audit trail
- Bulk export

---

### **P20 — Settings** `/settings`
- Profile: name, contact, password change
- Language preference
- Notification preferences per channel
- Pharmacist-only: pharmacy details, license
- Data: export my scans, delete account
- Offline cache status and manual refresh
- App version and registry version

### **P21 — About / Methodology** `/about`
**Include this. Judges read it.**
- Data source and update cadence
- What the three verdict states mean and precisely what they do not claim
- Known limitations, stated openly
- Parsing accuracy figures
- References (CDSCO, Drugs & Cosmetics Act, openFDA, cited papers)
- Disclaimer: informational tool, not a substitute for regulatory or clinical judgement

### **P22 — Error & Utility Pages**
- 404, 500, offline page, maintenance
- Camera-unsupported page with alternative routes

---

## 9. L7 — Evidence & QA

**No longer optional.** Round 1 evaluation asked twice for this — *"some more test cases should be tried"* and *"add about the accuracy/performance of the system using CV"*. Turning up again without measured numbers will read worse than the first attempt. This is now a blocking deliverable, and it needs a dedicated owner starting immediately, because the ground-truth collection has a long lead time.

### Tasks
- **Held-out test set:** 10+ CDSCO NSQ PDFs excluded from parser development. Report per-field extraction precision and recall.
- **OCR test set:** 50+ photographs of real medicine strips under varied conditions (good light, low light, glare, angled, worn packaging), with manually transcribed ground truth. Report field-level accuracy. *Start collecting now — this cannot be compressed at the end.*
- **Latency benchmark:** p50 / p95 for batch lookup, and separately for the full scan pipeline. Your slide claims `<2s` for lookup — measure it and quote it honestly, distinguishing lookup from end-to-end.
- **Entity reconciliation eval:** curated manufacturer name-variant pairs, report match accuracy and false-match rate. Now doubly important — reconciliation quality directly determines whether State B's manufacturer profile shows the right company's history.
- **Packaging check accuracy:** per-check accuracy and test-set size for the CV observations, quoted inline on State B Zone 4.
- Backend unit tests for the verification logic — especially the boundary between `no_alert_on_record` and `not_in_registry`
- Integration test for the full ingest → registry → scan → alert chain
- Frontend component tests for the capture and result components
- Load test: concurrent scan requests, to show the architecture holds

### Deliverables
- A single results table you can put on a slide
- Documented known failure modes — naming your own weaknesses before a judge does is disproportionately persuasive

---

## 10. Build Order

**Phase 1 — Foundation**
L0 repo + Docker + Postgres · L2 schema · L1 deterministic parser on a handful of PDFs · L4 auth · L6 shell, routing, login/register

**Phase 2 — Core Loop**
L1 full ingest + validation + review queue · L3 preprocessing + OCR + field extraction · L4 scan and verify endpoints · L6 P5, P6, P7 (scan → confirm → result). *At the end of this phase you have a demoable product.*

**Phase 3 — Differentiators**
L3 entity reconciliation *(moved earlier — Zone 2 depends on it)* · L4 aggregation endpoints + caching · **L6 State B rebuild, Zones 1/2/5 minimum** · L5 backward channel end to end · L4 explanation + i18n · L6 P8, P9, offline cache, language switcher

**Phase 4 — Depth**
L6 pharmacist pages P12–P15 · L1 LLM fallback · L6 admin pages P16–P19 · L3 YOLO anomaly flags → State B Zone 4

**Phase 5 — Evidence & Polish**
L7 all test sets and benchmarks · P21 methodology page · demo script and synthetic-alert affordance · deployment hardening

---

## 11. Risk Register

| Risk | Mitigation | Owner layer |
|---|---|---|
| CDSCO PDF layout changes | Schema validation → review queue → LLM fallback | L1 |
| OCR fails on foil/glare | Client-side quality gating, mandatory user confirmation, manual entry always available | L3, L6 |
| No labelled counterfeit data | Reframe as anomaly indicators, scope to self-photographed brands | L3 |
| Camera blocked on demo | HTTPS provisioned early, tested on the actual demo device | L0 |
| No network at venue | Offline cache + manual entry path; pre-recorded fallback video | L6 |
| False confidence from "no alert" | Amber-not-green design, explicit disclaimer copy in every language | L6 |
| Registry empty at demo | Registry pre-populated and backed up; never live-ingest on stage | L1, L0 |

---

## 12. Definition of Done (per feature)

A feature ships only when: the API endpoint is documented in OpenAPI · the frontend handles loading, empty, error, and offline states · role guards are enforced server-side, not just hidden in the UI · copy exists in every supported language · at least one test covers the primary path · it works on a phone.
