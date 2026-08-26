import re

PATTERNS = {
    "batch_number": re.compile(
        r"(?:B\.?\s*NO\.?|BATCH|LOT|B\.N\.|B/N)\s*[:\-]?\s*([A-Z0-9\-/]+)",
        re.IGNORECASE,
    ),
    "mfg_date": re.compile(
        r"(?:MFG\.?\s*DT\.?|MFG\.?\s*DATE|MFG\.?|MDF|MFR)\s*[:\.]?\s*([A-Z0-9]{3}\.?[0-9]{2,4}|[0-9]{2}[/\-\.][0-9]{2,4})",
        re.IGNORECASE,
    ),
    "exp_date": re.compile(
        r"(?:EXP\.?\s*DT\.?|EXP\.?\s*DATE|EXPIRY|EXP\.?)\s*[:\.]?\s*([A-Z0-9]{3}\.?[0-9]{2,4}|[0-9]{2}[/\-\.][0-9]{2,4})",
        re.IGNORECASE,
    ),
    "mfg_lic_no": re.compile(
        r"(?:MFG\.?\s*LIC\.?\s*NO\.?|LIC\.?\s*NO|M\.L\.)\s*[:\-]?\s*([A-Z0-9\-/]+)",
        re.IGNORECASE,
    ),
}
