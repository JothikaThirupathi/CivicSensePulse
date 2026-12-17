"""Centralized configuration, canonical mappings, and business constants for CivicPulse."""

from pathlib import Path

# Project paths
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
DUCKDB_DIR = DATA_DIR / "duckdb"
PARQUET_DIR = DATA_DIR / "parquet"
DB_PATH = DUCKDB_DIR / "civicpulse.duckdb"
SQL_DIR = PROJECT_ROOT / "sql"
REPORTS_DIR = PROJECT_ROOT / "reports"
FIGURES_DIR = REPORTS_DIR / "figures"
DOCS_DIR = PROJECT_ROOT / "docs"

TARGETS_FILE = "VUVL_dockets_targets.csv"
PLANNED_SHUTDOWNS_FILE = "planned_shutdowns.csv"

# Columns containing Personal Identifiable Information (stripped on read)
PII_COLUMNS = ("CONSUMER_NAME", "CONTACT")

# Required raw CSV header columns
REQUIRED_RAW_COLUMNS = (
    "DOCKET_NO",
    "LOGGED_AT",
    "CLOSED_AT",
    "NATURE",
    "SUBDIVISION",
    "STATUS",
    "MODE",
    "CONSUMER_NAME",
    "CONTACT",
    "FEEDER",
    "CONS_CAT",
)

# Timestamp formats observed in client exports
TIMESTAMP_FORMATS = (
    "%d-%m-%Y %H:%M",
    "%d/%m/%y %I:%M %p",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%d %H:%M:%S",
    "%d/%m/%Y %H:%M",
)

# Files exported in UTC requiring +05:30 IST shift (BRD Open Point 6)
UTC_SHIFT_FILES = {"VUVL_dockets_2026_08.csv"}
IST_OFFSET_MINUTES = 330

# Canonical complaint category mapping (BRD Sec 8 & 11.4)
NATURE_CANONICAL_MAP = {
    "NO SUPPLY": "NO SUPPLY",
    "NO SUPPLY - AREA": "NO SUPPLY",
    "SUPPLY FAILURE": "NO SUPPLY",
    "NO SUPPLY (FOC)": "NO SUPPLY",
    "LINE SNAPPED": "LINE SNAPPED",
    "TRANSFORMER": "TRANSFORMER",
    "VOLTAGE": "VOLTAGE",
    "VOLTAGE FLUCTUATION": "VOLTAGE",
    "LOW VOLTAGE": "VOLTAGE",
    "METER": "METER",
    "METER FAULTY": "METER",
    "STREET LIGHT": "STREET LIGHT",
    "BILLING": "BILLING",
    "NEW CONNECTION": "NEW CONNECTION",
    "TEST": "TEST",
}

OUT_OF_SCOPE_NATURES = {"BILLING", "NEW CONNECTION"}

# Canonical subdivision mapping (BRD Sec 8 & 11.5)
SUBDIVISION_CANONICAL_MAP = {
    "BUTIBORI": "BUTIBORI",
    "DHARAMPETH": "DHARAMPETH",
    "DHARAMPETH S/DN": "DHARAMPETH",
    "GANDHIBAGH": "GANDHIBAGH",
    "HINGNA": "HINGNA",
    "HINGNA (R)": "HINGNA",
    "KAMPTEE": "KAMPTEE",
    "KAMPTI": "KAMPTEE",
    "KATOL": "KATOL",
    "MAHAL": "MAHAL",
    "MANEWADA": "MANEWADA",
    "NANDANVAN": "NANDANVAN",
    "SADAR": "SADAR",
    "SAONER": "SAONER",
    "SITABULDI": "SITABULDI",
    "TRIMURTI NAGAR": "TRIMURTI NAGAR",
    "UMRED": "UMRED",
    "": "UNALLOCATED",
}

# Subdivision classification (BRD R19 & Open Point 4)
# area_type preserves URBAN / RURAL / MIXED / UNALLOCATED.
# sop_area_class assigns REGULATORY SoP tier (MIXED subdivisions default to RURAL
# pending formal client sign-off; UNALLOCATED defaults to RURAL conservatively).
SUBDIVISION_METADATA = {
    "DHARAMPETH": ("URBAN", "URBAN"),
    "GANDHIBAGH": ("URBAN", "URBAN"),
    "MAHAL": ("URBAN", "URBAN"),
    "MANEWADA": ("URBAN", "URBAN"),
    "NANDANVAN": ("URBAN", "URBAN"),
    "SADAR": ("URBAN", "URBAN"),
    "SITABULDI": ("URBAN", "URBAN"),
    "TRIMURTI NAGAR": ("URBAN", "URBAN"),
    "KATOL": ("RURAL", "RURAL"),
    "SAONER": ("RURAL", "RURAL"),
    "UMRED": ("RURAL", "RURAL"),
    "BUTIBORI": ("MIXED", "RURAL"),
    "HINGNA": ("MIXED", "RURAL"),
    "KAMPTEE": ("MIXED", "RURAL"),
    "UNALLOCATED": ("UNALLOCATED", "RURAL"),
}

VALID_STATUSES = {"OPEN", "IN PROGRESS", "CLOSED"}
VALID_MODES = {"APP", "MISSED CALL", "CALL CENTRE", "SUBDIVISION"}
VALID_CONS_CATS = {"RES", "COM", "AG", "IND", "UNKNOWN"}

# Feeder event clustering window (BRD R15)
FEEDER_EVENT_GAP_MINUTES = 30

# Row-check rejection reason codes (BRD R4-R6)
REASON_CODES = {
    "ERR_SCHEMA": "CSV row is missing required columns or fails structural parsing.",
    "ERR_NULL_REQUIRED": "Required field (DOCKET_NO, LOGGED_AT, NATURE, STATUS, or MODE) is blank.",
    "ERR_INVALID_TIMESTAMP": "LOGGED_AT or non-blank CLOSED_AT cannot be parsed to a valid timestamp.",
    "ERR_TEST_RECORD": "Record is flagged as TEST in NATURE and is not a consumer complaint.",
    "ERR_OUT_OF_SCOPE_NATURE": "Record is BILLING or NEW CONNECTION, excluded from Phase 1 scope per BRD 5.2.",
    "ERR_UNKNOWN_CATEGORY": "NATURE value does not map to any canonical complaint category.",
    "ERR_UNKNOWN_SUBDIVISION": "Non-blank SUBDIVISION value does not match any of the 14 VUVL subdivisions.",
    "ERR_INVALID_STATUS": "STATUS is unrecognized or inconsistent with CLOSED_AT presence/absence.",
    "ERR_CLOSED_BEFORE_LOGGED": "CLOSED_AT timestamp precedes LOGGED_AT timestamp (negative duration).",
    "ERR_DUPLICATE_DOCKET": "Duplicate DOCKET_NO already staged (e.g., complaint logged via multiple channels).",
}
