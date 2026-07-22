"""Load raw JSON and build normalized CRMRecord / CalendarRecord objects."""
from __future__ import annotations
import json
from pathlib import Path
from typing import List

from .schemas import CRMRecord, CalendarRecord
from . import normalize as norm


def load_crm(path: str | Path) -> List[CRMRecord]:
    raw_records = json.loads(Path(path).read_text())
    records = []
    for r in raw_records:
        records.append(
            CRMRecord(
                crm_id=r["crm_id"],
                subject=r.get("subject") or "",
                client_name=r.get("client_name"),
                client_company=r.get("client_company"),
                relationship_owner=r.get("relationship_owner"),
                meeting_date=norm.parse_date(r.get("meeting_date")),
                meeting_date_raw=r.get("meeting_date"),
                meeting_time=norm.parse_time(r.get("meeting_time")),
                meeting_type=r.get("meeting_type"),
                location=r.get("location"),
                notes=r.get("notes"),
                status=r.get("status"),
                created_at=r.get("created_at"),
                raw=r,
            )
        )
    return records


def load_calendar(path: str | Path) -> List[CalendarRecord]:
    raw_records = json.loads(Path(path).read_text())
    records = []
    for r in raw_records:
        start_date, start_time, _is_utc = norm.parse_iso_datetime(r.get("start_time"))
        records.append(
            CalendarRecord(
                event_id=r["event_id"],
                title=r.get("title") or "",
                organizer=r.get("organizer"),
                attendees=[norm.normalize_email(a) for a in (r.get("attendees") or [])],
                start_date=start_date,
                start_time=start_time,
                start_time_raw=r.get("start_time"),
                end_time_raw=r.get("end_time"),
                location=r.get("location"),
                description=r.get("description"),
                is_recurring=bool(r.get("is_recurring")),
                status=r.get("status"),
                created_at=r.get("created_at"),
                raw=r,
            )
        )
    return records


def load_labels(path: str | Path) -> dict:
    return json.loads(Path(path).read_text())
