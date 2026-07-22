"""
Intra-source duplicate detection.

The provided data has one deliberate example: CAL-A5 and CAL-A6 both
describe "Investor Update - Pinnacle Group" on 2025-03-17, ~30 minutes apart,
overlapping attendees. evaluation_labels.json confirms this pair as a
duplicate. We detect this generically (not by hardcoding those IDs) so the
same logic would catch other duplicate pairs in a larger dataset.

Decision: duplicates are grouped and a single "canonical" record is chosen
per group (see `_pick_canonical`), and only the canonical record competes
for cross-source matches. This avoids the matching step spuriously assigning
the same real-world meeting to two calendar entries.
"""
from __future__ import annotations
from difflib import SequenceMatcher
from typing import List

from .schemas import CalendarRecord
from . import normalize as norm

TIME_WINDOW_MINUTES = 60
ATTENDEE_JACCARD_MIN = 0.4
TITLE_SIM_MIN = 0.4


def _attendee_jaccard(a: CalendarRecord, b: CalendarRecord) -> float:
    sa, sb = set(a.attendees) - {None}, set(b.attendees) - {None}
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def _minutes(t) -> int:
    return t.hour * 60 + t.minute if t else None


def find_duplicate_groups(records: List[CalendarRecord]) -> List[List[str]]:
    groups: List[List[str]] = []
    seen = set()
    for i, a in enumerate(records):
        if a.event_id in seen:
            continue
        group = [a.event_id]
        for b in records[i + 1:]:
            if b.event_id in seen or a.start_date != b.start_date or a.start_date is None:
                continue
            ta, tb = _minutes(a.start_time), _minutes(b.start_time)
            if ta is None or tb is None or abs(ta - tb) > TIME_WINDOW_MINUTES:
                continue
            if _attendee_jaccard(a, b) < ATTENDEE_JACCARD_MIN:
                continue
            ratio_sim = SequenceMatcher(None, norm.clean_text(a.title), norm.clean_text(b.title)).ratio()
            tok_a = {t for t in norm.clean_text(a.title).split() if len(t) > 3}
            tok_b = {t for t in norm.clean_text(b.title).split() if len(t) > 3}
            jaccard_sim = len(tok_a & tok_b) / len(tok_a | tok_b) if (tok_a and tok_b) else 0.0
            # word-order-insensitive: titles like "Investor Update - Pinnacle"
            # vs "Pinnacle Group - Q1 Update" share key tokens but SequenceMatcher's
            # ratio penalizes the reordering, so take the max of the two views.
            title_sim = max(ratio_sim, jaccard_sim)
            if title_sim < TITLE_SIM_MIN:
                continue
            group.append(b.event_id)
            seen.add(b.event_id)
        if len(group) > 1:
            seen.add(a.event_id)
            groups.append(group)
    return groups


def _pick_canonical(group_ids: List[str], by_id: dict) -> str:
    """Prefer: more attendees, then earlier created_at (first entered wins)."""
    def key(eid):
        r = by_id[eid]
        return (-len(r.attendees), r.created_at or "")
    return sorted(group_ids, key=key)[0]


def apply_dedup(records: List[CalendarRecord]) -> List[List[str]]:
    """Mutates `records` in place: sets `.duplicate_of` on non-canonical
    members. Returns the list of duplicate groups found."""
    by_id = {r.event_id: r for r in records}
    groups = find_duplicate_groups(records)
    for group in groups:
        canonical = _pick_canonical(group, by_id)
        for eid in group:
            if eid != canonical:
                by_id[eid].duplicate_of = canonical
    return groups
