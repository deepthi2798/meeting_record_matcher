"""Typed containers for normalized records and match results."""
from __future__ import annotations
from dataclasses import dataclass, field
from datetime import date, time
from typing import Optional


@dataclass
class CRMRecord:
    crm_id: str
    subject: str
    client_name: Optional[str]
    client_company: Optional[str]
    relationship_owner: Optional[str]
    meeting_date: Optional[date]
    meeting_date_raw: Optional[str]
    meeting_time: Optional[time]
    meeting_type: Optional[str]
    location: Optional[str]
    notes: Optional[str]
    status: Optional[str]
    created_at: Optional[str]
    raw: dict = field(default_factory=dict)

    @property
    def is_internal(self) -> bool:
        return (self.meeting_type or "").lower() == "internal" or not self.client_name


@dataclass
class CalendarRecord:
    event_id: str
    title: str
    organizer: Optional[str]
    attendees: list
    start_date: Optional[date]
    start_time: Optional[time]
    start_time_raw: Optional[str]
    end_time_raw: Optional[str]
    location: Optional[str]
    description: Optional[str]
    is_recurring: bool
    status: Optional[str]
    created_at: Optional[str]
    raw: dict = field(default_factory=dict)
    duplicate_of: Optional[str] = None  # set by dedup step


@dataclass
class MatchCandidate:
    crm_id: str
    calendar_id: str
    score: float
    feature_scores: dict
    reasons: list
