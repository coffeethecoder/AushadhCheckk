# API Contract

What the frontend already calls, and the exact shapes it expects. Derived from
§5 of the work breakdown, `docs/Round2_Response.md`, and the working frontend —
`frontend/src/api/types.ts` and `frontend/src/mocks/server.ts` are the
executable version of this document.

**If you change a shape here, change `types.ts` in the same PR.** The frontend is
built and running against these; a silent rename breaks pages that already work.

You can run the frontend against your real API at any time by setting
`VITE_USE_MOCKS=false` in `.env`.

---

## SETTLED — field casing

**Option 1.** FastAPI serialises camelCase via a Pydantic alias generator;
Python stays snake_case internally and only the JSON changes. Implemented as
`CamelModel` in `backend/app/schemas/verification.py` — every response model
inherits from it, so the conversion lives in exactly one place.

```python
class CamelModel(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel, populate_by_name=True, from_attributes=True
    )
```

`populate_by_name=True` means request bodies accept either casing, so the
frontend's `{ "batchNumber": … }` and Python's `batch_number` both bind.

---

## Conventions

**Auth.** Access and refresh tokens are httpOnly, Secure, SameSite=Strict cookies
(CLAUDE.md §3.1). The browser cannot read them, so the frontend calls
`GET /auth/me` on boot to learn whether there is a session. Every request is sent
with `credentials: 'include'`.

**401 is normal.** For `/auth/me` a 401 means "guest", not an error — the
frontend renders the public landing page. Do not return 403 or an empty 200.

**Ownership.** Every resource fetched by ID filters by owner in the same query
(CLAUDE.md §3.2). `GET /scan/{id}` for someone else's scan is a 404, not a 403 —
403 confirms the resource exists.

**Errors.** Non-2xx bodies are `{ "detail": string, "code"?: string }`. `detail`
is shown to the user, so keep it generic and free of internals. Never a stack
trace.

**Dates** are ISO 8601 UTC strings. **Money and counts** are numbers, not
strings.

**Verdicts** are exactly `recalled` | `no_alert_on_record` | `not_in_registry`
(Invariant I2). There is no fourth value and no boolean. Use a Postgres enum.

How the registry lookup maps onto them (Work Breakdown §444-445) — implemented
in `VerificationService.verify`:

| Lookup outcome | Verdict |
| --- | --- |
| Exact batch match carrying published alerts | `recalled` |
| Exact batch match with no alerts | `no_alert_on_record` |
| **No** exact batch match | `no_alert_on_record` |
| Batch number empty or unparseable | `not_in_registry` |

The third row is the one worth reading twice. An unmatched batch is *not* a
fourth state and *not* an error — it is the common case, and it means "we
completed a search and found no published alert". `not_in_registry` is reserved
for input we could not search with at all.

---

## Auth

### `GET /auth/me`
Current session. → `200 User` · `401 { detail }` when signed out.

```jsonc
// User
{ "id": "...", "name": "Rohan Verma", "email": "…", "role": "patient", "language": "en" }
```

`role` is `patient` | `pharmacist` | `admin`.

### `POST /auth/login`
`{ email, password }` → `200 User`.

Failure is `401 { "detail": "Invalid email or password" }` — the **same** message
whether the account exists or not (§3.1). Rate limit 5/account/15min plus a
per-IP limit; exceeded is `429`.

### `POST /auth/register`
`{ name, email, password, language, role, pharmacyName?, drugLicenseNumber?, pharmacyAddress? }`
→ `201 User`.

**`role` accepts only `patient` or `pharmacist`.** Never accept `admin` from
client input (§3.2) — reject the whole request rather than silently downgrading,
so the client cannot believe it succeeded. The pharmacy fields are required when
`role` is `pharmacist`.

### `POST /auth/logout`
→ `204`. Must invalidate the refresh token server-side; clearing the cookie alone
is not logout.

---

## Registry (public, no auth)

### `GET /batches/stats`
Landing page counters.

```jsonc
{ "batchRecords": 14320, "alerts": 38, "scansPerformed": 9142,
  "batchesMonitored": 2847, "registryUpdatedAt": "2026-08-12T00:00:00Z" }
```

### `GET /batches/recent?limit=5`
→ `BatchRecord[]`, newest first.

### `GET /batches/search`
Full-text search over published alerts (P11). Public.

Query: `q`, `manufacturer`, `reason`, `lab`, `from`, `to`, `sort`, `page`, `limit`.

