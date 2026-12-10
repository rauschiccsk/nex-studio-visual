"""Schemas for Dedo's own door (ICCINT-14) — what the technical team may see and say.

Deliberately a SMALL surface. Dedo reads a build's position and its thread, and he says two things: an
answer to the agent, and "fixed, go on". Nothing here describes an approval, a start, a stop or a
decision — those are the Manažér's, and they are absent from this module for the same reason they are
absent from the router: what does not exist cannot be called.

The message log reuses :class:`~backend.schemas.pipeline.PipelineMessageRead` rather than defining a
second shape of the same row — Dedo reads the SAME thread the cockpit shows, not a private rendering of it.
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class DedoBuildRead(BaseModel):
    """One build as Dedo needs to see it: which project, where it stands, and why it is stuck.

    Flat on purpose — Dedo's client is a terminal, not the cockpit, so the project a version belongs to is
    inlined instead of being a second lookup he has no endpoint for.
    """

    version_id: UUID
    version_number: str
    project_id: UUID
    project_slug: str
    project_name: str
    #: Phase the build is sitting in (``priprava`` / ``vizual`` / ``programovanie`` / …).
    current_stage: str
    current_actor: str
    status: str
    #: WHY it is blocked. ``framework_issue`` is the only reason Dedo can clear; the others are shown so he
    #: can see at a glance that a build is stuck on something that is not his to unstick.
    block_reason: Optional[str] = None
    next_action: str
    #: ICCINT-13: set once Dedo released the build and it is waiting for the Manažér to press "Pokračovať".
    resume_after_framework_fix: bool = False
    #: When the build entered its current wait — how long it has been sitting on Dedo's desk.
    waiting_since: Optional[datetime] = None
    updated_at: datetime


class DedoMessageCreate(BaseModel):
    """Dedo's answer to the build's AI Agent."""

    #: Whitespace-only text is refused by
    #: :func:`~backend.services.dedo_message.record_dedo_message` (409) — a message that says nothing is
    #: not a message. ``min_length`` catches only the literally empty body, which is the common typo.
    content: str = Field(min_length=1)


class DedoProposalCreate(BaseModel):
    """A finding Dedo PROPOSES the Manažér send to the agent (ICCINT-24) — not a message to the agent.

    The extra field over :class:`DedoMessageCreate` is the whole point: a proposal carries the ACTION it
    should be sent with, because the Manažér must not be asked to pick a verb out of the engine's
    vocabulary. It is one the cockpit already offers him — ``uprav`` / ``answer`` / ``ask`` continue the build
    in front of him (DEV-492: no ``fast_fix`` — Dedo files a ticket), ``decide`` answers an open decision card
    (ICCINT-56); the send goes through that action with all of its guards, so there is no second way into the
    agent's prompt.
    """

    content: str = Field(min_length=1)
    #: Validated against :data:`~backend.services.dedo_message.PROPOSAL_ACTIONS` in the service (409), so
    #: the allowed set lives in ONE place next to the writer instead of being restated as a Literal here.
    proposed_action: str = Field(min_length=1, description="uprav | answer | ask | decide")


class DedoProjectProposalCreate(BaseModel):
    """Zadanie, ktoré Dedo pripravil pre prácu, ktorá sa ešte NEZAČALA (ICCINT-152).

    Dvojička k :class:`DedoProposalCreate`. Rozdiel je jediný a je to celý dôvod jej existencie: tamtá sa
    pripína na bežiacu stavbu, táto na projekt — lebo keď stavba nebeží, niet sa na čo pripnúť, a práve
    vtedy zadanie treba.
    """

    content: str = Field(min_length=1)
    #: Overuje sa proti :data:`~backend.db.models.dedo_proposal.PROJECT_PROPOSAL_ACTIONS` v službe (409),
    #: aby povolená množina žila na JEDNOM mieste vedľa zapisovateľa.
    proposed_action: str = Field(min_length=1, description="new_version")
    #: DEV-149 — the version number Dedo proposes for ``new_version``; without it the cockpit suggests one. On
    #: 19.10.2026 the number stood only in the text, the cockpit could not read it and founded 2.0.0 for 1.10.0.
    proposed_version_number: Optional[str] = Field(default=None, min_length=1, max_length=50)
    #: DEV-623 — the DEV tickets the brief was written from („DEV-541“); the version founded from it solves them.
    tickets: list[str] = Field(default_factory=list, max_length=20)


class DedoBriefTicketRead(BaseModel):
    """DEV-623 — a ticket of Dedo's brief, as the Manažér sees it before founding the version."""

    identifier: str
    title: str
    url: Optional[str] = None


