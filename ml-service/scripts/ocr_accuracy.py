"""Score the OCR pipeline against hand-transcribed ground truth.

Run it to find out how well the reader actually does, rather than arguing about
which engine ought to be better:

    cd ml-service && .venv/bin/python scripts/ocr_accuracy.py

Swapping a model or an engine becomes a before/after comparison with a number
attached. `--json` emits machine-readable output for CI.

WHY THIS EXISTS
Zone 4 reports `model_accuracy` as null because nothing had ever been measured,
and a figure nobody can derive is worse than a blank one. This is the harness
that would let us fill it in honestly — and, just as usefully, the thing that
catches the reader silently getting worse after a dependency bump.

WHAT IT DOES NOT DO
Five photographs cannot support a published accuracy claim. Treat the number as
a regression signal and a way to compare two configurations on identical input,
not as a statistic to put in front of a judge. It says so in the summary line
for exactly that reason.

HOW A FIELD IS SCORED
Four outcomes, and the third is the one most naive harnesses get wrong:

  correct    the reader found a value ground truth accepts
  wrong      the reader found a value ground truth rejects
  missed     ground truth has a value and the reader returned nothing
  abstained  ground truth has NO value and the reader returned nothing

`abstained` is a pass. A batch number that was never in the photograph should
come back empty, and a reader that invents one is doing the worst possible
thing on a medicine-verification screen. Counting silence as failure would
reward exactly that.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ML_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ML_ROOT / "data"
GROUND_TRUTH = DATA_DIR / "ground_truth.json"

# The service is normally started with ml-service as the working directory, so
# `app` is importable. Run as a script from anywhere it is not — put the root on
# the path rather than making the caller remember to cd.
if str(ML_ROOT) not in sys.path:
    sys.path.insert(0, str(ML_ROOT))

# Fields we score, mapped to the key the extractor returns them under. The
# engine says `mfg_name` where the API contract says `manufacturer`; scoring the
# contract name against the raw engine output silently reads nothing and reports
# a perfect miss rate, which is exactly what this harness did on its first run.
FIELDS: dict[str, str] = {
    "batch_number": "batch_number",
    "drug_name": "drug_name",
    "manufacturer": "mfg_name",
    "mfg_date": "mfg_date",
    "exp_date": "exp_date",
}

MONTH_RE = re.compile(r"^(\d{1,2})[/\-.](\d{2}|\d{4})$")


def _squash(value: str) -> str:
    """Uppercase, strip everything that is not a letter or digit."""
    return re.sub(r"[^A-Z0-9]", "", (value or "").upper())


def _canonical_month(value: str | None) -> str | None:
    """Reduce a date to MM/YYYY, or None if it is not a month we recognise.

    Strips print dates a dozen ways — APR.25, 04/2025, 04-25 — and the meaning
    is the same in each. Comparing raw strings would score the reader on the
    label's typography.
    """
    if not value:
        return None
    match = MONTH_RE.match(value.strip())
    if not match:
        return None
    month, year = match.group(1), match.group(2)
    if len(year) == 2:
        year = f"20{year}"
    return f"{int(month):02d}/{year}"


def _name_matches(found: str, accepted: list[str]) -> bool:
    """Whether a read name is the accepted name, ignoring how words were split.

    Deliberately NOT a fuzzy score. Measured on these very photos, no similarity
    threshold separates a good read from a bad one: "ELIWE" for "Eliwel" — a
    dropped letter — scores 91, while "Centaur CENTAUR PHARMA CEUTICALS PVT LTD"
    for "Centaur Pharmaceuticals Pvt. Ltd." — entirely correct, with the logo
    read twice — scores 89. Any cutoff that passes the second passes the first.

    What actually separates them is a rule, not a number. A correct read may
    carry EXTRA text (a duplicated logo, an address, a strength the reference
    omits) and may stop early at a WORD boundary, because the reader saw fewer
    boxes. What it may never do is truncate a word part-way, which is what
    "ELIWE" and "OLAFAT" do — and what turns a name into a different name.

    So two things count as a match:
      - the accepted name, squashed, appears inside the read value; or
      - the read value is exactly the first N words of the accepted name.
    """
    read = _squash(found)
    if not read:
        return False

    for candidate in accepted:
        squashed = _squash(candidate)
        if not squashed:
            continue
        # Read everything the reference has, plus extra around it.
        if squashed in read:
            return True
        # Stopped early, but on a word boundary rather than mid-word.
        prefix = ""
        for word in candidate.split():
            prefix += _squash(word)
            if prefix == read:
                return True
    return False


def _matches(field: str, found: str, accepted: list[str]) -> bool:
    """Whether a read value counts as one of the accepted answers."""
    if field in ("mfg_date", "exp_date"):
        canonical = _canonical_month(found)
        return canonical is not None and canonical in {_canonical_month(a) for a in accepted}

    if field == "batch_number":
        # Exact after punctuation. A batch number is an identifier; "close" is
        # not a property it has, and a near-miss looks up the wrong row.
        squashed = _squash(found)
        return bool(squashed) and squashed in {_squash(a) for a in accepted}

    return _name_matches(found, accepted)


def score_one(field: str, found: str | None, spec: dict[str, Any]) -> str:
    """Grade a single field. Returns correct/wrong/missed/abstained."""
    accepted = spec.get("accept") or []
    # `tolerate` marks a value a human might defensibly read but which ground
    # truth does not require — an unlabelled number that may or may not be a
    # batch code. Neither credited nor penalised.
    tolerated = spec.get("tolerate") or []

    if not (found or "").strip():
        return "abstained" if not accepted else "missed"
    if not accepted:
        if tolerated and _matches(field, found, tolerated):
            return "tolerated"
        return "wrong"
    if _matches(field, found, accepted):
        return "correct"
    if tolerated and _matches(field, found, tolerated):
        return "tolerated"
    return "wrong"


def run(images: list[Path], truth: dict[str, Any]) -> dict[str, Any]:
    """Read every image and grade it. Imports the engine lazily.

    Goes through `engine_select` rather than importing one engine directly, so
    OCR_ENGINE picks what is measured. Calling `extract_medicine_info` here made
    `OCR_ENGINE=llm scripts/ocr_accuracy.py` silently grade the regex engine and
    report it as the LLM's score — a comparison that looks valid and is not.
    """
    from app.ocr.engine_select import extract, selected_engine

    print(f"engine: {selected_engine()}\n")

    results: dict[str, Any] = {}
    for path in images:
        spec = truth[path.name]
        try:
            read = extract(path.read_bytes())
        except Exception as exc:  # one bad photo must not end the run
            results[path.name] = {"error": f"{type(exc).__name__}: {exc}"}
            continue

        fields = {}
        for field, engine_key in FIELDS.items():
            found = read.get(engine_key)
            fields[field] = {
                "found": found,
                "outcome": score_one(field, found, spec.get(field, {})),
            }
        results[path.name] = {"fields": fields}
    return results


def summarise(results: dict[str, Any]) -> dict[str, Any]:
    """Per-field and overall tallies."""
    per_field: dict[str, dict[str, int]] = {
        f: {"correct": 0, "wrong": 0, "missed": 0, "abstained": 0, "tolerated": 0} for f in FIELDS
    }
    for outcome in results.values():
        for field, detail in (outcome.get("fields") or {}).items():
            per_field[field][detail["outcome"]] += 1

    totals = {"correct": 0, "wrong": 0, "missed": 0, "abstained": 0, "tolerated": 0}
    for counts in per_field.values():
        for key, value in counts.items():
            totals[key] += value

    # Graded = everything the harness has an opinion about. `tolerated` is
    # excluded from both sides rather than silently counted as a pass.
    graded = totals["correct"] + totals["wrong"] + totals["missed"] + totals["abstained"]
    accuracy = (totals["correct"] + totals["abstained"]) / graded if graded else 0.0
    return {
        "per_field": per_field,
        "totals": totals,
        "accuracy": accuracy,
        "graded": graded,
    }


def render(results: dict[str, Any], summary: dict[str, Any]) -> None:
    mark = {
        "correct": "ok  ",
        "abstained": "ok- ",
        "wrong": "WRONG",
        "missed": "MISS",
        "tolerated": "n/a ",
    }
    for name, outcome in results.items():
        if "error" in outcome:
            print(f"\n{name}\n  ERROR {outcome['error']}")
            continue
        print(f"\n{name}")
        for field, detail in outcome["fields"].items():
            found = detail["found"]
            shown = "—" if not found else str(found)[:44]
            print(f"  {mark[detail['outcome']]:<6} {field:<14} {shown}")

    print("\n" + "-" * 62)
    print(f"{'field':<16}{'ok':>5}{'ok-':>6}{'wrong':>7}{'miss':>6}{'n/a':>5}")
    for field, counts in summary["per_field"].items():
        print(
            f"{field:<16}{counts['correct']:>5}{counts['abstained']:>6}"
            f"{counts['wrong']:>7}{counts['missed']:>6}{counts['tolerated']:>5}"
        )
    totals = summary["totals"]
    print("-" * 62)
    print(
        f"{'TOTAL':<16}{totals['correct']:>5}{totals['abstained']:>6}"
        f"{totals['wrong']:>7}{totals['missed']:>6}{totals['tolerated']:>5}"
    )
    print(
        f"\naccuracy {summary['accuracy'] * 100:.1f}%  "
        f"({totals['correct'] + totals['abstained']}/{summary['graded']} graded fields)"
    )
    print("ok- = correctly returned nothing for a field that is not in the photo.")
    print(
        f"\nBaseline over {len(results)} photographs. Useful for comparing two "
        "configurations\non identical input and for catching regressions — far too "
        "small to publish."
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="emit JSON instead of a table")
    parser.add_argument("--only", help="score a single image, e.g. med2.jpeg")
    args = parser.parse_args()

    truth = {k: v for k, v in json.loads(GROUND_TRUTH.read_text()).items() if not k.startswith("_")}
    names = [args.only] if args.only else sorted(truth)
    missing = [n for n in names if n not in truth]
    if missing:
        print(f"no ground truth for: {', '.join(missing)}", file=sys.stderr)
        return 2

    images = [DATA_DIR / n for n in names]
    absent = [p.name for p in images if not p.exists()]
    if absent:
        print(f"image file not found: {', '.join(absent)}", file=sys.stderr)
        return 2

    results = run(images, truth)
    summary = summarise(results)

    if args.json:
        print(json.dumps({"results": results, "summary": summary}, indent=2))
    else:
        render(results, summary)

    # Non-zero when the reader produced a value ground truth rejects. A miss is
    # disappointing; a confident wrong answer on a batch number is the failure
    # that matters, so only that fails a build.
    return 1 if summary["totals"]["wrong"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
