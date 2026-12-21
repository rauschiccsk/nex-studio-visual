"""DEV-540 — the agreement of the Staviteľ and Poradca as Riadiace centrum reads it, and the switch per account."""

from __future__ import annotations

from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from backend.db.models.agreement import KINDS, OUTCOMES

#: DEV-831 — the kinds and outcomes of an agreement are the model's, never a copy: DEV-701 added the kind „schema“ to
#: the model, the copy here kept four, and the agreement's window of every version that approved a change of the
#: database structure failed with 500 (nex-knowledge 1.3.0, orthodox-register 0.2.0, nex-archive 0.1.0).
AgreementKind = Literal[KINDS]
AgreementOutcome = Literal[OUTCOMES]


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
    #: DEV-775 — the number of the Manažér's own card this one waits for through its tie; ``None`` when it is his own.
    tied_to: Optional[int] = None
    #: DEV-548 — its topic of the fixed list (rozsah, pravidla, peniaze, mazanie, pristupy).
    category: Optional[str] = None


class AgreementRead(BaseModel):
    kind: AgreementKind
    round: int
    rounds: int
    outcome: AgreementOutcome
    #: Why the Manažér decides — his words; ``None`` while Poradca answers or when they agreed.
    reason: Optional[str] = None
    conversation_id: Optional[UUID] = None
    proposals: list[AgreementProposal] = Field(default_factory=list)
    #: DEV-557 — on a Špecifikácia or a plan left to the Manažér: Poradca advises sending it back with his points, or
    #: approving it; his words; and the brief „Vrátiť Staviteľovi s bodmi Poradcu“ sends.
    advice: Optional[Literal["return", "approve"]] = None
    advice_words: Optional[str] = None
    return_brief: Optional[str] = None


class AgreementTurnRead(BaseModel):
    """DEV-547 — one round of a topic: what the Staviteľ said, what Poradca answered, how it ended."""

    round: int
    #: DEV-554 — in a sentence or two for the Manažér; the whole technical text in ``*_detail``.
    builder: str
    poradca: str
    builder_detail: str = ""
    poradca_detail: str = ""
    outcome: AgreementOutcome
    reason: Optional[str] = None


class AgreementTopicRead(BaseModel):
    """DEV-547 — a topic of the agreement and the colour it stands in."""

    kind: AgreementKind
    stage: str
    title: str
    #: poradca (answering) · stavitel (working in what came back) · agreed · manazer · disagreed · cockpit (DEV-549: a
    #: fault of the cockpit, the build waits for the fix)
    status: Literal["poradca", "stavitel", "agreed", "manazer", "disagreed", "cockpit"]
    rounds: list[AgreementTurnRead]
    #: DEV-554 — how the topic ended, in a sentence; ``None`` while it goes on.
    result: Optional[str] = None
    #: DEV-553 — where the topic stands in the build's conversation: after the message its last round answers.
    seq: int = 0


class AgreementAccount(BaseModel):
    id: UUID
    username: str
    name: Optional[str] = None
    on: bool


class AgreementSet(BaseModel):
    model_config = ConfigDict(extra="forbid")

    on: bool
