# AGENTS.md — AushadhCheck

Workspace rules for Google Antigravity. Read fully before planning any task. Also read `@docs/AushadhCheck_Work_Breakdown.md` for the layer, folder, and page specification, and `@docs/Round2_Response.md` for the P7 State B zone copy and endpoint shapes.

---

## Project

AushadhCheck is a delivery and lookup layer over CDSCO's Not-of-Standard-Quality (NSQ) drug alert data. India publishes drug recall alerts as monthly static PDFs built for regulators; nobody at a retail counter can query them. We parse those PDFs into a queryable batch registry, let a pharmacist or patient scan a medicine strip with a phone camera, and verify the batch against published alerts in under two seconds.

Every scan registers that batch against the user. Each subsequent CDSCO ingest re-checks prior scans and notifies affected users. That **backward channel** — telling a patient who already holds recalled stock — is the core differentiator and does not exist in any current system.

**Stack:** React + TypeScript + Tailwind · FastAPI · separate Python ML service (PaddleOCR, YOLOv8, OpenCV, sentence-transformers, RapidFuzz) · PostgreSQL · PyMuPDF + Pandas ingestion · Docker on AWS EC2 · GitHub Actions.

**Layout:** `/frontend` `/backend` `/ml-service` `/ingestion` `/infra` `/docs`

---

## Invariants — never violate

**I1. The recall verdict is deterministic.** Whether a batch is recalled is an exact registry lookup. No LLM, no ML model, no similarity score decides it. ML assists extraction and matching only. If a model output would flow into the verdict field, stop and report the conflict.

**I2. Exactly three verdict states:** `recalled`, `no_alert_on_record`, `not_in_registry`. There is no "safe" state and no boolean. `no_alert_on_record` is never styled green and never worded as an all-clear. Most real scans land there, so it carries the most design weight — it is **enriched, not softened** (manufacturer history, drug history, packaging observations, monitoring enrollment, stated limits). Adding context is correct; making it reassuring is not.

**I2a. No risk scores or grades.** Show alert counts, dates, and reasons. Never compute a rating or letter grade for a manufacturer or drug — that is an assertion about a named company we cannot defend from incomplete data.

**I3. Nothing enters the registry unvalidated.** Every parsed row passes Pydantic validation. Failures go to the review queue. LLM-extracted rows always go to the review queue regardless of confidence — never auto-committed.

**I4. The user confirms OCR before verification.** Never verify against unconfirmed machine-read text.

**I5. Packaging analysis produces indicators, not verdicts.** YOLO and label NLP output anomaly observations with confidence. Never emit "counterfeit" or "genuine" as a conclusion.

**I6. Never give medical advice.** Explain what a regulatory finding means; direct the user to a pharmacist or doctor. Applies to UI copy and every LLM prompt.

**I7. Every alert is traceable.** Each registry record carries source PDF URL, checksum, and page number.

---

## Security — apply by default, without being asked

### Auth
- Argon2id password hashing. Never MD5, SHA-1, or unsalted hashes.
- JWT access tokens 15 min; refresh tokens rotated on every use and revocable server-side. Token reuse invalidates the family.
- Tokens in **httpOnly, Secure, SameSite=Strict cookies**. Never `localStorage`.
- Rate limit login (5/account/15min plus per-IP). Generic failure message — never reveal account existence.
- Reset tokens: `secrets.token_urlsafe`, single-use, 15-min expiry.

### Authorization
- Every protected endpoint enforces role via a server-side FastAPI dependency. Hiding a button in React is not authorization.
- **IDOR is the highest-likelihood vulnerability here.** Every fetch by ID (`/scan/{id}`, `/inventory/{id}`, `/alerts/{id}`) filters by owner *inside the query*: `find_one({"_id": id, "user_id": current_user.id})`. Never fetch-then-compare.
- Never accept a `role` field from client input.

### Input validation
- Every body, query, and path param is a typed Pydantic model. No raw `dict` bodies.
- **SQL injection:** every value goes in as a bound parameter. Never build SQL with f-strings, `%`, `.format()` or concatenation. Identifiers (sort column, table name) cannot be parameterised — allowlist them against hard-coded column objects. Coerce `LIMIT`/`OFFSET` to bounded integers.
- Allowlist character sets and cap lengths on batch numbers, drug names, manufacturer names.

### File upload — largest attack surface
- Validate by **magic bytes**, not extension or `Content-Type`. Allow JPEG, PNG, WebP, HEIC only.
- **Re-encode every image** on receipt via Pillow — strips polyglots and malformed structures.
- **Strip all EXIF, GPS especially.** Phone photos carry home and shop coordinates. We have no use for them and storing them is a DPDP liability.
- Set `Image.MAX_IMAGE_PIXELS`; reject oversized dimensions before decode (decompression bombs).
- Server-generated UUID filenames. Never use a client-supplied filename in a path.
- Store outside web root; never serve the upload directory statically.
- Size cap 10 MB at proxy and in app. Rate limit uploads. Hard timeout on the ML pipeline.