```jsonc
{ "results": [ /* BatchRecord */ ], "total": 38, "page": 1, "limit": 20 }
```

`sort` is `published_desc` (default) or `published_asc`. **Allowlist it against
hard-coded column objects** — a sort column from the client must never reach SQL
as a string (CLAUDE.md §3.3). `limit` is clamped server-side; an unbounded limit
is a denial of service on its own.

### `GET /batches/{id}`
→ `BatchRecord` · `404`.

```jsonc
// BatchRecord
{
  "id": "b-1",
  "drugName": "Amoxicillin 500mg",
  "batchNumber": "AMX5678",
  "manufacturer": "Medcure Pharma Ltd",
  "labelClaim": "Amoxicillin Trihydrate IP eq. to Amoxicillin 500mg",  // nullable
  "nsqReason": "Failed dissolution test",
  "testingLab": "Central Drugs Laboratory, Kolkata",                    // nullable
  "alertPublishedAt": "2026-03-14T00:00:00Z",
  "source": {
    "pdfUrl": "https://cdsco.gov.in/…",
    "pageNumber": 4,
    "checksum": "sha256:…",
    "ingestedAt": "2026-08-12T00:00:00Z",
    "extractionMethod": "deterministic"   // deterministic | llm_fallback
  },
  "adminVerified": false
}
```

`source` is **required on every record** (Invariant I7). P10 renders all of it —
source link with page number, ingest date, extraction method and checksum — which
is what makes that page a citable artefact rather than an assertion. Without it
the "View source CDSCO document, page 4" link disappears and our claim becomes
uncheckable.

> **OPEN — `pdfUrl` and `pageNumber` are currently null.** The live feed is the
> CDSCO portal's `filteredNsqDrugTable` JSON endpoint, not the monthly PDFs, and
> it carries no document URL or page number. The backend returns `null` for both
> rather than inventing a citation — a fabricated page number is worse than an
> absent one.
>
> `types.ts` still declares them non-nullable, so this is the one place the two
> sides disagree. Resolve it one of three ways, and it is a product decision, not
> a typing one:
>
> 1. Make both nullable in `types.ts` and have State A / P10 render the source
>    link only when `pdfUrl` is present. Honest; costs the link on JSON-sourced rows.
> 2. Ingest the monthly PDFs as well, so real page-level citations exist. Most
>    faithful to I7, and the largest piece of work.
> 3. Return the portal's own NSQ page as `pdfUrl` with a null `pageNumber` —
>    a real, citable destination, just not page-specific.
>
> Until this is settled, do not render `pageNumber` unguarded: it prints
> "page null".

`extractionMethod` and `adminVerified` belong together. Invariant I3: an
`llm_fallback` row never reaches the registry without passing the human review
queue, so a record with `extractionMethod: "llm_fallback"` should carry
`adminVerified: true`. If you can emit an LLM-extracted row with
`adminVerified: false`, the review gate has been bypassed somewhere — that is a
bug worth failing a test over, not a display detail.

`adminVerified` may also be true on a deterministic row that an admin edited.

---

## Scan

### `POST /scan/image` — multipart
Field `images` (1–2 files: front and back). Returns extracted fields for
confirmation. **Does not verify** (Invariant I4).

```jsonc
{
  "scanId": "…",
  "batchNumber": "BTX1234",          // all fields nullable — OCR may fail
  "drugName": "Paracetamol 500mg IP",
  "manufacturer": "Sun Pharmaceutical Industries Ltd",
  "mfgDate": "2025-02-01",
  "expDate": "2027-01-31",
  "confidence": { "batchNumber": 0.72, "expDate": 0.61 },  // 0–1 per field
  "regions": {                                             // optional
    "batchNumber": { "x": 0.08, "y": 0.52, "width": 0.4, "height": 0.11 }
  },
  "imageUrl": null
}
```

`regions` are normalised 0–1 against the image's own dimensions, so they survive
any display scaling. P6 uses them to highlight where a value was read from when
the user focuses that field. Omit the key, or individual fields, when the
pipeline cannot localise them — the UI degrades to fields-only.

P6 marks low-confidence fields and focuses them first, so `confidence` is not
decorative — return it per field.

Validate by magic bytes, re-encode, strip EXIF, cap at 10 MB (§3.4). The client
already downscales to 1600px, but never trust that.

