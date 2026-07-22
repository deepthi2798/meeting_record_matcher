"""
Minimal test suite covering the labeled ground truth and the trickier data
quality cases called out in the problem statement. Run with: pytest tests/
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import ingest, dedup, matcher, evaluate  # noqa: E402

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def _pipeline():
    crm = ingest.load_crm(DATA_DIR / "crm_events.json")
    cal = ingest.load_calendar(DATA_DIR / "calendar_events.json")
    labels = ingest.load_labels(DATA_DIR / "evaluation_labels.json")
    groups = dedup.apply_dedup(cal)
    matches, all_candidates = matcher.run_matching(crm, cal)
    return matches, all_candidates, labels, groups


def test_all_labeled_true_pairs_are_recovered():
    matches, _, labels, _ = _pipeline()
    predicted = {(m.crm_id, m.calendar_id) for m in matches}
    for pair in labels["cross_source_pairs"]:
        if pair["match"]:
            assert (pair["crm_id"], pair["calendar_id"]) in predicted, pair


def test_all_labeled_false_pairs_are_rejected():
    matches, _, labels, _ = _pipeline()
    predicted = {(m.crm_id, m.calendar_id) for m in matches}
    for pair in labels["cross_source_pairs"]:
        if not pair["match"]:
            assert (pair["crm_id"], pair["calendar_id"]) not in predicted, pair


def test_duplicate_calendar_events_detected():
    _, _, _, groups = _pipeline()
    flat = {eid for g in groups for eid in g}
    assert "CAL-A5" in flat and "CAL-A6" in flat


def test_matching_is_one_to_one():
    matches, _, _, _ = _pipeline()
    crm_ids = [m.crm_id for m in matches]
    cal_ids = [m.calendar_id for m in matches]
    assert len(crm_ids) == len(set(crm_ids))
    assert len(cal_ids) == len(set(cal_ids))


def test_malformed_crm_date_still_matches():
    # CRM-1008 has meeting_date "03-15/2025" instead of ISO format
    matches, _, _, _ = _pipeline()
    lookup = {m.crm_id: m.calendar_id for m in matches}
    assert lookup.get("CRM-1008") == "CAL-A9"


def test_precision_recall_on_labeled_subset():
    matches, all_candidates, labels, _ = _pipeline()
    report = evaluate.evaluate_cross_source(matches, all_candidates, labels)
    assert report["precision_on_labeled_subset"] == 1.0
    assert report["recall_on_labeled_subset"] == 1.0
