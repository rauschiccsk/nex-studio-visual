"""DEV-540 — the agreement of the Staviteľ and Poradca as Riadiace centrum reads it, and the switch per account."""

from __future__ import annotations

from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class AgreementProposal(BaseModel):
    """Poradca's proposal for one card — shown on the cards left to the Manažér."""

    key: str
    number: int
    label: str
    why: str = ""
    instruction: Optional[str] = None
    #: What „Rozhodnúť podľa Poradcu“ sends: one of the card's options …
    option_id: Optional[str] = None
    #: … or his own decision, word for word.
    free_text: Optional[str] = None
    #: Why only the Manažér decides this card — ``None`` when Poradca decided it.
    manazer: Optional[str] = None
    #: DEV-548 — its topic of the fixed list (rozsah, pravidla, peniaze, mazanie, pristupy).
    category: Optional[str] = None


class AgreementRead(BaseModel):
    kind: Literal["cards", "question", "spec", "plan"]
    round: int
    rounds: int
    outcome: Literal["asking", "agreed", "returned", "manazer", "escalated", "failed"]
    #: Why the Manažér decides — his words; ``None`` while Poradca answers or when they agreed.
    reason: Optional[str] = None
    conversation_id: Optional[UUID] = None
    proposals: list[AgreementProposal] = Field(default_factory=list)


class AgreementAccount(BaseModel):
    id: UUID
    username: str
    name: Optional[str] = None
    on: bool


class AgreementSet(BaseModel):
    model_config = ConfigDict(extra="forbid")

    on: bool
