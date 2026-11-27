"""Genealogical date parsing and sort-key generation."""

from __future__ import annotations

import re

MONTHS = {
    "JAN": "01",
    "FEB": "02",
    "MAR": "03",
    "APR": "04",
    "MAY": "05",
    "JUN": "06",
    "JUL": "07",
    "AUG": "08",
    "SEP": "09",
    "OCT": "10",
    "NOV": "11",
    "DEC": "12",
}

MONTH_NAMES = {
    "01": "JAN",
    "02": "FEB",
    "03": "MAR",
    "04": "APR",
    "05": "MAY",
    "06": "JUN",
    "07": "JUL",
    "08": "AUG",
    "09": "SEP",
    "10": "OCT",
    "11": "NOV",
    "12": "DEC",
}


def clean_raw_date(raw: str | None) -> str:
    if not raw:
        return ""
    cleaned = raw.strip()
    if len(cleaned) >= 2 and cleaned[0] == "'" and cleaned[-1] == "'":
        cleaned = cleaned[1:-1].strip()
    return cleaned


def date_to_sort_key(raw: str | None) -> str:
    """Return an ISO-like sortable string YYYY-MM-DD (or empty) for a genealogical date."""
    text = clean_raw_date(raw).upper()
    if not text:
        return ""

    # Strip leading qualifiers like ABT, BEF, AFT, EST, CAL, BET
    text = re.sub(r"^(ABT|ABOUT|BEF|BEFORE|AFT|AFTER|EST|CAL|CIRCA|CA\.?)\s+", "", text)

    # ISO: YYYY-MM-DD
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})", text)
    if m:
        return f"{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"

    # US slash: MM/DD/YYYY
    m = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})", text)
    if m:
        month, day, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1 <= month <= 12 and 1 <= day <= 31:
            return f"{year:04d}-{month:02d}-{day:02d}"

    # GEDCOM: DD MMM YYYY
    m = re.match(r"^(\d{1,2})\s+([A-Z]{3})\s+(\d{4})", text)
    if m and m.group(2) in MONTHS:
        return f"{int(m.group(3)):04d}-{MONTHS[m.group(2)]}-{int(m.group(1)):02d}"

    # GEDCOM: MMM YYYY
    m = re.match(r"^([A-Z]{3})\s+(\d{4})", text)
    if m and m.group(1) in MONTHS:
        return f"{int(m.group(2)):04d}-{MONTHS[m.group(1)]}-00"

    # Any 4-digit year
    m = re.search(r"\b(\d{4})\b", text)
    if m:
        return f"{int(m.group(1)):04d}-00-00"

    return ""


def extract_year(raw: str | None) -> str:
    sort_key = date_to_sort_key(raw)
    if len(sort_key) >= 4:
        return sort_key[:4]
    return ""


def to_gedcom_date(raw: str | None) -> str:
    """Convert common date strings to GEDCOM-compliant DD MMM YYYY where possible."""
    cleaned = clean_raw_date(raw)
    if not cleaned:
        return ""
    # Convert MM/DD/YYYY to DD MMM YYYY
    m = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})$", cleaned)
    if m:
        month_str = f"{int(m.group(1)):02d}"
        if month_str in MONTH_NAMES:
            return f"{int(m.group(2))} {MONTH_NAMES[month_str]} {m.group(3)}"
    # Convert YYYY-MM-DD to DD MMM YYYY
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})$", cleaned)
    if m:
        month_str = f"{int(m.group(2)):02d}"
        if month_str in MONTH_NAMES:
            return f"{int(m.group(3))} {MONTH_NAMES[month_str]} {m.group(1)}"
    return cleaned.upper() if re.match(r"^\d{1,2}\s+[a-zA-Z]{3}\s+\d{4}$", cleaned) else cleaned
