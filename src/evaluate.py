"""
Evaluate predicted matches against the partial ground-truth labels.

Because the labels are a *subset* (extra true matches exist but aren't
labeled), we only compute precision/recall over the labeled pairs -- and we
separately report predictions that fall outside the labeled set so a human
can spot-check them (see README "Additional matches found beyond labels").
"""
from __future__ import annotations
from typing import List
from .schemas import MatchCandidate


def evaluate_cross_source(
    matches: List[MatchCandidate],
    all_candidates: List[MatchCandidate],
    labels: dict,
) -> dict:
    predicted_pairs = {(m.crm_id, m.calendar_id) for m in matches}
    candidate_lookup = {(c.crm_id, c.calendar_id): c for c in all_candidates}

    labeled_true = {(p["crm_id"], p["calendar_id"]) for p in labels["cross_source_pairs"] if p["match"]}
    labeled_false = {(p["crm_id"], p["calendar_id"]) for p in labels["cross_source_pairs"] if not p["match"]}

    tp = labeled_true & predicted_pairs
    fn = labeled_true - predicted_pairs
    fp_against_labels = labeled_false & predicted_pairs  # predicted a pair labeled as non-match
    correct_rejections = labeled_false - predicted_pairs

    precision = len(tp) / (len(tp) + len(fp_against_labels)) if (tp or fp_against_labels) else None
    recall = len(tp) / len(labeled_true) if labeled_true else None
    f1 = None
    if precision is not None and recall is not None and (precision + recall) > 0:
        f1 = 2 * precision * recall / (precision + recall)

    unlabeled_predictions = [
        {"crm_id": c, "calendar_id": e, "score": candidate_lookup[(c, e)].score,
         "reasons": candidate_lookup[(c, e)].reasons}
        for (c, e) in predicted_pairs
        if (c, e) not in labeled_true and (c, e) not in labeled_false
    ]

    return {
        "labeled_true_pairs": len(labeled_true),
        "labeled_false_pairs": len(labeled_false),
        "true_positives": sorted(tp),
        "false_negatives": sorted(fn),
        "false_positives_vs_labels": sorted(fp_against_labels),
        "correct_rejections": sorted(correct_rejections),
        "precision_on_labeled_subset": precision,
        "recall_on_labeled_subset": recall,
        "f1_on_labeled_subset": f1,
        "unlabeled_predictions_for_review": sorted(
            unlabeled_predictions, key=lambda x: -x["score"]
        ),
    }


def evaluate_dedup(duplicate_groups, labels: dict) -> dict:
    predicted_pairs = set()
    for group in duplicate_groups:
        for i in range(len(group)):
            for j in range(i + 1, len(group)):
                predicted_pairs.add(tuple(sorted((group[i], group[j]))))

    labeled = labels.get("intra_source_duplicates", [])
    results = []
    for entry in labeled:
        pair = tuple(sorted((entry["record_a"], entry["record_b"])))
        predicted = pair in predicted_pairs
        results.append({
            "pair": pair,
            "labeled_duplicate": entry["duplicate"],
            "predicted_duplicate": predicted,
            "correct": predicted == entry["duplicate"],
        })
    return {"cases": results, "groups_found": duplicate_groups}
