"""Deterministic Indian State Extraction and CDSCO Regulatory Zone Mapping."""

import re
from functools import lru_cache
from typing import Final

# Standard Unknown/Fallback Labels
UNKNOWN_STATE: Final[str] = "Others / Unspecified"
UNKNOWN_ZONE: Final[str] = "Other"

# CDSCO Regulatory Zones
VALID_ZONES: Final[set[str]] = {
    "North",
    "South",
    "East",
    "West",
    "Central",
    "North-East",
}

# State to Zone Canonical Mapping
STATE_TO_ZONE: Final[dict[str, str]] = {
    # North
    "Himachal Pradesh": "North",
    "Punjab": "North",
    "Haryana": "North",
    "Uttarakhand": "North",
    "Uttar Pradesh": "North",
    "Delhi": "North",
    "Jammu & Kashmir": "North",
    "Chandigarh": "North",
    "Ladakh": "North",
    # West
    "Maharashtra": "West",
    "Gujarat": "West",
    "Goa": "West",
    "Rajasthan": "West",
    "Daman & Diu": "West",
    "Dadra & Nagar Haveli": "West",
    # South
    "Karnataka": "South",
    "Tamil Nadu": "South",
    "Telangana": "South",
    "Andhra Pradesh": "South",
    "Kerala": "South",
    "Puducherry": "South",
    # East
    "West Bengal": "East",
    "Bihar": "East",
    "Odisha": "East",
    "Jharkhand": "East",
    "Andaman & Nicobar": "East",
    # Central
    "Madhya Pradesh": "Central",
    "Chhattisgarh": "Central",
    # North-East
    "Assam": "North-East",
    "Sikkim": "North-East",
    "Meghalaya": "North-East",
    "Manipur": "North-East",
    "Mizoram": "North-East",
    "Nagaland": "North-East",
    "Tripura": "North-East",
    "Arunachal Pradesh": "North-East",
}

# Reverse Mapping: Zone -> List of States
ZONE_TO_STATES: Final[dict[str, list[str]]] = {}
for _state, _zone in STATE_TO_ZONE.items():
    ZONE_TO_STATES.setdefault(_zone, []).append(_state)


