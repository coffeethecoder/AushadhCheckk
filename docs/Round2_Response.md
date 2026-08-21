# AushadhCheck — Round 2 Response

Addressing SIH26_89 evaluation feedback. Two parts: the P7 State B rebuild, and the deck restructure.

---

# PART 1 — P7 State B: From Null Result to Risk Context

## The problem the judge identified

> *"second class output which says cannot be confirmed needs more attention as i personally many medicines may fall in that category"*

Correct, and structurally so. CDSCO NSQ alerts cover a small fraction of batches in circulation. **The overwhelming majority of real scans will return `no_alert_on_record`.** If that state is a shrug, the product is a shrug almost every time it is used.

## The fix — and what the fix is not

**Not this:** styling it green, calling it safe, or softening the language. That would be dishonest and is the failure mode the three-state design exists to prevent. Invariant I2 stands.

**This:** State B currently answers one question — *is there an alert?* — and answers it "no." It should answer a richer question: *what do we actually know about this batch, this drug, and this manufacturer?* The verdict stays amber and stays explicitly non-certifying. But the page around it becomes the most information-dense screen in the product.

A pharmacist scanning a strip and learning "this manufacturer has had 4 NSQ alerts in 24 months" has received something no CDSCO PDF will ever give them. That is real utility on the 99% path.

---

## New State B layout

### Zone 1 — Verdict banner (amber, unchanged in substance)

```
NO PUBLISHED ALERT FOUND FOR THIS BATCH

This is not a certification of safety. It means no CDSCO
Not-of-Standard-Quality alert matching this batch has been
published as of 12 Aug 2026.
```

Checked-against line directly beneath, quantified:

```
Checked: batch ABC1234 against 14,320 batch records
from 38 CDSCO NSQ alerts · registry updated 12 Aug 2026
```

The number matters. "We found nothing" reads as failure; "we checked 14,320 records" reads as a completed search.

### Zone 2 — Manufacturer risk profile ← *the highest-value addition*

Computed live from your own registry. No new data source needed.

```
SUN PHARMACEUTICAL INDUSTRIES LTD
4 NSQ alerts in the last 24 months, across 3 drugs

  Mar 2026  Amoxicillin 500mg    failed dissolution
  Nov 2025  Pantoprazole 40mg    assay out of specification
  Aug 2025  Amoxicillin 250mg    failed dissolution
  Feb 2025  Metformin 500mg      description / appearance

→ View all alerts from this manufacturer
```

- Zero alerts is itself a useful signal — show it: *"No NSQ alerts on record for this manufacturer in the covered period."*
- Show the covered period explicitly so the count can't be misread as all-time.
- **Do not compute a risk score or grade.** A "B-" rating on a pharma company is an assertion you cannot defend and invites a legal question you don't want. Show counts and let the pharmacist judge.

### Zone 3 — Drug-level history

```
PARACETAMOL 500MG IP
11 batch alerts from 6 manufacturers since 2023

Most common finding: failed dissolution test (7 of 11)
```

Tells a patient this molecule has a recurring quality pattern in Indian manufacturing — genuinely actionable, and invisible in the current system.

### Zone 4 — Packaging observations (the CV output)

This is where the YOLO and label-NLP work surfaces, and it directly answers the judge who asked about CV accuracy.

```
PACKAGING CHECKS — 3 of 4 passed

  ✓  Manufacturer logo geometry consistent with reference
  ✓  Batch and expiry format matches expected pattern
  ✓  Label text spelling validated against drug database
  !  Print alignment outside typical tolerance

These are automated observations, not a determination of
authenticity. Model accuracy on our test set: 91.2% (n=340).
```

- Show all checks, passed and failed. A list of four ticks is reassuring in a legitimate way — it's a statement about *what was examined*, not about safety.
- Quoting your own measured accuracy inline is disproportionately credible. It shows the number is real and that you know its limits.
- Invariant I5 holds: observations, never a counterfeit verdict.

