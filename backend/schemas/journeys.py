"""DEV-538 — Sprievodca's journeys in the cockpit, as the screen reads them."""

from __future__ import annotations

from typing import Optional
from uuid import UUID

from pydantic import BaseModel


class JourneyStepRead(BaseModel):
    key: str
    label: str
    #: ``done``, ``current`` or ``next``.
    state: str


class JourneyTargetRead(BaseModel):
    """The screen of the current step and the project and version it is pinned to."""

    path: str
    #: DEV-596 — the button that opens the screen, naming it: „Otvoriť Riadiace centrum“, „Otvoriť UAT“, …
    label: str
    project_slug: Optional[str] = None
    project_name: Optional[str] = None
    version_id: Optional[UUID] = None
    version_number: Optional[str] = None


class JourneyRead(BaseModel):
    id: UUID
    kind: str
    title: str
    steps: list[JourneyStepRead]
    current: Optional[str] = None
    sentence: str
    #: ``manazer`` (the person is on turn), ``agent`` (the Staviteľ works), ``None`` when finished.
    waits: Optional[str] = None
    target: Optional[JourneyTargetRead] = None
    finished: bool
    idea_id: Optional[UUID] = None
    project_id: Optional[UUID] = None
    version_id: Optional[UUID] = None
    #: What finished only partly (the idea's ticket not put into the version) — Slovak, for the Manažér.
    warnings: list[str] = []


class JourneyCreate(BaseModel):
    kind: str
    project_id: Optional[UUID] = None


class JourneyIdeaLink(BaseModel):
    idea_id: UUID


class JourneyVersionLink(BaseModel):
    version_id: UUID
