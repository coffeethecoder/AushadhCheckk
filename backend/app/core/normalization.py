"""Deterministic normalization utilities for batch, drug, manufacturer, and dates."""

import re
from datetime import date, datetime


def normalize_batch_number(raw_batch: str) -> str:
    """Normalize batch number deterministically.

    Rules:
    1. Strip leading and trailing whitespace.
    2. Convert to uppercase.
    3. Remove all internal whitespace (spaces, tabs, newlines).
    4. Maintain literal characters ('-', '/', '.', etc.).

    Example: ' ab 1234 ' -> 'AB1234'
    """
    if not raw_batch:
        return ""
    stripped = raw_batch.strip().upper()
    # Remove all internal whitespace characters
    return re.sub(r"\s+", "", stripped)


def is_searchable_batch(normalized_batch: str) -> bool:
    """Whether a normalised batch number is worth searching for.

    A batch number must contain at least one letter or digit. `---`, `...` and
    `///` are nonsensical rather than merely unmatched, and Work Breakdown §445
    routes those to `not_in_registry` — "we could not search" — instead of
    `no_alert_on_record`, which claims a search actually ran.

    Deliberately *not* a character allowlist. CDSCO batch numbers in the live
    registry legitimately contain commas, parentheses, `+`, `&` and `:` — 50 of
    them do — so stripping to a tidy character set would silently break lookups
    for real recalled batches.
    """
    return any(ch.isalnum() for ch in normalized_batch)


def normalize_manufacturer_name(raw_mfg: str) -> str:
    """Normalize manufacturer name for deterministic canonical matching.

    Rules:
    1. Strip leading/trailing whitespace and convert to uppercase.
    2. Remove common prefix notations ('M/S.', 'M/S', 'MESSRS').
    3. Collapse multiple whitespace characters into a single space.

    Example: 'M/s Sun Pharma Laboratories Ltd.' -> 'SUN PHARMA LABORATORIES LTD.'
    """
    if not raw_mfg:
        return ""
    cleaned = raw_mfg.strip().upper()

    # Remove leading M/S prefixes and any leftover leading punctuation/whitespace
    cleaned = re.sub(r"^(?:M/S\.?|MESSRS\.?|M/S\s+)\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"^[,\.\s]+", "", cleaned)

    # Collapse multiple whitespace and cap at 255 chars
    res = re.sub(r"\s+", " ", cleaned).strip()
    return res[:255].strip()


def normalize_drug_name(raw_drug: str) -> str:
    """Normalize drug name for canonical matching.

    Rules:
    1. Strip leading and trailing whitespace.
    2. Collapse multiple whitespace into a single space.
    3. Convert to uppercase.

    Example: '  Paracetamol   Tablets IP  500mg ' -> 'PARACETAMOL TABLETS IP 500MG'
    """
    if not raw_drug:
        return ""
    cleaned = raw_drug.strip().upper()
    res = re.sub(r"\s+", " ", cleaned)
    return res[:255].strip()


def parse_date_flexible(raw_date: str | None) -> date | None:
    """Parse diverse date formats from CDSCO reports into a standard Python date.

    Supported formats:
    - DD/MM/YYYY, DD-MM-YYYY, DD.MM.YYYY
    - MM/YYYY, MM-YYYY, MM.YYYY
    - MM/YY, MM-YY, MM.YY
    - Mon-YYYY, Month-YYYY (e.g. 'Jan-2025', 'February 2026')
    - Mon-YY (e.g. 'Jan-25')
    - YYYY-MM-DD (ISO)

    When day is omitted, defaults to the 1st of the month.
    Returns None if date cannot reasonably be parsed.
    """
    if not raw_date or not raw_date.strip():
        return None

    cleaned = raw_date.strip()

    # Try standard ISO first
    try:
        return date.fromisoformat(cleaned)
    except ValueError:
        pass

    # List of explicit strptime formats to try
    date_formats = [
        # Full dates
        "%d/%m/%Y",
        "%d-%m-%Y",
        "%d.%m.%Y",
        "%d/%m/%y",
        "%d-%m-%y",
        # Month/Year 4-digit
        "%m/%Y",
        "%m-%Y",
        "%m.%Y",
        "%b-%Y",
        "%B-%Y",
        "%b %Y",
        "%B %Y",
        "%b/%Y",
        # Month/Year 2-digit
        "%m/%y",
        "%m-%y",
        "%m.%y",
        "%b-%y",
        "%b/%y",
    ]

    for fmt in date_formats:
        try:
            dt = datetime.strptime(cleaned, fmt)
            return date(dt.year, dt.month, dt.day if "%d" in fmt else 1)
        except ValueError:
            continue

    return None
