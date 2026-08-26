"""Export the registry's names as an OCR vocabulary for the ML service.

    cd backend && .venv/bin/python scripts/export_ocr_vocabulary.py

Writes ml-service/data/manufacturer_dictionary.txt.

WHY THIS EXISTS
Reading a name off a strip is a ranking problem: the reader produces dozens of
candidates and the biggest text usually wins, which on a medicine pack is the
strength, the price, or a fragment of the logo. A registry match breaks those
ties with knowledge instead of geometry.

MANUFACTURERS ONLY — AND THIS PART MATTERS
A drug dictionary was built from the same registry and then thrown away,
because the registry is a list of products that FAILED quality testing, not a
list of Indian medicine brands. Measured against the sample photos, it scored
garbage ABOVE every correct answer:

    BATHING      (garbage)  100    matched "PERMITOP ANTISCABIES BATHING BAR"
    ABLETS       (garbage)   75    matched "02 TABLETS"
    EPLUS        (garbage)   71    matched "EMIZ PLUS"
    GLIPVASMET   (correct)   60
    TENDOHEAL    (correct)   57
    Sinarest     (correct)   15

None of the brands on the sample strips are in the registry — they have never
been recalled — while ordinary words that ARE in it ("BATHING", "TABLETS",
"PLUS") match OCR fragments perfectly. The vocabulary is anti-correlated with
the thing it was meant to rank.

Manufacturers are a different case and do work. They are real companies rather
than recalled products, and the three the reader was missing — Morepen,
Signature Phytochemical, Apple Formulations — each match at 100.

INVARIANT I1
This is extraction assistance and nothing else. A name matching the registry
makes the reader more likely to offer it on the confirmation screen; it has no
bearing on the verdict, which stays an exact batch lookup. Being absent from
this file is not evidence of anything — CDSCO lists only what has been tested.

STALENESS
A committed snapshot, deliberately. The ML service has no database access, and
a vocabulary that lags a month behind ranks candidates very slightly worse —
which is not a correctness problem. Re-run after a large ingest.
"""

from __future__ import annotations

import asyncio
import re
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import select

from app.db import AsyncSessionLocal
from app.models.manufacturer import Manufacturer

OUT_DIR = BACKEND_DIR.parent / "ml-service" / "data"

# CDSCO records the maker as free text, and it arrives with the address glued
# on: "MOREPEN LABORATORIES LIMITED PLOT NO 12B SECTOR...". Everything from the
# first address word onwards is dropped — a reader will never see the address as
# part of the name it is trying to match.
ADDRESS_START = re.compile(
    r"\b(?:PLOT|SURVEY|KHASRA|SECTOR|PHASE|VILLAGE|VILL|TEHSIL|DISTT?|DISTRICT|"
    r"ROAD|MARG|STREET|NAGAR|INDUSTRIAL|IND\.?|ESTATE|AREA|GIDC|SIDCUL|HSIIDC|"
    r"UNIT\s*NO|GALA|BLOCK|FLOOR|P\.?O\.?|PIN|AT\s*&?\s*POST|OPP)\b",
    re.IGNORECASE,
)

# Role words CDSCO prefixes to the name, sometimes several at once.
ROLE_PREFIX = re.compile(
    r"^(?:ALLEGEDLY\s+)?(?:MFD|MFG|MANUFACTURED|MARKETED)?\s*(?:BY)?\s*[:\-]?\s*"
    r"(?:M/S\.?|MESSRS\.?)?\s*",
    re.IGNORECASE,
)

# Below this a "name" is an initial or a stray token, and it would match far too
# much of the label.
MIN_LENGTH = 4


def _tidy(text: str) -> str:
    text = re.sub(r"[\s,\.;:\-]+$", "", text).strip()
    return re.sub(r"\s+", " ", text)


def clean_manufacturer(raw: str) -> str:
    """Reduce a registry entry to the company name a reader could see on a pack.

    CDSCO records the maker as free text with the address glued on, in two
    styles: "MOREPEN LABORATORIES LIMITED PLOT NO 12B SECTOR..." and "ABBOTT
    INDIA LIMITED, L 18/19, VERNA". The first needs a keyword cut, the second
    just needs the first comma — an address almost always follows one, and
    company names almost never contain one.
    """
    if not raw:
        return ""
    text = re.sub(r"\s+", " ", raw).strip().upper()
    text = ROLE_PREFIX.sub("", text, count=1)

    text = text.split(",")[0]
    cut = ADDRESS_START.search(text)
    if cut:
        text = text[: cut.start()]

    text = _tidy(text)
    return text if len(text) >= MIN_LENGTH else ""


def write(path: Path, names: set[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    ordered = sorted(names)
    path.write_text("\n".join(ordered) + "\n", encoding="utf-8")
    print(f"  {path.relative_to(BACKEND_DIR.parent)}: {len(ordered)} names")


async def main() -> int:
    async with AsyncSessionLocal() as session:
        makers = (await session.execute(select(Manufacturer.name))).scalars().all()

    maker_names = {c for c in (clean_manufacturer(m) for m in makers) if c}

    print(f"Read {len(makers)} manufacturers from the registry.")
    write(OUT_DIR / "manufacturer_dictionary.txt", maker_names)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
