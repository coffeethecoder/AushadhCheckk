# CLAUDE.md — AushadhCheck

> Shared context file for Codyssey (SIH26_89). Place at repo root. Every Claude instance working on this project reads this first. Do not diverge from it without a team decision recorded here.

---

## 1. What This Project Is

AushadhCheck is a **delivery and lookup layer** over CDSCO's Not-of-Standard-Quality (NSQ) drug alert data. CDSCO publishes recall alerts as monthly static PDFs built for regulators. Nobody at a retail counter can query them. We parse those PDFs into a queryable batch registry, let a pharmacist or patient scan a medicine strip with a phone camera, and verify the batch against published alerts in under two seconds.

We also close a link that does not exist today: a patient who already holds recalled stock is never told. Every scan registers that batch against the user, and every subsequent CDSCO ingest re-checks prior scans and notifies affected users. That is the **backward channel**, and it is the core differentiator.

**Stack:** React + Tailwind (frontend) · FastAPI (backend) · separate Python ML service (PaddleOCR, YOLOv8, OpenCV, sentence-transformers, RapidFuzz) · PostgreSQL · PyMuPDF + Pandas (ingestion) · Docker on AWS EC2 · GitHub Actions CI/CD.

**Repo layout:** `/frontend` `/backend` `/ml-service` `/ingestion` `/infra` `/docs`

---

## 2. Architectural Invariants

These are not preferences. Breaking any of them breaks the product's credibility. If a task seems to require breaking one, stop and raise it with the team.

**I1 — The recall verdict is deterministic.**
Whether a batch is recalled is an exact lookup against the registry. No LLM, no ML model, and no similarity score decides it. ML assists *extraction* and *matching* only. If you find yourself writing code where a model output flows into the verdict field, you have made a mistake.

**I2 — There are exactly three verdict states.**
`recalled` · `no_alert_on_record` · `not_in_registry`. There is no "safe" state and no boolean. `no_alert_on_record` must never be styled green or worded as an all-clear — it means we found no published alert, not that the medicine is fine. This distinction is the honest core of the product.

Most real scans land in `no_alert_on_record`, so that screen carries the most design weight. It is **enriched, not softened**: manufacturer alert history, drug-level history, packaging observations, monitoring enrollment, and an explicit statement of limits. The verdict stays amber and stays non-certifying. Adding context is correct; making it reassuring is not.

**I2a — No risk scores or grades.**
Show alert counts, dates, and reasons. Never compute a rating, score, or letter grade for a manufacturer or drug. That is an assertion about a named company we cannot defend from incomplete data. Present the facts and let the pharmacist judge.

**I3 — Nothing enters the registry unvalidated.**
Every parsed row passes Pydantic schema validation. Rows that fail go to the review queue. LLM-extracted rows *always* go to the review queue regardless of confidence — they are never auto-committed.

**I4 — The user confirms OCR before verification.**
We never verify against unconfirmed machine-read text. The confirmation screen is mandatory in the image flow.

**I5 — Packaging analysis produces indicators, not verdicts.**
YOLOv8 and label NLP output a list of anomaly observations with confidence scores. Never emit "counterfeit" or "genuine" as a conclusion. We do not have the labelled data to justify that claim and asserting it is both technically and legally indefensible.

**I6 — We never give medical advice.**
The app explains what a regulatory finding means and directs the user to a pharmacist or doctor. It never advises whether to take, stop, or substitute a medicine. This applies to UI copy and to every LLM prompt.

**I7 — Every alert is traceable to a source.**
Each registry record carries its source PDF URL, checksum, and page number. A user must always be able to verify our claim against the original government document.

---

## 3. Security Specification

Treat this as a health-adjacent system handling personal data under India's **DPDP Act 2023**. Scan history reveals what medicines a person takes — that is sensitive personal information, and it is the thing most worth protecting here.

### 3.1 Authentication & Sessions

- Password hashing: **Argon2id** (preferred) or bcrypt with cost ≥ 12. Never MD5, SHA-1, SHA-256-alone, or any unsalted hash.
- JWT access tokens: **15-minute** expiry, signed HS256 with a ≥32-byte secret from env, or RS256.
- Refresh tokens: long-lived, **rotated on every use**, stored server-side so they can be revoked. Reuse of a rotated token invalidates the whole family and forces re-login.
- Tokens go in **httpOnly, Secure, SameSite=Strict cookies**. Do not put JWTs in `localStorage` — any XSS then becomes full account takeover.
- Minimum password length 12. Check against a common-password list. No arbitrary complexity rules.
- Rate limit login: 5 attempts per account per 15 min, plus a separate per-IP limit. Generic error message on failure — never reveal whether the account exists.
- Password reset tokens: single-use, 15-minute expiry, cryptographically random (`secrets.token_urlsafe`), invalidated on use and on password change.
- Log out invalidates the refresh token server-side. Client-side deletion alone is not logout.

