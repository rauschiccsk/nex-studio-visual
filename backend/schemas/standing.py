"""„Kde stojíme“ on the Prehľad — where every project's development stands (DEV-150)."""

from __future__ import annotations

from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel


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


class ProjectStanding(BaseModel):
    project_id: UUID
    name: str
    slug: str
    open_versions: list[OpenVersionStanding]
    #: The version last deployed to PROD with success, for any customer — ``None`` when none ever was.
    prod_version: Optional[str] = None


class StandingRead(BaseModel):
    """The projects the person works on, those waiting on a person first, the longest waiting at the top."""

    projects: list[ProjectStanding]