# Deterministic state extraction patterns with word boundaries and pharma industrial hubs
# Ordered strategically (e.g. specific full names and state abbreviations before overlapping generic terms)
_RAW_PATTERNS: list[tuple[str, list[str]]] = [
    (
        "Himachal Pradesh",
        [
            r"\bHIMACHAL\s*PRADESH\b",
            r"\bH\.?\s*P\.?\b",
            r"\b(SOLAN|BADDI|NALAGARH|PAONTA\s*SAHIB|PAONTA|SIRMOUR|SIRMAUR|KALA\s*AMB|UNA|MEHATPUR|JHARMAJRI|BAROTIWALA|BHATOLIKALAN|MANPURA|LODHIMAJRA|KATHA)\b",
        ],
    ),
    (
        "Uttarakhand",
        [
            r"\b(UTTARAKHAND|UTTARANCHAL)\b",
            r"\bU\.?\s*K\.?\b",
            r"\b(HARIDWAR|HARDWAR|ROORKEE|DEHRADUN|KASHIPUR|PANTNAGAR|SIDCUL|BHAGWANPUR|RUDRAPUR|SELAQUI|UDHAM\s*SINGH\s*NAGAR|LAKSHAR)\b",
        ],
    ),
    (
        "Gujarat",
        [
            r"\bGUJARAT\b",
            r"\b(AHMEDABAD|VADODARA|BARODA|SURAT|ANKLESHWAR|MEHSANA|INDRAD|CHANGODAR|SANAND|KALOL|KADI|CHHATRAL|VAPI|MATODA|SARKHEJ|MORAIYA|KACHCHH|KUTCH|BHARUCH|GANDHINAGAR|HALOL|NADIAD|ANAND|NAVSARI|VALSAD)\b",
        ],
    ),
    (
        "Maharashtra",
        [
            r"\bMAHARASHTRA\b",
            r"\bM\.?\s*H\.?\b",
            r"\b(MUMBAI|BOMBAY|PUNE|AURANGABAD|NAGPUR|TARAPUR|BOISAR|PALGHAR|THANE|MIDC|KURLA|ANDHERI|DOMBIVLI|NAVI\s*MUMBAI|SATARA|NASHIK|WALUJ|CHIKALTHANA|TTC|AMBERNATH|BADLAPUR|KALYAN|KANDIVALI|WORLI)\b",
        ],
    ),
    (
        "Goa",
        [
            r"\bGOA\b",
            r"\b(VERNA|MADKAI|TIVIM|CUNDAIM|PONDA|CORLIM|SALCETE|PANJIM|PANAJI|MARGAO)\b",
        ],
    ),
    (
        "Madhya Pradesh",
        [
            r"\bMADHYA\s*PRADESH\b",
            r"\bM\.?\s*P\.?\b",
            r"\b(INDORE|PITHAMPUR|BHOPAL|MANDIDEEP|DEWAS|UJJAIN|GWALIOR|JABALPUR|MALANPUR|MAXI\s*ROAD)\b",
        ],
    ),
    (
        "Tamil Nadu",
        [
            r"\bTAMIL\s*NADU\b",
            r"\bT\.?\s*N\.?\b",
            r"\b(CHENNAI|MADRAS|MADURAI|COIMBATORE|HOSUR|MARAMALAINAGAR|ALATHUR|KANCHEEPURAM|GUINDY|AMBATTUR|CUDDALORE|THIRUVALLUR|SRIPERUMBUDUR)\b",
        ],
    ),
    (
        "Telangana",
        [
            r"\bTELANGANA\b",
            r"\b(HYDERABAD|SECUNDERABAD|MEDCHAL|BOLLARAM|JEEDIMETLA|PASHAMYLARAM|KAZIPALLY|SANATHNAGAR|CHERLAPALLY|NACHARAM|MALKAPUR|KOTHUR|SHADNAGAR|RANGA\s*REDDY)\b",
        ],
    ),
    (
        "Andhra Pradesh",
        [
            r"\bANDHRA\s*PRADESH\b",
            r"\bA\.?\s*P\.?\b",
            r"\b(VISAKHAPATNAM|VIZAG|VIJAYAWADA|GUNTUR|TIRUPATI|SRICITY|JN\s*PHARMA\s*CITY|PARAWADA|CHITTOOR|NELLORE)\b",
        ],
    ),
    (
        "Karnataka",
        [
            r"\bKARNATAKA\b",
            r"\b(BENGALURU|BANGALORE|PEENYA|BOMMASANDRA|MYSORE|MYSURU|JIGANI|BIDADI|VEERASANDRA|DOBBASPET|ATTIBELE|BELGAUM|BELAGAVI|HUBLI|DHARWAD|MANGALORE)\b",
        ],
    ),
    (
        "Kerala",
        [
            r"\bKERALA\b",
            r"\b(COCHIN|KOCHI|THIRUVANANTHAPURAM|TRIVANDRUM|ERNAKULAM|THRISSUR|PALAKKAD|ALUVA|KALAMASSERY|KORATTY|KOTTAKAL)\b",
        ],
    ),
    (
        "Punjab",
        [
            r"\bPUNJAB\b",
            r"\b(LUDHIANA|AMRITSAR|MOHALI|DERABASSI|DERA\s*BASSI|CHANDIGARH|ZIRAKPUR|RAJPURA|PATIALA|JALANDHAR|BHATINDA|SANGRUR)\b",
        ],
    ),
    (
        "Haryana",
        [
            r"\bHARYANA\b",
            r"\b(GURGAON|GURUGRAM|FARIDABAD|MANESAR|SONEPAT|SONIPAT|KUNDLI|RAI|PANIPAT|AMBALA|KARNAL|ROHTAK|HISAR|BAHADURGARH|PANCHKULA|YAMUNANAGAR)\b",
        ],
    ),
    (
        "Uttar Pradesh",
        [
            r"\bUTTAR\s*PRADESH\b",
            r"\bU\.?\s*P\.?\b",
            r"\b(NOIDA|GREATER\s*NOIDA|GHAZIABAD|LUCKNOW|KANPUR|VARANASI|AGRA|MEERUT|SAHARANPUR|ALIGARH|BAREILLY|MORADABAD|UNNAO|MATHURA)\b",
        ],
    ),
    (
        "Delhi",
        [
            r"\b(DELHI|NEW\s*DELHI)\b",
            r"\b(OKHLA|MAYAPURI|NARELA|BAWANA|KIRTI\s*NAGAR|PATPARGANJ|JHILMIL|MANGOLPURI|CONNAUGHT\s*PLACE|DILSHAD\s*GARDEN)\b",
        ],
    ),
    (
        "Rajasthan",
        [
            r"\bRAJASTHAN\b",
            r"\b(JAIPUR|ALWAR|BHIWADI|JODHPUR|UDAIPUR|KOTA|NEEMRANA|SITAPURA|VKI\s*AREA|ABU\s*ROAD)\b",
        ],
    ),
    (
        "West Bengal",
        [
            r"\bWEST\s*BENGAL\b",
            r"\bW\.?\s*B\.?\b",
            r"\b(KOLKATA|CALCUTTA|HOWRAH|HOOGHLY|SILIGURI|DURGAPUR|ASANSOL|SALT\s*LAKE|SECTOR\s*V|KALYANI)\b",
        ],
    ),
    (
        "Sikkim",
        [
            r"\bSIKKIM\b",
            r"\b(GANGTOK|RANIPOOL|MAMRING|KUMREK|MAJHITAR|NAMCHI|SAMARDUNG|SINGTAM|MELLI|BARDANG)\b",
        ],
    ),
    (
        "Assam",
        [
            r"\bASSAM\b",
            r"\b(GUWAHATI|KAMRUP|DISPUR|TINSUKIA|DIBRUGARH|SILCHAR|JORHAT|AMINGAON|CHAYGAON|PALASBARI)\b",
        ],
    ),
    (
        "Bihar",
        [
            r"\bBIHAR\b",
            r"\b(PATNA|HAJIPUR|MUZAFFARPUR|GAYA|BHAGALPUR|FATUHA)\b",
        ],
    ),
    (
        "Odisha",
        [
            r"\b(ODISHA|ORISSA)\b",
            r"\b(BHUBANESWAR|CUTTACK|ROURKELA|BALASORE|SAMBALPUR)\b",
        ],
    ),
    (
        "Jharkhand",
        [
            r"\bJHARKHAND\b",
            r"\b(RANCHI|JAMSHEDPUR|DHANBAD|BOKARO|TUPUDANA)\b",
        ],
    ),
    (
        "Chhattisgarh",
        [
            r"\bCHHATTISGARH\b",
            r"\bC\.?\s*G\.?\b",
            r"\b(RAIPUR|BHILAI|BILASPUR|URLA|BHANPURI)\b",
        ],
    ),
    (
        "Jammu & Kashmir",
        [
            r"\b(JAMMU\s*&?\s*KASHMIR|JAMMU\s*AND\s*KASHMIR)\b",
            r"\bJ\s*&\s*K\b",
            r"\b(JAMMU|SRINAGAR|SAMBA|KATHUA|BARI\s*BRAHMANA|LASSIPORA)\b",
        ],
    ),
    (
        "Puducherry",
        [
            r"\b(PUDUCHERRY|PONDICHERRY)\b",
            r"\b(PIPT|SEDARAPET|METTUPALAYAM|KORUMAMPET)\b",
        ],
    ),
    (
        "Daman & Diu",
        [
            r"\b(DAMAN|DIU|SILVASSA|DADRA|NAGAR\s*HAVELI|DADRA\s*&\s*NAGAR\s*HAVELI)\b",
        ],
    ),
]

_COMPILED_PATTERNS: list[tuple[str, list[re.Pattern[str]]]] = [
    (state, [re.compile(p, re.IGNORECASE) for p in patterns]) for state, patterns in _RAW_PATTERNS
]


@lru_cache(maxsize=16384)
def extract_state(text: str | None) -> str:
    """Extract and normalize an Indian state name from manufacturer/address text deterministically.

    Args:
        text: Raw text string (e.g. manufacturer name, license, or address block).

    Returns:
        Canonical Indian state name or 'Others / Unspecified' if no match is found.
    """
    if not text or not text.strip():
        return UNKNOWN_STATE

    clean = text.strip()

    for state, compiled_regexes in _COMPILED_PATTERNS:
        for pattern in compiled_regexes:
            if pattern.search(clean):
                return state

    return UNKNOWN_STATE


@lru_cache(maxsize=256)
def get_zone_for_state(state: str) -> str:
    """Get the CDSCO regulatory zone corresponding to an Indian state.

    Args:
        state: State name string.

    Returns:
        One of 'North', 'South', 'East', 'West', 'Central', 'North-East', or 'Other'.
    """
    return STATE_TO_ZONE.get(state, UNKNOWN_ZONE)
