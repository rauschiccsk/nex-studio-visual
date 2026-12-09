"""„Kde stojíme“ on the Prehľad — where every project's development stands (DEV-150)."""

from __future__ import annotations

from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, Field


class OpenVersionStanding(BaseModel):
    """A version whose build is not done — its phase, its state, since when it waits on a person, its tasks."""

    version_id: UUID
    version_number: str
    #: The build's phase (priprava … verifikacia) and state (agent_working, awaiting_manazer, blocked, paused).
    stage: str
    status: str
    block_reason: Optional[str] = None
    #: Since when the build waits on the Manažér — set only while it does.
    waiting_since: Optional[datetime] = None
    tasks_done: int = 0
    tasks_total: int = 0
    fast_fix: bool = False
    #: DEV-571: the other project the build waits on while there is nothing for the person to press.
    waits_on: Optional[str] = None
    #: DEV-663: the build waits for its checks on GitHub — nothing for the person to press either.
    waits_on_checks: bool = False
    #: DEV-699: when the version was founded — the strip „Rozpracované“ keeps this order, whatever the state.
    created_at: Optional[datetime] = None


class ProjectStanding(BaseModel):
    project_id: UUID
    name: str
    slug: str
    open_versions: list[OpenVersionStanding]
    #: The version last deployed to PROD with success, for any customer — ``None`` when none ever was.
    prod_version: Optional[str] = None


class UatTestStanding(BaseModel):
    """DEV-694 — a UAT test the Manažér has begun and not finished at one customer: what is tried of everything the
    customer's UAT carries. The strip „Rozpracované“ leads back to it."""

    project_id: UUID
    project_name: str
    project_slug: str
    customer_id: UUID
    customer_name: str
    #: The version the customer's UAT runs (it may carry older ones not accepted — counted too).
    version_number: str
    #: The changes that work, of all of them — as „Otestované N z M“ on the UAT page.
    tested: int
    total: int


class StandingRead(BaseModel):
    """The projects the person works on, those waiting on a person first, the longest waiting at the top."""

    projects: list[ProjectStanding]
    #: DEV-694 — the UAT tests begun and not finished.
    uat_tests: list[UatTestStanding] = Field(default_factory=list)
