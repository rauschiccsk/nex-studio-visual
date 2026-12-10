"""DEV-716 — a project's card on the board of Projekty (backend/services/project_board.py)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field

from backend.schemas.standing import OpenVersionStanding


class BoardInstallation(BaseModel):
    """One installation of the project at a customer: its version; on UAT whether it waits for the customer."""

    environment: Literal["uat", "prod"]
    customer_id: UUID
    customer_name: str
    version: str
    #: UAT carries a version the customer has not accepted.
    awaits_acceptance: bool = False
    #: The version on UAT is accepted and not on PROD yet.
    awaits_prod: bool = False
    #: A UAT test begun (DEV-694): the changes tried, of how many.
    tested: Optional[int] = None
    total: Optional[int] = None


class BoardTickets(BaseModel):
    """The open tickets of the project's module in the DEV register."""

    todo: int = 0
    in_review: int = 0
    other: int = 0


class BoardCard(BaseModel):
    project_id: UUID
    slug: str
    name: str
    #: The project's kind (standard / web) — a filter of the board (DEV-717).
    type: str
    abbreviation: Optional[str] = None
    color: Optional[str] = None
    owner_initials: str
    owner_name: Optional[str] = None
    column: Literal["new", "development", "testing", "production", "archived"]
    open_versions: list[OpenVersionStanding] = Field(default_factory=list)
    installations: list[BoardInstallation] = Field(default_factory=list)
    #: The workflows whose newest run on the main branch is red.
    ci_red: list[str] = Field(default_factory=list)
    #: The template's release the project builds with (the newer one comes with the extras, DEV-724).
    kit_version: Optional[str] = None
    last_change: datetime


class BoardExtras(BaseModel):
    """DEV-724 — what only GitHub and Plane know about a card, asked after the board is shown, never before it."""

    project_id: UUID
    #: The newest template release when the project's is older; ``None`` when it is up to date or GitHub is silent.
    kit_latest: Optional[str] = None
    #: ``None`` when Plane could not be read or the project has no module.
    tickets: Optional[BoardTickets] = None
