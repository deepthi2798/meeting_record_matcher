"""
Single entrypoint: run the full pipeline end-to-end.

Usage:
    python main.py
    python main.py --data-dir /path/to/data --out outputs/

Produces:
    outputs/matches.json            -- accepted matches with confidence + reasons
    outputs/all_candidates.json     -- every scored pair (for debugging/audit)
    outputs/evaluation_report.json  -- precision/recall vs labels + dedup check
"""
from __future__ import annotations
import argparse
import json
from dataclasses import asdict
from pathlib import Path

from src import ingest, dedup, matcher, evaluate


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", default="data")
    parser.add_argument("--out", default="outputs")
    args = parser.parse_args()

    data_dir = Path(args.data_dir)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    crm_records = ingest.load_crm(data_dir / "crm_events.json")
    calendar_records = ingest.load_calendar(data_dir / "calendar_events.json")
    labels = ingest.load_labels(data_dir / "evaluation_labels.json")

    duplicate_groups = dedup.apply_dedup(calendar_records)

    matches, all_candidates = matcher.run_matching(crm_records, calendar_records)

    matches_out = [
        {
            **asdict(m),
            "confidence": matcher.confidence_label(m.score),
        }
        for m in matches
    ]
    (out_dir / "matches.json").write_text(json.dumps(matches_out, indent=2))
    (out_dir / "all_candidates.json").write_text(
        json.dumps([asdict(c) for c in all_candidates], indent=2)
    )

    cross_source_eval = evaluate.evaluate_cross_source(matches, all_candidates, labels)
    dedup_eval = evaluate.evaluate_dedup(duplicate_groups, labels)
    report = {"cross_source": cross_source_eval, "dedup": dedup_eval}
    (out_dir / "evaluation_report.json").write_text(json.dumps(report, indent=2, default=str))

    matched_crm = {m.crm_id for m in matches}
    unmatched_crm = [c.crm_id for c in crm_records if c.crm_id not in matched_crm]
    matched_cal = {m.calendar_id for m in matches}
    unmatched_cal = [
        c.event_id for c in calendar_records if not c.duplicate_of and c.event_id not in matched_cal
    ]

    print(f"CRM records: {len(crm_records)} | Calendar records: {len(calendar_records)} "
          f"({sum(len(g) - 1 for g in duplicate_groups)} deduped)")
    print(f"Accepted matches: {len(matches)}")
    print(f"Unmatched CRM records: {unmatched_crm}")
    print(f"Unmatched calendar records: {unmatched_cal}")
    print(f"Precision/Recall/F1 on labeled subset: "
          f"{cross_source_eval['precision_on_labeled_subset']}, "
          f"{cross_source_eval['recall_on_labeled_subset']}, "
          f"{cross_source_eval['f1_on_labeled_subset']}")
    print(f"False negatives (labeled true, missed): {cross_source_eval['false_negatives']}")
    print(f"False positives vs labels: {cross_source_eval['false_positives_vs_labels']}")
    print(f"Wrote results to {out_dir}/")


if __name__ == "__main__":
    main()