### `POST /scan/verify`
`{ scanId?, batchNumber, drugName?, manufacturer?, mfgDate?, expDate? }` →
`VerificationResult`. Takes **user-confirmed** fields only.

### `POST /scan/manual`
`{ batchNumber }` → `VerificationResult`. Skips the ML pipeline entirely.

### `GET /scan/{id}`
→ `VerificationResult`, owner-filtered.

### `GET /scan/history?limit=20`
→ `ScanHistoryItem[]`, newest first.

```jsonc
{ "id": "…", "verdict": "no_alert_on_record", "batchNumber": "ABC1234",
  "drugName": "…", "manufacturer": "…", "verifiedAt": "2026-08-12T10:05:00Z" }
```

### `GET /scan/summary` — NEW, not in §5
Owner-scoped counts for the patient dashboard.

```jsonc
{ "totalScans": 24, "withPublishedAlert": 2, "noAlertOnRecord": 19,
  "notMatched": 3, "monitoredBatches": 21 }
```

Deliberately **no "safe" count.** Totalling `no_alert_on_record` into something
reassuring is Invariant I2 broken by arithmetic.

### `POST /scan/{id}/monitor`
Enrol a batch in the backward channel. → `{ "enrolled": true }`.

---

## VerificationResult

One payload drives all three states of P7. When the verdict is
`no_alert_on_record`, the State B fields come back in the **same response** — no
follow-up round trips, so the <2s claim survives (Round2 §"Response shape
change").

```jsonc
{
  "id": "…",
  "verdict": "no_alert_on_record",
  "batchNumber": "ABC1234",
  "drugName": "Paracetamol 500mg IP",     // nullable
  "manufacturer": "Sun Pharmaceutical…",  // nullable
  "verifiedAt": "2026-08-12T10:05:00Z",
  "latencyMs": 1400,                      // shown as "Verified in 1.4s"
  "registryUpdatedAt": "2026-08-12T00:00:00Z",

  // State A only
  "matchedRecord": null,                  // BatchRecord
  "plainLanguageReason": null,            // gloss of nsqReason, in user's language

  // State B only (zones 2–4); null in A and C
  "manufacturerProfile": { … },
  "drugProfile": { … },
  "coverage": { … },
  "packaging": { … },

  // always present
  "monitoring": { "enrolled": false, "monitoredBatchCount": 2847 }
}
```

**Invariant I1:** `verdict` is a deterministic registry lookup. Nothing in
`packaging` may influence it — they are siblings in the response, never inputs to
each other.

### `manufacturerProfile` — Zone 2

```jsonc
{ "canonicalName": "Sun Pharmaceutical Industries Ltd",
  "alertCount": 4, "periodMonths": 24, "drugsAffected": 3,
  "coveredFrom": "2024-08-01T00:00:00Z", "coveredTo": "2026-08-12T00:00:00Z",
  "alerts": [ { "batchId": "b-1", "date": "2026-03-01T00:00:00Z",
                "drug": "Amoxicillin 500mg", "reason": "failed dissolution" } ] }
```

`alertCount: 0` is a **valid and useful** response — the UI states it explicitly
rather than hiding the zone. Never return a score, rating or letter grade
(Invariant I2a).

### `drugProfile` — Zone 3

```jsonc
{ "canonicalName": "Paracetamol 500mg IP", "alertCount": 11,
  "manufacturerCount": 6, "mostCommonReason": "failed dissolution test",
  "reasonDistribution": { "failed dissolution test": 7, "…": 3 },
  "since": "2023-01-01T00:00:00Z" }
```

### `coverage` — Zone 1's quantified line

```jsonc
{ "totalBatchRecords": 14320, "totalAlertsIngested": 38,
  "lastIngestDate": "…", "earliestAlertDate": "…", "monitoredBatchCount": 2847 }
```

Drives "Checked batch ABC1234 against 14,320 batch records from 38 CDSCO NSQ
alerts". The numbers are the point — they turn "we found nothing" into "we
completed a search".

### `packaging` — Zone 4

```jsonc
{ "modelAccuracy": 0.912, "testSetSize": 340,
  "checks": [ { "id": "logo", "label": "Manufacturer logo geometry consistent with reference",
                "outcome": "consistent", "confidence": 0.94, "note": null } ] }
```

`outcome` is `consistent` | `outside_tolerance` | `not_assessed`. **Never**
"genuine"/"counterfeit"/"pass"/"fail" — observations only (Invariant I5). Return
`null` for the whole object when no photo was submitted.

`modelAccuracy` and `testSetSize` are quoted inline in the UI. Return real
measured numbers or `null`; never a placeholder.

---

## Aggregation endpoints (State B, cacheable)

Computed from `batch_records`, no new data source. They change only on ingest —
cache in Redis keyed on ingest run ID.

- `GET /batches/profile/manufacturer?name=…&months=24` → `manufacturerProfile`
- `GET /batches/profile/drug?name=…` → `drugProfile`
- `GET /batches/coverage` → `coverage`

**The name is a query parameter, not a path segment.** An earlier draft of this
document specified `/registry/manufacturer/{normalisedName}/profile`, and it
cannot work: CDSCO publishes the manufacturer as one field containing the legal
entity *and* its full postal address, and those strings routinely contain
slashes — `M/s.` alone appears in a large share of rows. A slash in a path
segment has to survive percent-encoding through nginx, which normalises `%2F`
by default, so the name would arrive truncated or the route would 404. The
query parameter has no such problem.

These live under `/batches` rather than `/registry` because that is the prefix
every other registry route already uses and that the frontend client is written
against — `/batches/stats`, `/recent`, `/search`, `/facets`, `/{id}`. One prefix,
not two.

The frontend gets all three inline from `/scan/verify`, so State B costs no extra
round trip; the standalone endpoints back the "View all alerts from this
manufacturer" link and P11, which need the numbers without running a
verification to get them.

An unrecognised manufacturer or medicine is a `404` — deliberately distinct from
a `200` carrying `alertCount: 0`. "We have no record of this maker" and "this
maker has no published alerts" are different statements, and only the second is
a signal.

---

## Alerts — backward channel

### `GET /alerts`
Unread first. Owner-filtered.

```jsonc
{ "id": "a-1", "scanId": "…", "batchId": "b-1",
  "drugName": "Amoxicillin 500mg", "batchNumber": "AMX5678",
  "manufacturer": "Medcure Pharma Ltd", "nsqReason": "Failed dissolution test",
  "alertPublishedAt": "2026-08-04T00:00:00Z",
  "notifiedAt": "2026-08-04T09:30:00Z", "read": false }
```

### `GET /alerts/unread-count`
→ `{ "count": 1 }`. Called on every authenticated page for the header bell, so
keep it cheap. Returns `{ "count": 0 }` for guests rather than 401.

### `PATCH /alerts/{id}/read` · `PATCH /alerts/{id}/dismiss`
→ `204`.

---

## Problem reports

### `POST /reports`
Support and data-quality inbox (P14). Works for guests — no auth required.

```jsonc
// request
{ "kind": "registry_data_error",   // suspected_quality_issue | registry_data_error | app_problem
  "description": "…",              // required, cap the length server-side
  "batchNumber": "ABC1234",        // all context fields optional
  "scanId": "…", "batchId": "…",
  "contactEmail": "…" }            // optional

// 201
{ "id": "rep-1", "reference": "AC-2608-4417" }
```

`reference` is shown to the user, so make it short and quotable.

**This is not the backward channel.** That name means the re-check-and-notify
system in L5; reusing it for a feedback form confuses the differentiator.

**This does not file anything with a regulator.** The UI links out to PvPI for
that. Do not build anything that implies a CDSCO submission has been made.

`description` is untrusted free text: cap the length, treat it as data
everywhere, and never interpolate it into a query or an LLM prompt. Rate limit
per IP — this is an unauthenticated write endpoint.

---

## Not yet consumed by the frontend

Specified in §5, no UI calling them yet — build when the page lands:
the inventory endpoints (P13–P15), `POST /reports` (P14), the explanation
endpoint (P17), and the admin review/ingest endpoints (P18–P19).

`GET /batches/search` (P11) and `DELETE /scan/{id}` (P8) have since been built
and are in use.

## Error responses

Every deliberate error returns the same shape, from a single handler
(`app/core/exceptions.py`):

```jsonc
{ "detail": "Scan not found", "code": "not_found" }
```

Branch on `code`, never on `detail` — the detail is user-facing copy and will be
translated. Codes in use: `not_found`, `unauthorized`, `forbidden`,
`invalid_input`, `conflict`, `rate_limited`, `upstream_unavailable`,
`auth_failed`, `internal_error`.

`rate_limited` carries a `Retry-After` header. An unexpected failure is always
`500 internal_error` with a generic detail — the real error goes to the log and
never to the client.