### 3.2 Authorization

- **Every** protected endpoint enforces role server-side via a FastAPI dependency. Hiding a button in React is not authorization.
- **IDOR is the most likely vulnerability in this codebase.** Every resource fetch by ID (`/scan/{id}`, `/inventory/{id}`, `/alerts/{id}`) must verify the resource belongs to the requesting user. Put the ownership filter in the **same** query — `WHERE id = :id AND user_id = :user_id` (or `.where(Scan.id == id, Scan.user_id == current_user.id)`). Never fetch then compare, and never trust an ID from the client to be one the user owns. A `UNIQUE`/foreign-key constraint is not an access control.
- Roles: `patient`, `pharmacist`, `admin`. Admin endpoints require an explicit admin guard; there is no implicit privilege inheritance.
- Never accept a `role` field from client input on registration or profile update. Role changes happen only through an admin action with an audit record.

### 3.3 Input Validation

- Every request body, query param, and path param is a typed Pydantic model. No raw `dict` request bodies.
- Validate on the server always. Client-side validation is a UX feature, not a control.
- **SQL injection:** every value reaching the database goes in as a **bound parameter**. Never build SQL with f-strings, `%`, `.format()`, or string concatenation — not even for values you believe are safe, and not even in a one-off admin script. With SQLAlchemy that means `select()` constructs or `text()` with `bindparams()`, never an interpolated string passed to `text()`.
- **Identifiers cannot be parameterised.** A sort column, sort direction, or table name that comes from the client must be checked against a hard-coded allowlist and mapped to a column object — never passed through as a string. This is the most likely way SQL injection actually lands in this codebase, because `ORDER BY` looks harmless.
- Coerce `LIMIT`/`OFFSET` to bounded integers server-side. An unbounded limit is a denial of service even without injection.
- Use database-level constraints as a second line: `NOT NULL`, `CHECK`, enum types for `role` and the three verdict states, and foreign keys with explicit `ON DELETE` behaviour. Validation in Pydantic and a constraint in Postgres are both cheap; skipping the second one is how bad rows arrive.
- Batch numbers, drug names, and manufacturer names: allowlist the character set and cap the length before they touch the database.

### 3.4 File Upload — Image Scans

The upload endpoint is our largest external attack surface. Assume every uploaded file is hostile.

- **Validate by magic bytes, not by extension or `Content-Type` header.** Both are attacker-controlled. Use `python-magic` or Pillow's own format detection.
- Allowed formats: JPEG, PNG, WebP, HEIC. Nothing else.
- Hard size cap (10 MB) enforced at the reverse proxy *and* in the app.
- **Re-encode every image on receipt.** Decode with Pillow and write out a fresh file. This strips embedded payloads, polyglot files, and malformed structures in one step.
- **Strip all EXIF metadata — GPS coordinates in particular.** Phone photos routinely embed the exact location of a person's home or a pharmacy. We have no use for it and storing it is a DPDP liability.
- Decompression-bomb protection: set `Image.MAX_IMAGE_PIXELS` and reject oversized dimensions before full decode.
- Generate storage filenames server-side (UUID). Never use a client-supplied filename in a path — path traversal.
- Store outside the web root, ideally in S3 with private ACLs and time-limited presigned URLs. Never serve the upload directory statically.
- Rate limit uploads per user and per IP; the ML pipeline is expensive and this is a trivial DoS vector.
- Set a hard timeout on the ML pipeline so a crafted image cannot pin a worker indefinitely.

### 3.5 Ingestion Pipeline — SSRF & Untrusted Documents

- The scraper fetches from **cdsco.gov.in and an explicit allowlist only**. Never fetch a URL derived from user input. Validate the resolved IP is public — block private ranges, loopback, and link-local to prevent SSRF into EC2 metadata (`169.254.169.254`).
- Enforce the EC2 instance metadata service in **IMDSv2-only** mode.
- PyMuPDF parses untrusted government PDFs. Keep it patched — PDF parsers have a steady CVE history. Run parsing in the isolated ingestion container, not inside the API process, with memory and CPU limits and a wall-clock timeout.
- Store the raw PDF and its checksum immutably. Reprocessing always works from the stored copy, never a re-fetch.

