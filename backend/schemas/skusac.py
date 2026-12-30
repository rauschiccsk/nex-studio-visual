"""Tester UAT on the UAT page — a run over a version's cards at a customer and its results (DEV-980)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field


class SkusacStart(BaseModel):
    version_number: str = Field(min_length=1, max_length=50)


class SkusacStepRead(BaseModel):
    card: str
    tool: str
    #: DEV-1037 — the step said as a sentence about the screen (:mod:`backend.services.skusac.step_words`), never the
    #: browser command; the panel shows only this.
    target: str
    at: datetime


class SkusacResultRead(BaseModel):
    id: UUID
    item: str
    outcome: Literal["tested", "broken", "human", "unfinished"]
    said: str
    quote: Optional[str] = None
    url: Optional[str] = None
    has_screenshot: bool
    steps: int
    seconds: Optional[float] = None
    #: DEV-981 — the ticket „Nefunguje v UAT“ of a broken card (its identifier in Plane), or why there is none.
    ticket: Optional[str] = None
    ticket_error: Optional[str] = None
    created_at: datetime


class SkusacComeBackRead(BaseModel):
    """DEV-1088 — a card the run put off: when it comes back to it and what it checks then."""

    card: str
    at: datetime
    check: str
    #: DEV-1094 — which time the card is put off (it may be put off again when it is finished).
    times: int = 1


class SkusacRunRead(BaseModel):
    id: UUID
    customer_id: UUID
    version_number: str
    status: Literal["queued", "running", "done", "failed", "stopped"]
    cards: list[str]
    current: Optional[str] = None
    #: The person who started the run — a name, ``None`` for a deleted account.
    started_by: Optional[str] = None
    error: Optional[str] = None
    created_at: datetime
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None
    #: DEV-999 — for a run waiting in the queue: how many runs go at once (the setting „Tester UAT — behy naraz“).
    runs_at_once: Optional[int] = None
    #: The latest steps of the agent, newest last.
    steps: list[SkusacStepRead]
    results: list[SkusacResultRead]
    #: DEV-1088 — the cards put off, the soonest first.
    come_backs: list[SkusacComeBackRead] = []
    #: DEV-1092 — the cards the run still tries (live, without its result yet), in its order — the UAT page shows them
    #: waiting by this, the strip counts by the same rule (``uat_checks.still_to_try``).
    left: list[str] = []
