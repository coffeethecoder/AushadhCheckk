# ML service

Reads medicine packaging and returns the fields found, plus measurements for the
Zone 4 packaging panel. **Nothing here decides anything** — Invariant I1 keeps
the verdict a deterministic registry lookup in the backend, and Invariant I4 has
the user confirm every field before it is used.

```bash
cd ml-service && .venv/bin/python -m uvicorn app.main:app --port 8001
.venv/bin/python -m pytest app/tests/ -q          # 103 tests
.venv/bin/python scripts/ocr_accuracy.py          # measured accuracy
```

## Accuracy, measured

`scripts/ocr_accuracy.py` scores the reader against `data/ground_truth.json` —
twelve photographs transcribed **by eye**, never from OCR output. Current
baseline is **78.3%** over 60 graded fields:

| field | correct | correctly abstained | wrong | missed |
|---|---|---|---|---|
| batch_number | 10 | 2 | **0** | **0** |
| mfg_date | 10 | 2 | **0** | **0** |
| exp_date | 8 | 3 | 0 | 1 |
| manufacturer | 6 | 1 | 2 | 3 |
| drug_name | 4 | 1 | 5 | 2 |

**Abstaining counts as a pass.** A batch number that was never in the photograph
should come back empty, and a reader that invents one is doing the worst
available thing on a medicine-verification screen. Batch number is the field the
whole product turns on, and it is currently 10/10 with nothing wrong.

Run the harness before and after any change to the reader. It exists so "did
that help?" has an answer.

## How a scan is read

1. **RapidOCR** (`ch_PP-OCRv4` ONNX models — PaddleOCR's networks on
   ONNXRuntime, not a separate engine).
2. **Orientation-aware line grouping.** Batch panels are printed sideways up the
   foil, and the reader splits them into neighbouring boxes. Grouping by
   `y_center` alone assumed horizontal text and left every fragment on its own
   line — med9's dates were lost on a strip the reader had read perfectly at
   0.99 confidence.
3. **Conditional retries** (`_fill_from_rotations`). If batch or dates come back
   empty, the label is read again at 90°, 270°, and through a contrast pass.
   Only empty fields are filled. Nine of twelve photos never retry; a pass costs
   ~1.4s and the mean scan is 1.71s.
4. **Packaging measurements** for Zone 4 — numbers only, never conclusions. The
   backend applies the thresholds and writes every word the user reads, so a
   tampered payload cannot mint a clean packaging panel.

## Things that were measured and NOT shipped

Recorded so nobody re-derives them.

**Image quality gates** (never built; the empty `app/quality/` stubs were removed). A blur/glare/exposure
gate would let the app say "this photo looks blurry, retake it". Measured across
the twelve samples, the metrics are *anti*-correlated with actually reading the
label:

    blur (variance of Laplacian) vs success:  -0.39
    glare fraction vs success:                +0.37

The two sharpest images are among the worst readers and the two "blurriest" read
perfectly — because variance-of-Laplacian measures overall image detail, and
these photos differ mostly in background clutter and foil texture rather than in
how sharp the text is. A global gate would tell users with perfectly readable
photos to retake them. Measuring inside the detected text regions might work,
but that needs OCR to have run first, which defeats the purpose.

**A drug-name dictionary.** Built from the registry's ~4,900 medicine names and
thrown away: the registry lists products that FAILED quality testing, not Indian
medicine brands. It ranked garbage above every correct answer — "BATHING" scored
100, "Sinarest" scored 15 — because none of these brands have been recalled while
ordinary words that *are* in the registry match OCR fragments perfectly.
`data/drug_dictionary.txt` is deliberately empty and a test enforces it.
Manufacturers are a different case and do work; see
`backend/scripts/export_ocr_vocabulary.py`.

**Contrast preprocessing.** Seven techniques tried on the foil strips; only
morphological blackhat and upscaling recovered anything, and only blackhat
recovered med7's date. CLAHE, unsharp, adaptive threshold and bilateral+CLAHE
recovered nothing. See `app/preprocessing/threshold.py`.

## Known limits

- **Drug names are the weak field.** Two of the errors are single dropped
  characters; the rest are fragments of logo artwork outranking the brand,
  because candidate score is driven by text height and logos are the largest
  thing on a pack.
- **The logo check abstains on every scan.** `data/brands/` holds 28 real
  manufacturer logos, but they are website artwork and the strips are phone
  photos of ink on curved foil. Matching a genuine Abbott product, the correct
  reference scored 0.065 — *behind* an unrelated company at 0.075. It reports
  "not assessed" rather than inventing a match. Fixing it needs crops
  photographed from real packs.
- **`model_accuracy` in Zone 4 is null and should stay null.** Twelve
  photographs cannot support a published figure.