class DedoProjectProposalRead(BaseModel):
    """Otvorené zadanie tak, ako ho Manažér uvidí na stránke projektu."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    content: str
    proposed_action: str
    status: str
    created_at: datetime
    proposed_version_number: Optional[str] = None
    #: DEV-149 — the number ``new_version`` will found the version with unless the Manažér changes it: Dedo's
    #: proposed number, else the cockpit's suggestion. ``None`` for a fast fix (its number follows the fix rule).
    version_number: Optional[str] = None
    #: DEV-206 — the project's versions that have not started yet (planned, no build, no Zadanie): sent with one of
    #: these numbers, the brief fills that version instead of founding a new one.
    unstarted_version_numbers: list[str] = []
    #: DEV-623 — the DEV tickets that go into the version founded from the brief.
    tickets: list[DedoBriefTicketRead] = []


class DedoProjectProposalSendRequest(BaseModel):
    """Manažér posiela zadanie ďalej — text je TEN, ktorý mal na obrazovke, aj s jeho úpravami.

    ``proposal_id`` nie je ozdoba: koná sa nad návrhom, ktorý mal pred očami, nie nad „tým, čo je
    otvorené teraz". Inak by Dedov novší návrh podaný medzi zobrazením a kliknutím odišiel namiesto neho.
    """

    proposal_id: UUID
    text: str = Field(min_length=1)
    #: DEV-149 — the number the Manažér founds the new version with, as he had it on screen; without it the
    #: number shown to him (:attr:`DedoProjectProposalRead.version_number`).
    version_number: Optional[str] = Field(default=None, min_length=1, max_length=50)


class DedoProjectProposalRejectRequest(BaseModel):
    """Manažér zadanie zamieta — menuje ten, ktorý videl, z rovnakého dôvodu."""

    proposal_id: UUID


class DedoProjectProposalSendResponse(BaseModel):
    """Čo z kliknutia vzniklo. Verzia je jediná odpoveď, ktorá Manažéra zaujíma — vezme ho tam."""

    version_id: UUID
    #: DEV-623 — a ticket of the brief that did not go into the version, or that Plane did not move, said in a sentence.
    warnings: list[str] = []


class DedoUnblockRequest(BaseModel):
    """Release a build stuck on a NEX Studio bug. The reason is mandatory, not paperwork.

    It becomes the build's only permanent record of who let it go on and why, and the agent reads it as the
    answer to its escalation on the very next turn.
    """

    reason: str = Field(min_length=1)


class DedoSettingsProposalCreate(BaseModel):
    """DEV-673 — values of a customer's settings Dedo proposes: only ``@customer`` ones, never a secret."""

    #: ``{VARIABLE: value}`` — checked against the app's ``.env.example`` in the service (409 with the reason).
    settings: dict[str, str] = Field(min_length=1)


class DedoSettingsProposalRead(BaseModel):
    """DEV-673 — the proposal as it was written."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    customer_id: UUID
    settings: dict[str, str]
    status: str
    created_at: datetime


class DedoSettingsProposalItem(BaseModel):
    """DEV-673 — one setting of the proposal as the Manažér decides on it: its name, today's value, the proposed one."""

    key: str
    label: str
    current: str = ""
    proposed: str


class DedoSettingsProposalView(BaseModel):
    """DEV-673 — the open proposal in the customer form and in the row of UAT and PROD."""

    id: UUID
    customer_id: UUID
    created_at: datetime
    items: list[DedoSettingsProposalItem]


class DedoSettingsProposalDecision(BaseModel):
    """DEV-673 — the proposal the Manažér had in front of him; a newer one is not taken in its place."""

    proposal_id: UUID


class DedoQuestionRead(BaseModel):
    """DEV-714 — a question a cockpit's agent put to Dedo: who asked, where, what, and since when it waits."""

    id: UUID
    conversation_id: UUID
    #: ``poradca`` or ``projektant``.
    asked_by: str
    #: The project of the conversation, or the idea's title when the conversation is a new idea.
    where: str
    question: str
    created_at: datetime
    #: The answer as the cockpit stored it — returned by the answer door, so Dedo reads back what he wrote.
    answer: Optional[str] = None
    measured: Optional[str] = None
    answered_at: Optional[datetime] = None


class DedoQuestionAnswer(BaseModel):
    """Dedo's answer: what he says, and the measurement it stands on — never a secret (DEV-714)."""

    answer: str = Field(..., min_length=1, max_length=8000)
    #: The command and its output that prove the answer — Dedo states nothing without one.
    measured: str = Field(..., min_length=1, max_length=8000)
