"""
FastAPI service exposing match predictions.

Run with:  uvicorn src.api:app --reload --port 8000
(or simply `bash run.sh api`, see README)

Endpoints:
  GET  /health
  GET  /matches                       -> all accepted matches
  GET  /matches/crm/{crm_id}          -> best match (if any) for one CRM record
  GET  /candidates?crm_id=&calendar_id= -> raw pairwise score for any pair
  POST /rescore                       -> recompute everything from the JSON data files
"""
from __future__ import annotations
from dataclasses import asdict
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException

from . import ingest, dedup, matcher

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

app = FastAPI(title="Meeting Record Matcher", version="1.0.0")

_state = {}


def _load_and_run():
    crm_records = ingest.load_crm(DATA_DIR / "crm_events.json")
    calendar_records = ingest.load_calendar(DATA_DIR / "calendar_events.json")
    dedup.apply_dedup(calendar_records)
    matches, all_candidates = matcher.run_matching(crm_records, calendar_records)
    _state["crm_records"] = {r.crm_id: r for r in crm_records}
    _state["calendar_records"] = {r.event_id: r for r in calendar_records}
    _state["matches"] = matches
    _state["all_candidates"] = all_candidates
    _state["internal_domain"] = matcher._infer_internal_domain(calendar_records)


@app.on_event("startup")
def startup():
    _load_and_run()


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/rescore")
def rescore():
    _load_and_run()
    return {"status": "recomputed", "matches": len(_state["matches"])}


@app.get("/matches")
def list_matches():
    return [
        {**asdict(m), "confidence": matcher.confidence_label(m.score)}
        for m in _state["matches"]
    ]


@app.get("/matches/crm/{crm_id}")
def match_for_crm(crm_id: str):
    if crm_id not in _state["crm_records"]:
        raise HTTPException(status_code=404, detail=f"Unknown crm_id: {crm_id}")
    for m in _state["matches"]:
        if m.crm_id == crm_id:
            return {**asdict(m), "confidence": matcher.confidence_label(m.score)}
    return {"crm_id": crm_id, "calendar_id": None, "confidence": "none",
            "message": "No confident match found for this record."}


@app.get("/candidates")
def candidate_score(crm_id: str, calendar_id: str):
    crm = _state["crm_records"].get(crm_id)
    cal = _state["calendar_records"].get(calendar_id)
    if not crm or not cal:
        raise HTTPException(status_code=404, detail="Unknown crm_id or calendar_id")
    result = matcher.score_pair(crm, cal, _state["internal_domain"])
    return {**asdict(result), "confidence": matcher.confidence_label(result.score)}
