"""
Cleaning / normalization helpers.

Key data-quality issues handled here (see README for full decision log):
  - Malformed CRM dates, e.g. "03-15/2025" instead of "2025-03-15".
  - Calendar timestamps that mix naive local time and explicit UTC ("...Z"),
    e.g. CAL-A4 is "2025-03-13T19:00:00Z" while most other events are naive
    local time. We don't hardcode a single offset; instead the time-proximity
    feature (features.py) tests a small set of plausible offsets and keeps
    the best alignment.
  - Free-text locations ("Zoom - https://zoom.us/j/...", "HQ - Conf Room B",
    "Virtual - Microsoft Teams") get bucketed into a coarse type
    (virtual / in_person / unknown) rather than compared verbatim, since the
    labeled data shows the *same* meeting can have conflicting raw location
    text across sources (e.g. CRM-1002 says "NYC Office", CAL-A2 says
    "Zoom - ..." -- yet the pair is a confirmed match).
  - Obfuscated / malformed emails, e.g. "raj.patel[at]atlasvc.com".
"""
from __future__ import annotations
import re
from datetime import date, datetime, time
from typing import Optional

_DATE_FORMATS = ["%Y-%m-%d", "%m-%d/%Y", "%m/%d/%Y", "%d-%m-%Y", "%Y/%m/%d"]


def parse_date(raw: Optional[str]) -> Optional[date]:
    if not raw:
        return None
    raw = raw.strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    # last-resort: pull out three numeric groups and guess year/month/day
    nums = re.findall(r"\d+", raw)
    if len(nums) == 3:
        a, b, c = (int(n) for n in nums)
        year = next((n for n in (a, b, c) if n > 31), None)
        if year:
            rest = [n for n in (a, b, c) if n != year]
            month, day = (rest[0], rest[1]) if rest[0] <= 12 else (rest[1], rest[0])
            try:
                return date(year, month, day)
            except ValueError:
                return None
    return None


def parse_time(raw: Optional[str]) -> Optional[time]:
    if not raw:
        return None
    raw = raw.strip()
    for fmt in ("%H:%M", "%H:%M:%S"):
        try:
            return datetime.strptime(raw, fmt).time()
        except ValueError:
            continue
    return None


def parse_iso_datetime(raw: Optional[str]):
    """Returns (date, time, is_utc) for an ISO-ish calendar timestamp."""
    if not raw:
        return None, None, False
    is_utc = raw.endswith("Z")
    cleaned = raw[:-1] if is_utc else raw
    try:
        dt = datetime.fromisoformat(cleaned)
        return dt.date(), dt.time(), is_utc
    except ValueError:
        return None, None, False


def normalize_email(raw: Optional[str]) -> Optional[str]:
    if not raw:
        return None
    fixed = raw.replace("[at]", "@").replace("(at)", "@").strip().lower()
    return fixed


def email_local_and_domain(email: Optional[str]):
    email = normalize_email(email)
    if not email or "@" not in email:
        return None, None
    local, domain = email.split("@", 1)
    return local, domain


def name_tokens(name: Optional[str]) -> set:
    if not name:
        return set()
    return {t.lower() for t in re.split(r"[\s,]+", name) if t.isalpha()}


_COMPANY_SUFFIXES = {
    "capital", "partners", "group", "advisors", "holdings", "investments",
    "ventures", "wealth", "institutional", "gp", "lp", "co", "inc", "llc",
}


def company_tokens(company: Optional[str]) -> set:
    if not company:
        return set()
    tokens = {t.lower() for t in re.split(r"[\s,&-]+", company) if t.isalpha()}
    return tokens - _COMPANY_SUFFIXES or tokens


def location_bucket(raw: Optional[str]) -> str:
    if not raw:
        return "unknown"
    r = raw.lower()
    if any(k in r for k in ("zoom", "teams", "virtual", "webex", "meet")):
        return "virtual"
    if any(k in r for k in ("office", "hq", "conference", "room", "boardroom", "restaurant", "grille", "palm")):
        return "in_person"
    return "unknown"


def clean_text(raw: Optional[str]) -> str:
    if not raw:
        return ""
    return re.sub(r"\s+", " ", raw).strip().lower()
