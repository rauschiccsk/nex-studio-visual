"""DEV-830 — the state of the Claude subscription's limit, as the bar in the top bar reads it."""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field


class UsageWindowRead(BaseModel):
    window: str = Field(description="The window as Claude Code names it (seven_day, five_hour).")
    label: str = Field(description="The window's name for people („Týždeň“).")
    utilization: float = Field(description="How much of the limit is spent, 0–1.")
    percent: int
    resets_at: Optional[datetime] = None
    status: Optional[str] = Field(default=None, description="allowed, allowed_warning or rejected.")
    measured_at: datetime
    elapsed: Optional[float] = Field(
        default=None, description="How much of the window has gone by, 0–1 — the white line; null = not known."
    )
    outdated: bool = Field(description="The window started again since the reading — the reading is old.")
    tone: Literal["green", "blue", "yellow", "red", "grey"]


class SubscriptionUsageRead(BaseModel):
    windows: list[UsageWindowRead] = Field(description="Empty until the first turn or check brought the state.")
    yellow_percent: int
    red_percent: int
    check_interval_seconds: int
    checked: Optional[bool] = Field(
        default=None, description="After „Prekontroluj teraz“: true = a check ran; false = the state was fresh."
    )
