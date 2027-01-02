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


class SkusacCockpitFix(BaseModel):
    """DEV-1395 — the version of NEX Studio Visual that fixes a card Tester cannot do yet (the label „Verzia: NEX Studio
    Visual X.Y.Z“ of its fault's ticket) and whether this cockpit runs it already — then Tester tries the card again."""

    version: str
    released: bool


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
    #: DEV-981 — the ticket „Nefunguje v UAT“ of a broken card (its identifier in Plane), or why there is none;
    #: DEV-1129 — of a card for a person whose data are missing, the ticket „Chýba príprava v UAT“.
    ticket: Optional[str] = None
    ticket_error: Optional[str] = None
    #: DEV-1129 — of a card for a person, the kind of its reason as the Manažér reads it („chýbajú údaje či súbor“).
    reason_said: Optional[str] = None
    #: DEV-1385 — a card Tester cannot try for a fault of NEX Studio Visual itself (reasons ``tester``, ``cockpit``):
    #: no person tries it — it is fixed in a new version of NEX Studio Visual.
    for_cockpit: bool = False
    #: DEV-1395 — of such a card, the version of NEX Studio Visual that fixes it, once its ticket says it.
    cockpit_fix: Optional["SkusacCockpitFix"] = None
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
    #: DEV-1333 — ``paused``: stopped at a card's boundary for an update of NEX Studio Visual; goes on after it.
    status: Literal["queued", "running", "paused", "done", "failed", "stopped"]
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
    #: DEV-1112 — for a run waiting in the queue: its place (from 1) and why it waits, in a sentence; ``None`` for a run
    #: that does not wait (going, or let in and preparing).
    queue_place: Optional[int] = None
    waits_for: Optional[str] = None
    #: The latest steps of the agent, newest last.
    steps: list[SkusacStepRead]
    results: list[SkusacResultRead]
    #: DEV-1088 — the cards put off, the soonest first.
    come_backs: list[SkusacComeBackRead] = []
    #: DEV-1092 — the cards the run still tries (live, without its result yet), in its order — the UAT page shows them
    #: waiting by this, the strip counts by the same rule (``uat_checks.still_to_try``).
    left: list[str] = []


class SkusacQueueRunRead(BaseModel):
    """DEV-1112 — a live run in the list of runs of the top bar. A run of a project the person has no access to is only
    „beh iného projektu“ (``visible`` false): no id, project, customer, version nor person — its place only."""

    visible: bool
    id: Optional[UUID] = None
    project_name: Optional[str] = None
    customer_name: Optional[str] = None
    version_number: Optional[str] = None
    started_by: Optional[str] = None
    #: Going: since it got going (or was let in); waiting: since it was asked for.
    since: Optional[datetime] = None
    #: Going: the card it tries — its place among the run's cards — and how many cards the run has; ``card`` is
    #: ``None`` before the first card and between cards.
    card: Optional[int] = None
    cards: Optional[int] = None
    #: Waiting: its place in the queue (from 1) and why it waits.
    place: Optional[int] = None
    waits_for: Optional[str] = None


class SkusacQueueRead(BaseModel):
    """DEV-1112 — every live run of NEX Studio Visual: the indicator in the top bar (going ÷ the setting „Tester UAT —
    behy naraz“) and the list it opens. Director 30.12.2026: „Na hornej lište kokpitu, kde máme indikátor tokenov, chcem
    pridať ďalší indikátor na testerov.“"""

    going: list[SkusacQueueRunRead]
    waiting: list[SkusacQueueRunRead]
    #: The setting „Tester UAT — behy naraz“.
    runs_at_once: int
    #: Whether this person may change the order of the waiting runs — the admin only (Director: „Nie, poradie môže
    #: meniť len admin“).
    can_reorder: bool


class SkusacQueueOrder(BaseModel):
    """DEV-1112 — the admin's order of the waiting runs, the first first: every run waiting now, each once."""

    order: list[UUID]
