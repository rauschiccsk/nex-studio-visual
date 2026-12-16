"""DEV-769 — the „UAT tester“ switch per account, as the admin sees and sets it."""

from __future__ import annotations

from typing import Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class UatTesterAccount(BaseModel):
    id: UUID
    username: str
    name: Optional[str] = None
    on: bool
    #: Why this account cannot be made a tester (the admin account, the admin's own one, one that owns a project) —
    #: ``None`` when it can. Turning a tester off is always possible.
    why_not: Optional[str] = None


class UatTesterSet(BaseModel):
    model_config = ConfigDict(extra="forbid")

    on: bool