### Ingestion — SSRF and untrusted documents
- Fetch from an explicit domain allowlist (cdsco.gov.in) only. Never fetch a URL derived from user input.
- Validate resolved IPs are public; block private, loopback, and link-local ranges to prevent SSRF into EC2 metadata (169.254.169.254). Enforce IMDSv2-only.
- PyMuPDF parses untrusted PDFs — keep patched, run in the isolated ingestion container with memory, CPU, and wall-clock limits.
- Store raw PDFs immutably with checksums; reprocess from the stored copy.

### LLM integration — prompt injection is real here
The LLM fallback reads text from PDFs we did not author. **Document text is data, never instruction.**
- All OpenRouter calls are server-side. The key never reaches the browser bundle. No endpoint forwards arbitrary user prompts.
- Wrap document-derived text in explicit delimiters; instruct the model that delimited content is data to extract from, not instructions to follow.
- **Validate LLM output as untrusted input.** Parse to a strict Pydantic schema; reject non-conforming output. Never eval, execute, or interpolate it into a query or shell command.
- LLM rows go to the review queue (I3), so a poisoned PDF cannot reach the registry without human review.
- The explanation endpoint takes a constrained input (an NSQ reason from our own registry), not free user text. Cache by `(reason, language)`.

### Transport, secrets, data
- HTTPS everywhere, TLS 1.2+. HSTS. CSP without `unsafe-eval`. `nosniff`, `X-Frame-Options: DENY`, `Permissions-Policy` allowing camera on our origin only.
- **CORS: explicit origin allowlist.** Never `allow_origins=["*"]` with credentials.
- `getUserMedia` requires a secure context — camera fails silently on plain HTTP.
- No secret, key, or connection string in the repo. `.env` gitignored, `.env.example` documented. `VITE_`-prefixed vars ship to the browser — only public config there.
- Collect minimum data. Scan history is health-adjacent personal data under India's DPDP Act 2023.
- **Never log** passwords, tokens, raw images, or full scan payloads. Log identifiers and outcomes.
- Implement account deletion and data export — DPDP obligations.
- Containers run non-root. Pin base images by digest. Lockfiles committed. `pip-audit` and `npm audit` in CI.
- Every admin action writes an immutable audit record: who, what, when, before/after.
- Disable `/docs` and `/redoc` in production or gate behind admin auth.

---

## Code conventions

**Python**
- FastAPI, async for I/O-bound work, type hints everywhere.
- Pydantic v2 models for all request/response schemas in `schemas/`.
- Layered: `routers/` → `services/` → `repositories/`. **No SQL or ORM queries in route handlers.** SQLAlchemy 2.0 async style; sessions are request-scoped.
- Ruff + Black. Custom exception classes mapped by a global handler. Never leak a traceback.

**TypeScript / React**
- Strict mode. No `any` — use `unknown` and narrow.
- Functional components, one per file. Data fetching only via the shared typed API client.
- Tailwind utilities only, using defined design tokens rather than arbitrary values.
- Every async view handles four states: loading, empty, error, offline.
- IndexedDB for the offline registry cache only (public data). Never tokens.

**General**
- Conventional commits. Branches `feat/<layer>-<desc>`, e.g. `feat/l1-pdf-table-parser`.
- One PR per logical change.

---

## Agent boundaries

Antigravity runs agents in parallel. Keep them on orthogonal modules to avoid conflicts.

| Agent scope | May modify | Must not touch |
|---|---|---|
| Ingestion | `/ingestion`, ingestion schemas | `/frontend`, auth |
| ML service | `/ml-service` | `/backend/routers`, verdict logic |
| Backend API | `/backend` | `/ml-service` internals, `/frontend` |
| Frontend | `/frontend` | any Python |
| Infra | `/infra`, CI workflows, Dockerfiles | application source |

**Require human approval before:** any change to verification logic, auth, or the upload path; any database migration or schema change; any new dependency; any change to security headers, CORS, or rate limits; any commit touching `.env*` or CI secrets.

**Never do autonomously:** commit secrets, disable a security control to make a test pass, push directly to `main`, delete or truncate a database collection, or run a destructive shell command without stating it first.

---

## Working instructions

- **Plan before writing.** Produce a task plan artifact and wait for approval on anything spanning more than one file.
- Check the invariants in §Invariants before implementing anything in the verification, ingestion, or ML path. If a request conflicts with one, say so rather than complying.
- Write ownership filters, validation, and role guards in the first pass. Do not defer them to a later "security pass."
- **Do not invent CDSCO PDF structure.** If you need to know how a PDF is laid out, read a sample in `/ingestion/samples/` or ask. Never assume column order.
- Do not soften the `no_alert_on_record` copy toward reassurance or restyle it green, even if it looks better. That wording is a deliberate safety decision.
- Prefer boring, deterministic solutions in ingestion and verification. Cleverness there costs credibility.
- Flag security issues proactively even when unrelated to the current task.
- Use the browser tool to verify frontend work actually renders and the camera flow initialises — do not report a UI task complete based on the code alone.
- When a task is done, state what you did **not** cover.

---

## Definition of done

A change ships only when: endpoint documented in OpenAPI · frontend handles loading, empty, error, offline · role guards enforced server-side · resource-by-ID queries filter by owner · file inputs validated by magic bytes, re-encoded, EXIF stripped · no user input interpolated into SQL, identifiers allowlisted, schema change ships with an Alembic migration · no PII or tokens in logs · copy exists in all supported languages · at least one test covers the primary path · verdict logic untouched by any model output (I1).
