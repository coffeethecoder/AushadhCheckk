"""Validated input types shared by request schemas (CLAUDE.md §3.3)."""

import re
import unicodedata
from typing import Annotated

from pydantic import BeforeValidator, Field

# Every non-alphanumeric character that occurs in the CDSCO registry's batch
# numbers, plus space. Anything else — `<`, `=`, `;`, NUL, emoji — cannot match a
# published batch, and NUL made Postgres raise a 500.
_BATCH_CHARS = re.compile(r"[A-Za-z0-9 \-,:?.()/&+]*")


def _clean_batch(value: object) -> object:
    """NFKC-fold and drop invisible characters, then allowlist.

    NFKC turns a full-width batch (U+FF34 U+FF15 ... from CJK keyboards and
    some PDFs) into plain `T5...`; without it a recalled batch typed that way came back
    `no_alert_on_record`. Format characters (zero-width space and friends) are
    removed, never matched. Nothing visible is dropped: a disallowed character
    rejects the value, because silently deleting one could turn a non-match into
    a match against a different batch (I1).
    """
    if not isinstance(value, str):
        return value
    folded = unicodedata.normalize("NFKC", value)
    folded = "".join(c for c in folded if unicodedata.category(c) != "Cf").strip()
    if not _BATCH_CHARS.fullmatch(folded):
        raise ValueError(
            "Batch numbers contain only letters, digits, spaces and - , : ? . ( ) / & +"
        )
    return folded


# Must be present: an inventory item, a report that names a batch.
BatchNumber = Annotated[str, BeforeValidator(_clean_batch), Field(min_length=1, max_length=100)]
# May be blank: a scan (blank is `not_in_registry`, Work Breakdown §445) and
# bulk rows (a blank cell is a row the service skips, not a reason to reject the file).
BatchNumberOrBlank = Annotated[str, BeforeValidator(_clean_batch), Field(max_length=100)]