### Zone 5 — Monitoring enrollment ← *the backward-channel on-ramp*

```
┌────────────────────────────────────────────┐
│  We'll watch this batch for you            │
│                                            │
│  CDSCO publishes new alerts monthly. If    │
│  batch ABC1234 is ever flagged, you'll     │
│  be notified — even months from now.       │
│                                            │
│  [ Notify me about this batch ]            │
│                                            │
│  2,847 batches currently monitored         │
└────────────────────────────────────────────┘
```

This is the single most important CTA in the product. It converts a null result into an ongoing service, and it is the moment the backward channel — your actual differentiator — becomes visible to the user.

For a logged-in user, enrollment is automatic and the card states it: *"This batch is now being monitored. You'll be alerted if it's ever flagged."*

### Zone 6 — What we can't tell you

Keep this. Judges and pharmacists both respond well to it.

```
LIMITS OF THIS CHECK

We cover published CDSCO NSQ alerts. We cannot detect:
  ·  Batches not yet tested by a government lab
  ·  Quality issues never reported to CDSCO
  ·  Storage or handling damage after manufacture
  ·  Alerts published by state authorities not in our sources

If you have concerns about this medicine, speak to your
pharmacist or doctor.
```

---

## Backend work this requires

Three new aggregation endpoints, all computed from `batch_records` you already have:

**`GET /registry/manufacturer/{normalised_name}/profile`**
```
{ canonical_name, alert_count, period_months, drugs_affected,
  alerts: [{date, drug, reason, batch_id}], covered_from, covered_to }
```
Uses the entity-reconciliation layer to match OCR'd manufacturer names to canonical ones — this makes reconciliation load-bearing rather than incidental.

**`GET /registry/drug/{normalised_name}/profile`**
```
{ canonical_name, alert_count, manufacturer_count,
  most_common_reason, reason_distribution: {}, since }
```

**`GET /registry/coverage`**
```
{ total_batch_records, total_alerts_ingested, last_ingest_date,
  earliest_alert_date, monitored_batch_count }
```

Cache all three — they change only on ingest. A Redis cache keyed on ingest run ID keeps State B inside your latency budget.

**Response shape change:** `POST /scan/verify` returning `no_alert_on_record` now returns `manufacturer_profile`, `drug_profile`, `coverage`, and `packaging_checks` alongside the verdict. Frontend renders zones 2–4 from that single response — no follow-up round trips, so the `<2s` claim survives.

---

## Why this answers the judge

| Their concern | The response |
|---|---|
| Most medicines fall in this category | That path is now the richest screen, not the emptiest |
| The state "needs more attention" | Six zones of context replacing one line of nothing |
| Implied: is this useful at all? | Manufacturer history is information no existing system provides |
| Separately: CV accuracy | Packaging checks surface here with measured numbers attached |

And it does it without compromising the honesty that makes the three-state design defensible in the first place.

---

# PART 2 — Deck Restructure

## What went wrong

Four comments, three distinct failures:

1. **No evidence.** Zero results, zero accuracy figures, zero screenshots. The deck describes intentions.
2. **Competitive framing missed.** You have a literature survey slide, but it read as academic citations rather than "here is the gap."
3. **Delivery didn't match slides.** A rehearsal problem — script it and time it.

The underlying issue: **your differentiator is one row in a table on slide 6.** "Direction: Forward only → Adds retroactive notification" is the entire presence of your best idea. Two judges responded tepidly because they never saw it.

---

## Revised slide order

### S1 — Title
Unchanged.

### S2 — Problem
**Lead with a number, not a paragraph.** Open with CDSCO's published NSQ count for the last year and the count of retail pharmacies in India that can query it: zero. Keep your four bullets, tighten to one line each. Cut the opening paragraph — say it, don't project it.

