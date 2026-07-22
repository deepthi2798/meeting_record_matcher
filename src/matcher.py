"""
Core matching pipeline: blocking -> feature scoring -> greedy 1-to-1 assignment.

Design decisions (see README for the full write-up):
  - Blocking: only compare CRM/Calendar pairs whose dates are within 1 day of
    each other. With 20x22 records this isn't needed for speed, but it's the
    right habit for a system meant to scale, and it also acts as a sane prior
    (we never match records from unrelated dates just because the text
    happens to be similar).
  - Weighted scoring: features are combined with weights that shift depending
    on whether the CRM record is an "internal" meeting (no client/company on
    file) -- in that case client-name/company features are dropped instead
    of scored as 0, and their weight is redistributed to subject-text and
    owner/attendee overlap.
  - Assignment: greedy, highest score first, enforcing a 1-to-1 mapping
    between CRM records and *canonical* calendar records (duplicates
    collapsed beforehand by dedup.apply_dedup). This is simpler than a full
    optimal assignment (e.g. Hungarian algorithm) and is adequate at this
    data scale; documented here as a place to upgrade if the dataset grows.
  - Confidence bands: score >= HIGH_THRESHOLD -> "high", >= LOW_THRESHOLD ->
    "low" (surfaced but flagged for review), else no match returned.
"""
from __future__ import annotations
from collections import Counter
from typing import List

from .schemas import CRMRecord, CalendarRecord, MatchCandidate
from . import features as feat

MAX_DATE_BLOCK_DAYS = 1
HIGH_THRESHOLD = 0.62
LOW_THRESHOLD = 0.45

WEIGHTS_EXTERNAL = {
    "date": 0.30,
    "time": 0.20,
    "name": 0.20,
    "company": 0.15,
    "subject": 0.10,
    "owner": 0.03,
    "location": 0.02,
}
WEIGHTS_INTERNAL = {
    "date": 0.30,
    "time": 0.20,
    "name": 0.0,
    "company": 0.0,
    "subject": 0.30,
    "owner": 0.18,
    "location": 0.02,
}


def _infer_internal_domain(calendar_records: List[CalendarRecord]) -> str:
    domains = Counter()
    for r in calendar_records:
        if r.organizer and "@" in r.organizer:
            domains[r.organizer.split("@", 1)[1]] += 1
    return domains.most_common(1)[0][0] if domains else ""


def score_pair(crm: CRMRecord, cal: CalendarRecord, internal_domain: str) -> MatchCandidate:
    weights = WEIGHTS_INTERNAL if crm.is_internal else WEIGHTS_EXTERNAL
    raw = {
        "date": feat.date_score(crm, cal),
        "time": feat.time_score(crm, cal),
        "name": feat.name_score(crm, cal),
        "company": feat.company_score(crm, cal, internal_domain),
        "subject": feat.subject_score(crm, cal),
        "owner": feat.owner_score(crm, cal),
        "location": feat.location_score(crm, cal),
    }
    used_weight = 0.0
    total = 0.0
    reasons = []
    for key, val in raw.items():
        w = weights[key]
        if val is None or w == 0:
            continue
        total += w * val
        used_weight += w
        if val >= 0.7:
            reasons.append(f"{key}={val:.2f}")
    normalized = total / used_weight if used_weight else 0.0
    return MatchCandidate(
        crm_id=crm.crm_id,
        calendar_id=cal.event_id,
        score=round(normalized, 4),
        feature_scores={k: v for k, v in raw.items() if v is not None},
        reasons=reasons,
    )


def generate_candidates(
    crm_records: List[CRMRecord],
    calendar_records: List[CalendarRecord],
) -> List[MatchCandidate]:
    internal_domain = _infer_internal_domain(calendar_records)
    # only canonical (non-duplicate) calendar records are eligible
    eligible_cal = [c for c in calendar_records if not c.duplicate_of]
    candidates = []
    for crm in crm_records:
        for cal in eligible_cal:
            if crm.meeting_date and cal.start_date:
                if abs((crm.meeting_date - cal.start_date).days) > MAX_DATE_BLOCK_DAYS:
                    continue
            candidates.append(score_pair(crm, cal, internal_domain))
    return candidates


def assign_matches(candidates: List[MatchCandidate]) -> List[MatchCandidate]:
    """Greedy highest-score-first, 1-to-1 assignment above LOW_THRESHOLD."""
    ranked = sorted(candidates, key=lambda c: c.score, reverse=True)
    used_crm, used_cal = set(), set()
    accepted = []
    for c in ranked:
        if c.score < LOW_THRESHOLD:
            continue
        if c.crm_id in used_crm or c.calendar_id in used_cal:
            continue
        used_crm.add(c.crm_id)
        used_cal.add(c.calendar_id)
        accepted.append(c)
    return accepted


def confidence_label(score: float) -> str:
    if score >= HIGH_THRESHOLD:
        return "high"
    if score >= LOW_THRESHOLD:
        return "low"
    return "none"


def run_matching(crm_records, calendar_records):
    candidates = generate_candidates(crm_records, calendar_records)
    matches = assign_matches(candidates)
    matches.sort(key=lambda c: c.crm_id)
    return matches, candidates
