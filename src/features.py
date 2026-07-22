"""
Pairwise feature functions between a CRMRecord and a CalendarRecord.

Each function returns a score in [0, 1] (or None if not applicable, meaning
"no evidence either way" -- callers must not silently treat None as 0).
"""
from __future__ import annotations
from datetime import date, time, timedelta
from difflib import SequenceMatcher
from typing import Optional

from .schemas import CRMRecord, CalendarRecord
from . import normalize as norm

# Plausible UTC offsets (hours) to reconcile calendar timestamps that carry an
# explicit "Z" against CRM times, which are always naive local time. See
# normalize.py docstring for why this is a range rather than one fixed value.
_UTC_OFFSET_CANDIDATES_HOURS = [0, 4, 5]


def date_score(crm: CRMRecord, cal: CalendarRecord) -> Optional[float]:
    if not crm.meeting_date or not cal.start_date:
        return None
    delta = abs((crm.meeting_date - cal.start_date).days)
    if delta == 0:
        return 1.0
    if delta == 1:
        return 0.4  # allows for near-midnight / timezone date-boundary slippage
    return 0.0


def time_score(crm: CRMRecord, cal: CalendarRecord) -> Optional[float]:
    if not crm.meeting_time or not cal.start_time:
        return None
    is_utc = (cal.start_time_raw or "").endswith("Z")
    best_diff_minutes = None
    offsets = _UTC_OFFSET_CANDIDATES_HOURS if is_utc else [0]
    crm_minutes = crm.meeting_time.hour * 60 + crm.meeting_time.minute
    for off in offsets:
        cal_minutes = cal.start_time.hour * 60 + cal.start_time.minute - off * 60
        diff = abs(crm_minutes - cal_minutes) % (24 * 60)
        diff = min(diff, 24 * 60 - diff)
        if best_diff_minutes is None or diff < best_diff_minutes:
            best_diff_minutes = diff
    if best_diff_minutes <= 5:
        return 1.0
    if best_diff_minutes <= 30:
        return 0.75
    if best_diff_minutes <= 120:
        return 0.35
    return 0.0


def _text_sim(a: str, b: str) -> float:
    a, b = norm.clean_text(a), norm.clean_text(b)
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b).ratio()


def subject_score(crm: CRMRecord, cal: CalendarRecord) -> float:
    crm_text = f"{crm.subject} {crm.notes or ''}"
    cal_text = f"{cal.title} {cal.description or ''}"
    ratio = _text_sim(crm_text, cal_text)
    crm_tokens = {t for t in norm.clean_text(crm_text).split() if len(t) > 3}
    cal_tokens = {t for t in norm.clean_text(cal_text).split() if len(t) > 3}
    jaccard = 0.0
    if crm_tokens and cal_tokens:
        jaccard = len(crm_tokens & cal_tokens) / len(crm_tokens | cal_tokens)
    return max(ratio, jaccard)


def name_score(crm: CRMRecord, cal: CalendarRecord) -> Optional[float]:
    tokens = norm.name_tokens(crm.client_name)
    if not tokens:
        return None
    best = 0.0
    for email in cal.attendees + [cal.organizer]:
        local, _domain = norm.email_local_and_domain(email)
        if not local:
            continue
        local_tokens = {t for t in local.replace("_", ".").split(".") if t}
        if not local_tokens:
            continue
        overlap = len(tokens & local_tokens) / len(tokens)
        best = max(best, overlap)
    return best


def company_score(crm: CRMRecord, cal: CalendarRecord, internal_domain: str) -> Optional[float]:
    tokens = norm.company_tokens(crm.client_company)
    if not tokens:
        return None
    best = 0.0
    for email in cal.attendees:
        _local, domain = norm.email_local_and_domain(email)
        if not domain or domain == internal_domain:
            continue
        domain_root = domain.split(".")[0]
        for tok in tokens:
            sim = SequenceMatcher(None, tok, domain_root).ratio()
            best = max(best, sim)
    # also check company name against title/description text directly
    text = norm.clean_text(f"{cal.title} {cal.description or ''}")
    for tok in tokens:
        if tok in text:
            best = max(best, 0.9)
    return best


def owner_score(crm: CRMRecord, cal: CalendarRecord) -> Optional[float]:
    tokens = norm.name_tokens(crm.relationship_owner)
    if not tokens:
        return None
    candidates = [cal.organizer] + cal.attendees
    best = 0.0
    for email in candidates:
        local, _domain = norm.email_local_and_domain(email)
        if not local:
            continue
        local_tokens = {t for t in local.split(".") if t}
        if not local_tokens:
            continue
        overlap = len(tokens & local_tokens) / len(tokens)
        best = max(best, overlap)
    return best


def location_score(crm: CRMRecord, cal: CalendarRecord) -> float:
    """Weak signal only -- see README: location text conflicts even for
    confirmed true matches (e.g. CRM-1002 vs CAL-A2), so this feature is
    given low weight and only really used as a tie-breaker."""
    crm_bucket = norm.location_bucket(crm.location)
    cal_bucket = norm.location_bucket(cal.location)
    if crm_bucket == "unknown" or cal_bucket == "unknown":
        return 0.5
    return 1.0 if crm_bucket == cal_bucket else 0.3
