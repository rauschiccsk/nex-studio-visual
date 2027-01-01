"""„Kde stojíme“ on the Prehľad — where every project's development stands (DEV-150)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional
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
    #: DEV-1104 — the Staviteľ and Poradca agree on where the build stopped (DEV-540, Poradca answers the round):
    #: nothing for the person to press, so the screens show the agents conferring, not a stop, and do not count it in
    #: „čaká na teba“. Read from the round the agreement bar reads (``agreement.assessing``).
    agreement_running: bool = False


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


#: DEV-976 — the step a project's newest version stands at on its way to PROD, one per project in the strip.
#: The build runs (``build`` says its phase and state).
STEP_BUILD = "build"
#: Verified, on no customer's UAT yet.
STEP_UAT_DEPLOY = "uat_deploy"
#: On UAT, not accepted by every customer it is on.
STEP_UAT_TEST = "uat_test"
#: Accepted by every customer whose UAT runs it, on no customer's PROD yet.
STEP_PROD_DEPLOY = "prod_deploy"
StripStep = Literal["build", "uat_deploy", "uat_test", "prod_deploy"]


class StripTab(BaseModel):
    """DEV-976 — one project in the strip „Rozpracované“: its newest version and the one step it stands at."""

    project_id: UUID
    project_name: str
    project_slug: str
    version_id: UUID
    version_number: str
    #: When the version was founded — the strip keeps this order (DEV-699).
    created_at: Optional[datetime] = None
    #: :data:`STEP_BUILD`, :data:`STEP_UAT_DEPLOY`, :data:`STEP_UAT_TEST` or :data:`STEP_PROD_DEPLOY`.
    step: StripStep
    #: The build — only at :data:`STEP_BUILD`.
    build: Optional[OpenVersionStanding] = None
    #: The customers whose UAT runs the version, and those of them that accepted it.
    customers_on_uat: int = 0
    customers_accepted: int = 0
    #: The customer, when the version runs on one customer's UAT — the strip leads to its test (DEV-694).
    customer_id: Optional[UUID] = None
    customer_name: Optional[str] = None
    #: What is tried there — ``None`` while nobody has recorded anything.
    tested: Optional[int] = None
    total: Optional[int] = None
    #: DEV-1038 — Tester UAT tries the version at one of those customers (``running``: the agent works) or waits in line
    #: for its turn (``queued``); DEV-1333 — ``paused``: an update of NEX Studio Visual paused it, it goes on by itself
    #: after the update. ``None`` when it does none of these.
    skusac: Optional[Literal["queued", "running", "paused"]] = None
    #: DEV-1130 — at :data:`STEP_PROD_DEPLOY`: why the deploy to PROD would be refused at every customer that accepted
    #: the version (``čaká na NEX DualBook v PROD``) — the strip says it instead of „čaká na nasadenie do PROD“;
    #: ``None`` when it can go at one of them.
    prod_blocked: Optional[str] = None


class StandingRead(BaseModel):
    """The projects the person works on, those waiting on a person first, the longest waiting at the top."""

    projects: list[ProjectStanding]
    #: DEV-976 — the strip „Rozpracované“: each project once, until its newest version runs on PROD.
    strip: list[StripTab] = Field(default_factory=list)


class StripOrderWrite(BaseModel):
    """DEV-1090 — the strip's projects in the order the person moved them to: every tab, as the strip stands after the
    move."""

    project_ids: list[UUID]