### S3 — Existing Systems *(reframed, same content)*
Retitle from "Literature Survey" to **"What Exists Today — And What It Can't Do."** Same table, but add a closing line that names the gap in one sentence:

> *Regulatory data exists. Detection research exists. Nothing connects them to the counter, and nothing reaches backward to the patient.*

Say this sentence out loud in the talk. It's your thesis.

### S4 — Proposed Solution
Keep the architecture diagram, but **narrate it as one user's journey**, not as boxes: a pharmacist in Nashik photographs a strip, and in 1.4 seconds knows it was flagged by CDSCO in March. Then show the diagram as how that happened.

### S5 — **The Backward Channel** ← *NEW, and this is your money slide*

A dedicated slide for the thing nobody else has. Three panels:

```
   TODAY                          AUSHADHCHECK

   CDSCO publishes                 Patient scans strip
        ↓                                ↓
   Distributor notified            Batch registered
        ↓                                ↓
   Pharmacy (maybe)                CDSCO publishes alert
        ↓                                ↓
   ─────  X  ─────                 Patient notified
                                   even months later
   Patient never told
```

One line beneath: *"A patient holding recalled medicine today has no way of finding out. This link does not exist in any system — Indian or international."*

**Demo this live if you have anything running.** Trigger a synthetic alert on stage and let a phone buzz. That single moment is worth more than any slide.

### S6 — Results & Accuracy ← *NEW, directly answers two judges*

The slide you currently do not have and were explicitly asked for.

| Component | Metric | Result |
|---|---|---|
| PDF parsing | Field precision / recall (held-out, n=10 PDFs) | — |
| OCR batch extraction | Field accuracy (n=50 strip photos) | — |
| Entity reconciliation | Match accuracy / false-match rate | — |
| Packaging checks | Accuracy on test set | — |
| Batch lookup | p50 / p95 latency | — |

Fill with **measured numbers only.** If a figure underperforms, show it and say what you're doing about it — that reads as engineering maturity. Inflated numbers read as a team that hasn't tested anything, which is exactly what the judge suspected.

Add one screenshot of a real recall detection beside the table. "Show the positive results as well" was a literal request.

### S7 — Innovation / Differentiation
Keep the comparison table. Move the "Publication is not delivery" line to the top as a headline. Drop the row about the backward channel — S5 now owns it.

### S8 — Tech Stack
Compress to half a slide. It's the least interesting thing you have and it currently gets a full one.

### S9 — Feasibility, Impact & Scalability
Merge your current slide 7. **Replace aspirational metrics with measured ones** where you now have them. Keep the risk register — naming your own weaknesses before a judge does is disproportionately persuasive.

### S10 — References · S11 — Team
Unchanged.

**Net effect:** you gain two slides (backward channel, results), lose half a slide of tech stack, and reframe one title.

---

## Speaking notes

- **Script one sentence per slide** as the thing you must say. Rehearse twice with a timer. The mismatch complaint is fixed by preparation, not content.
- **Open with the gap, not the technology.** The first 30 seconds should be the problem and who it hurts.
- **Land the thesis sentence verbatim:** *"Publication is not delivery."* Then S5 proves it.
- **Pre-empt the State B question.** Say it before they ask: *"Most scans will find no alert — that's the honest reality of the data. So we made that screen the most useful one in the app."* Then show it. A judge who sees you already knew their objection stops probing.
- **Own the CV limits.** If asked whether you detect counterfeits: *"We report packaging anomalies with measured accuracy. We don't claim a counterfeit verdict, because we don't have the labelled data to justify one."* Confident honesty beats an overclaim you can't defend under follow-up.

---

## Priority order before the next round

1. **Results slide with real numbers** — two judges asked, non-negotiable
2. **State B rebuild** — Zones 1, 2, 5 minimum
3. **Backward-channel slide + live demo**
4. **Rehearse with a timer**
5. Existing-systems reframe

Items 1 and 3 are what move you from "idea is okay" to a shortlist.