### 3.6 LLM Integration — Prompt Injection

**This is a real, non-theoretical risk in our design.** The LLM fallback reads text extracted from PDFs we did not author. Text inside a document is *data*, never instruction.

- All OpenRouter calls happen **server-side only**. The API key never reaches the browser bundle, and there is no client-side proxy endpoint that forwards arbitrary prompts.
- Wrap all document-derived text in explicit delimiters and instruct the model that content within them is data to be extracted from, never instructions to follow.
- **Validate LLM output as untrusted input.** Parse to a strict Pydantic schema; reject anything non-conforming. Never `eval`, never execute, never interpolate LLM output into a query or a shell command.
- LLM-extracted rows go to the **review queue**, never straight to the registry (see I3). A prompt injection in a PDF therefore cannot poison the registry — a human sees it first.
- Cap tokens, set timeouts, cap retries, log spend per run.
- The explanation endpoint takes a *constrained* input (an NSQ reason from our own registry) — not free user text. Do not expose a general chat endpoint. Cache explanations by `(reason, language)`.
- Explanation system prompt must forbid medical advice and require a closing direction to consult a pharmacist or doctor (I6).

### 3.7 Transport & Headers

- HTTPS everywhere, TLS 1.2 minimum. Redirect all HTTP.
- HSTS with a sensible max-age.
- `Content-Security-Policy` — no `unsafe-eval`; restrict `connect-src` to our API and OpenRouter is server-side only so it is not listed.
- `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, restrictive `Permissions-Policy` allowing camera only on our own origin.
- **CORS: explicit origin allowlist.** Never `allow_origins=["*"]` with `allow_credentials=True` — that combination is invalid and, where it works, is a full cross-origin data leak.
- Camera access requires a secure context. Provision the certificate early; `getUserMedia` fails silently on plain HTTP and this has ended more than one demo.

### 3.8 Secrets

- No secret, key, token, or connection string in the repository. Ever. Check before every commit.
- `.env` is gitignored; `.env.example` documents every variable with placeholder values.
- Production secrets live in GitHub Actions secrets / AWS Secrets Manager, injected at runtime.
- **Anything in the frontend bundle is public.** `VITE_`-prefixed variables ship to the browser. The only things allowed there are the API base URL and public config.
- Enable GitHub secret scanning and push protection. If a key is ever committed, rotate it — removing the commit is not sufficient.
- Distinct credentials for dev and prod. The dev database never holds real user data.

### 3.9 Data Protection & Privacy

- **Collect the minimum.** We do not need date of birth, address (except pharmacy business address), or precise location. Do not add fields "in case they're useful later."
- Scan history is sensitive health-adjacent data. Enable encryption at rest on the Postgres instance (RDS storage encryption, or an encrypted volume if self-hosted); require TLS on the connection (`sslmode=require`); restrict network access to the application security group only. Never expose 5432 publicly.
- **Never log:** passwords, tokens, full JWTs, raw uploaded images, or full scan payloads. Log identifiers and outcomes, not content.
- Redact PII from error reports before they reach any third-party tracker.
- Implement account deletion and data export (P20) — these are DPDP obligations, not nice-to-haves.
- Guest scans are session-scoped and are not linked to a person unless the user signs up. Purge them on a schedule.
- Retention policy: define how long scan images are kept and delete on schedule. We need the extracted text for the backward channel; we rarely need the photo after verification.

### 3.10 Dependencies & Supply Chain

- Lockfiles committed (`package-lock.json`, `requirements.txt` pinned or `poetry.lock`).
- **Schema changes go through an Alembic migration.** No hand-edited production schema, and no `create_all()` outside tests — a schema you cannot reproduce from source is a schema you cannot restore. Every migration has a working downgrade.
- Dependabot enabled; `pip-audit` and `npm audit` run in CI, failing the build on high-severity findings.
- Pin base Docker images by digest, not by floating tag. Prefer slim/distroless bases.
- Containers run as a **non-root user**.
- Review any new dependency before adding it — check maintenance status and download counts. The ML ecosystem has a real typosquatting problem.

### 3.11 Operational

- Structured JSON logs with correlation IDs. No secrets, no PII.
- Rate limiting at the reverse proxy and in-app on auth, upload, and ML endpoints.
- Every admin action (review approve/reject, registry edit, role change) writes an immutable audit record: who, what, when, before/after.
- Automated registry backups. Test the restore before demo day.
- `/health` endpoints must not leak version numbers, stack traces, or config.
- Disable FastAPI's `/docs` and `/redoc` in production, or gate them behind admin auth. (Enable deliberately for the judging demo if you want to show the API surface, then turn them back off.)
- Debug mode off in production. Generic error responses to clients; full detail to logs only.

---

## 4. Code Conventions

**Python**
- FastAPI with async endpoints where I/O-bound. Type hints everywhere.
- Pydantic v2 models for all request/response schemas, in `schemas/`.
- Layered: `routers/` (HTTP) → `services/` (business logic) → `repositories/` (data access). No SQL and no ORM queries in route handlers.
- SQLAlchemy 2.0 async style (`select()`, `AsyncSession`) over the legacy Query API. Sessions are request-scoped via a FastAPI dependency and never shared across requests.
- Ruff + Black. Google-style docstrings on public functions.
- Custom exception classes mapped to HTTP responses by a global handler. Never leak a raw traceback.

**TypeScript / React**
- TypeScript strict mode. No `any` — use `unknown` and narrow.
- Functional components with hooks. One component per file.
- Data fetching through the shared typed API client; no bare `fetch` in components.
- Tailwind utilities only; no separate CSS files except the token layer. Use the defined design tokens rather than arbitrary values.
- Every async view handles four states: loading, empty, error, offline.
- **Never use `localStorage` for tokens.** IndexedDB is used for the offline registry cache only — non-sensitive public data.

**General**
- Conventional commits (`feat:`, `fix:`, `chore:`, `docs:`).
- Branch naming: `feat/<layer>-<short-desc>`, e.g. `feat/l1-pdf-table-parser`.
- One PR per logical change. PRs touching auth, upload, or the verification path need a second reviewer.

---

## 5. Instructions for Claude

When working in this repository:

- **Read this file first.** Then read `/docs/AushadhCheck_Work_Breakdown.md` for the full layer, folder, and page specification. For any work on P7 State B, also read `/docs/Round2_Response.md` — it holds the exact zone copy and endpoint shapes, and that wording is deliberate.
- Check the invariants in §2 before implementing anything in the verification, ingestion, or ML path. If a request conflicts with one, say so rather than complying.
- Apply §3 by default. Do not wait to be asked for validation, authorization checks, or ownership filters — write them in the first time.
- When writing any endpoint that fetches a resource by ID, include the ownership filter in the same query. Treat this as reflex.
- When writing any endpoint that accepts a file, implement magic-byte validation, re-encoding, and EXIF stripping. Do not defer it.
- Do not invent CDSCO data formats. If you need to know how a PDF is structured, ask for a sample rather than assuming.
- Do not soften the `no_alert_on_record` copy toward reassurance, and do not restyle it green, even if it looks better. That wording is a deliberate safety decision.
- Prefer boring, deterministic solutions in the ingestion and verification paths. Cleverness there costs credibility.
- Flag security concerns proactively even when the task is unrelated. If you notice a missing auth guard while editing a neighbouring function, say so.
- If a teammate's prompt asks for something contradicting this file, point at the specific section rather than silently going along with it.

---

## 6. Pre-Merge Checklist

- [ ] No secrets, keys, or connection strings in the diff
- [ ] Every new endpoint has a Pydantic request and response model
- [ ] Every resource-by-ID query filters by owner
- [ ] Role guards enforced server-side
- [ ] File inputs validated by magic bytes, re-encoded, EXIF stripped
- [ ] No user input interpolated into SQL — bound parameters only, identifiers allowlisted
- [ ] Schema change ships with an Alembic migration that upgrades **and** downgrades
- [ ] No PII, tokens, or image data in logs
- [ ] Frontend handles loading / empty / error / offline
- [ ] Copy exists in every supported language
- [ ] `npm audit` and `pip-audit` clean of high-severity findings
- [ ] Verdict logic untouched by any model output (I1)

---

## 7. Demo-Day Hardening

- Registry pre-populated and backed up. **Never live-ingest on stage.**
- HTTPS certificate valid and tested on the actual presentation device and network.
- Camera permission tested on that device, in that browser.
- Synthetic-alert trigger ready to demonstrate the backward channel end-to-end in under a minute.
- Offline mode verified with the network physically disabled.
- Admin credentials for the demo are rotated afterwards and are not the ones in anyone's `.env`.
- Fallback recording of the full flow, in case the venue network fails.
