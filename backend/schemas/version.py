"""Pydantic schemas for Version domain objects.

Mirrors :mod:`backend.db.models.versions.Version` — the release-version
container for a project's Epics and Bugs.  Field names, max lengths and
default values match the SQLAlchemy model exactly so that
``VersionRead.model_validate(version_orm_instance)`` round-trips cleanly.

Status values correspond to the ``ck_versions_status`` CHECK constraint
on the ``versions`` table (``planned | active | done | released``).  The ORM
column is a ``String`` type guarded by a DB-level CHECK rather than a
Python Enum, so ``Literal`` is the narrowest faithful representation —
consistent with the approach used in :mod:`backend.schemas.bug`,
:mod:`backend.schemas.epic` and :mod:`backend.schemas.project`.

In addition to mirrored columns, :class:`VersionRead` exposes two
aggregate counts — ``epic_count`` and ``epics_done`` —
that the service layer populates per DESIGN.md §2.6
``GET /projects/{id}/versions``.  They are plain integer fields with a
default of ``0`` rather than Pydantic ``computed_field`` properties
because they are sourced from SQL aggregate queries, not from attributes
already present on the ORM instance.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Annotated, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.db.models.versions import VERSION_NUMBER_PATTERN, VERSION_NUMBER_RULE
from backend.schemas.delivery_statement import WorkKind
from backend.schemas.plane_tickets import VersionTicketRead

# Mirrors the CHECK constraint
# ``status IN ('planned', 'active', 'done', 'released')``
# on the ``versions`` table.
#
# ``done`` (ICCINT-50, 03.09.2026): postavená, overená a Manažérom schválená verzia, ktorá ešte nebola
# nasadená. Bez neho hotová verzia niesla ``planned`` a na obrazovke sa nedala odlíšiť od nezačatej.
# Ponechať ju ``active`` až do nasadenia by ju zase nedalo odlíšiť od tej, ktorá sa práve stavia.
VersionStatus = Literal["planned", "active", "done", "released"]


def _version_number(value: str) -> str:
    """DEV-170 — ``major.minor.patch`` and nothing else; the database holds the same rule
    (``ck_versions_version_number``)."""
    if not re.fullmatch(VERSION_NUMBER_PATTERN, value):
        raise ValueError(VERSION_NUMBER_RULE)
    return value


class VersionCreate(BaseModel):
    """Payload for creating a new version.

    ``id``, ``status``, ``release_date``, ``created_at`` and
    ``updated_at`` are server-managed and therefore excluded:
    ``status`` defaults to ``planned`` via the DB-level
    ``server_default`` and transitions through ``active`` / ``released``
    via explicit endpoints (see DESIGN.md §2.6 ``POST
    /versions/{id}/release``); ``release_date`` is set by the service
    layer when the version is released.  ``project_id`` is supplied by
    the route path, not the body, so it is also excluded here.
    """

    version_number: str = Field(
        ...,
        min_length=1,
        max_length=50,
        description="Semver-style version string, e.g. '1.0.0' or '1.1.0'.",
    )

    @field_validator("version_number")
    @classmethod
    def _number_has_its_shape(cls, value: str) -> str:
        return _version_number(value)

    name: Optional[str] = Field(
        default=None,
        max_length=255,
        description="Optional human-readable release label, e.g. 'Pilot release'.",
    )
    description: Optional[str] = Field(
        default=None,
        description="Release notes / scope description.",
    )
    target_date: Optional[date] = Field(
        default=None,
        description="Planned release date.",
    )
    work_kind: Optional[WorkKind] = Field(
        default=None,
        description=(
            "DEV-50: 'fix' — fixes an error in delivered code (never billed); 'change' — new work or a change "
            "(billed). None: a new version counts as 'change'."
        ),
    )


#: DEV-1109 — the tickets the Manažér picked on „Nová verzia“ (their ids in Plane): the founding puts them into the
#: version by the path of „Zaradiť do verzie“, in the same transaction — a refused ticket founds nothing.
PickedTickets = Annotated[
    list[str],
    Field(
        default_factory=list,
        description="DEV-1109: the Plane ids of the open tickets the version solves, put in as it is founded.",
    ),
]


class VersionFounding(VersionCreate):
    """``POST /projects/{id}/versions`` — a new version and the tickets it solves (DEV-1109)."""

    ticket_ids: PickedTickets


class VersionUpdate(BaseModel):
    """Partial update for an existing version.

    ``id``, ``project_id``, ``created_at`` and ``updated_at`` are
    immutable: the version identity and audit columns must not be
    rewritten after the fact.  ``release_date`` is typically set by the
    service layer when ``status`` transitions to ``released`` but is
    exposed here for backfill / correction flows.  All fields are
    optional to support PATCH-style semantics.
    """

    version_number: Optional[str] = Field(
        default=None,
        min_length=1,
        max_length=50,
        description="Updated semver-style version string.",
    )

    @field_validator("version_number")
    @classmethod
    def _number_has_its_shape(cls, value: Optional[str]) -> Optional[str]:
        return None if value is None else _version_number(value)

    name: Optional[str] = Field(
        default=None,
        max_length=255,
        description="Updated human-readable release label.",
    )
    status: Optional[VersionStatus] = Field(
        default=None,
        description="Updated lifecycle status: planned | active | done | released.",
    )
    description: Optional[str] = Field(
        default=None,
        description="Updated release notes / scope description.",
    )
    target_date: Optional[date] = Field(
        default=None,
        description="Updated planned release date.",
    )
    release_date: Optional[date] = Field(
        default=None,
        description="Updated actual release date.",
    )


class VersionRead(BaseModel):
    """Serialised representation of a version row.

    Mirrors every column on :class:`backend.db.models.versions.Version`
    and adds two service-populated aggregate counts
    (``epic_count``, ``epics_done``) used by DESIGN.md
    §2.6 ``GET /projects/{id}/versions``.  ``from_attributes=True``
    enables construction directly from an ORM instance via
    ``VersionRead.model_validate(obj)``; the aggregate counts must be
    supplied explicitly by the service layer.
    """

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    version_number: str = Field(..., min_length=1, max_length=50)
    name: Optional[str] = Field(default=None, max_length=255)
    status: VersionStatus
    description: Optional[str] = None
    target_date: Optional[date] = None
    release_date: Optional[date] = None
    created_at: datetime
    updated_at: datetime
    #: DEV-492 — a fast fix from its founding on: it takes tickets, starts from them and has no Zadanie of its own.
    fast_fix: bool = False
    #: DEV-492 — „Zrušiť verziu“ on the version's page: ``True`` only for a version that did nothing yet; filled where
    #: one version is read (``GET /versions/{id}``); the default refuses, so a list never offers a cancel by mistake.
    cancellable: bool = False
    cancel_refusal: Optional[str] = None

    # Service-populated aggregate counts — see module docstring.
    epic_count: int = Field(
        default=0,
        ge=0,
        description="Number of Epics assigned to this version.",
    )
    epics_done: int = Field(
        default=0,
        ge=0,
        description="Number of Epics in this version with status='done'.",
    )


class FastFixCreate(BaseModel):
    """DEV-492 — „Nová verzia“ → „Rýchla oprava“: founded, not started; the cockpit numbers it (the next patch)."""

    #: DEV-56: decided when the fix is founded — without it no fast fix is founded (400 with the sentence why).
    work_kind: Optional[WorkKind] = None
    #: DEV-1109 — its tickets picked on the same screen; it is started from them on its page.
    ticket_ids: PickedTickets


class VersionFounded(VersionRead):
    """DEV-1109 — the founded version and the tickets put into it, each with the sentence when Plane did not move it."""

    tickets: list[VersionTicketRead] = Field(default_factory=list)


class VersionTicketItem(BaseModel):
    """DEV-492 — a ticket the version solves, as its page lists it."""

    identifier: str
    title: str
    url: str


class VersionCancelled(BaseModel):
    """DEV-491, DEV-492 — what is left of a cancelled version: the number it freed and, when a ticket did not go back
    to Todo, why."""

    version_number: str
    plane_warning: Optional[str] = None
