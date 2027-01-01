"""Pydantic schemas for the per-customer Deploy subsystem (v2.0.0, CR-V2-026).

Mirrors :mod:`backend.db.models.deploy.DeployEvent` (the deploy/accept audit-log)
plus the request/response shapes for the deploy + acceptance actions (design §3.4
deploy flow, §3.5 acceptance gate, §3.6 versioning).

**Secret invariant (CLAUDE.md §4/§5, OQ-5).** No schema here carries secret
material. Per-customer secrets live only in the credentials store; the deploy
backend points into it and never echoes a secret in a request or a response.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

# Literals kept in lock-step with the DB CHECK value tuples in
# :mod:`backend.db.models.deploy`.
Environment = Literal["uat", "prod"]
EventType = Literal["deploy", "accept"]
DeployStatus = Literal["ok", "failed", "unverified"]  # unverified: started, its check failed (DEV-68)


class DeployRequest(BaseModel):
    """Payload for the Nasadiť action — deploy a verified version to a customer.

    ``customer_id`` is supplied by the route path. The body carries the chosen
    verified ``version_number`` and the target ``environment`` (uat | prod).
    ``force_fresh`` is the explicit, opt-in escape hatch — „Postaviť nanovo“, UAT only (DEV-238): the installation is
    taken down WITH its volumes (``uat_provisioner.compose_down_with_volumes``), then rendered with new secrets
    (``provision_uat(rotate_secrets=True)``) and started. Refused on PROD. It defaults to False so EVERY redeploy
    preserves data + secrets + extra_hosts (§3.7, the inbox-UAT lesson).
    """

    version_number: str = Field(..., min_length=1, max_length=50, description="The verified version to deploy.")
    environment: Environment = Field(..., description="Target environment: uat | prod.")
    force_fresh: bool = Field(
        default=False,
        description=(
            "Opt-in, UAT only: take the installation down with its data and build it again with new secrets "
            "(DEV-238); refused on PROD. Default False — a redeploy PRESERVES data + secrets + extra_hosts and runs "
            "migrations (§3.7)."
        ),
    )


class AcceptRequest(BaseModel):
    """Payload for the Akceptovať action — record a Manažér's UAT acceptance.

    ``customer_id`` is supplied by the route path; the actor is the authenticated
    user. The body carries the accepted ``version_number``. Recording an
    acceptance opens the PROD deploy for that (version, customer) pair (§3.5).
    """

    version_number: str = Field(..., min_length=1, max_length=50, description="The UAT version being accepted.")


class DeployEventRead(BaseModel):
    """Serialised deploy/accept audit-log row (who / when / version / customer).

    ``detail`` is a non-secret human-readable summary only.
    """

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    seq: int
    customer_id: UUID
    project_id: UUID
    version_number: str
    environment: Environment
    event_type: EventType
    status: DeployStatus
    actor_id: Optional[UUID] = None
    detail: Optional[str] = None
    # DEV-129: the deploy's warnings, apart from ``detail`` (an event from before the field carries ``[]``).
    warnings: list[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class DeployResult(BaseModel):
    """Outcome of a deploy action — the recorded event + the deployed URL.

    ``ok`` mirrors the recorded event status; ``detail`` is a non-secret
    summary. ``url`` is the customer instance's public URL (None when no
    frontend route exists). ``bumped_to`` carries the new version_number when a
    first-PROD deploy bumped the project to v1.0.0 (§3.6), else None.
    ``warnings`` carries what went imperfectly on a deploy that SUCCEEDED.
    """

    ok: bool
    event: DeployEventRead
    url: Optional[str] = None
    bumped_to: Optional[str] = Field(
        default=None,
        description="Set when a first-PROD deploy bumped the project version (e.g. 'v1.0.0'); else None.",
    )
    warnings: list[str] = Field(
        default_factory=list,
        # Populated from ``deploy_service.deploy(...).warnings`` (a ``DeployOutcome``, backend/services/
        # deploy.py): the provisioner's non-fatal notes plus a missing NEX Manager pairing, which leaves a
        # token-launch app's one-click "Spustiť" off while the app itself is deployed and serving. The deploy
        # screen renders each as an amber ⚠ line under the customer's row — the ONLY place these reach a human,
        # since ``event.detail`` is shown only when a deploy failed.
        description=(
            "Non-fatal, non-secret notes about a deploy that SUCCEEDED — what a manager must know and act on "
            "although nothing failed (e.g. no paired NEX Manager, so one-click launch stays off until one is "
            "deployed for this customer). A warning NEVER means failure: ``ok`` stays True."
        ),
    )
    information: list[str] = Field(
        default_factory=list,
        description=(
            "DEV-992: the deploy's sentences that are only information — what NEX Studio Visual did by itself, or "
            "left out on purpose while the installation runs; the screen draws them with ℹ, apart from the warnings."
        ),
    )


# ---------------------------------------------------------------------------
# The version × customer matrix (drives the UAT / PROD tabs — CR-V2-027, §3.3)
# ---------------------------------------------------------------------------


class FrontendLinkRead(BaseModel):
    """DEV-164: one frontend's link of an installation — by the name the Manažér knows it."""

    label: str
    url: str


class DeployMissingSetting(BaseModel):
    """DEV-584 — one setting the customer's row asks for before the deploy (never its value)."""

    key: str
    #: ``customer`` or ``customer_secret`` — a secret is entered hidden and never shown back.
    kind: str
    label: str
    #: DEV-672 — its group and sentence, as the customer form shows them.
    group: str = ""
    hint: str = ""
    #: DEV-873 — missing because it is switched off in PROD (an empty PROD value): what the row takes becomes the
    #: customer's PROD value, UAT keeps its own.
    switched_off: bool = False


class DeployMissingApp(BaseModel):
    """DEV-585 — an app of the cockpit the deployed one needs at the same customer in the same environment."""

    slug: str
    name: str


class DeployMissing(BaseModel):
    """DEV-584/585 — what the customer lacks before a deploy in one environment; empty lists and ``False`` = ready."""

    settings: list[DeployMissingSetting] = Field(default_factory=list)
    #: The app founds its admin from the customer's „Inicializačné heslo administrátora“ and there is none.
    admin_password: bool = False
    apps: list[DeployMissingApp] = Field(default_factory=list)
    #: What the Manažér reads of it, one sentence per kind.
    said: list[str] = Field(default_factory=list)


class DeployMatrixRow(BaseModel):
    """One customer's row in the version × customer matrix (design §3.3).

    ``uat_version`` / ``prod_version`` are the customer's currently-deployed
    versions per environment (None = never deployed there). Different customers
    may carry different versions simultaneously. ``accepted_versions`` lists the
    versions this customer has a recorded UAT acceptance for — the PROD tab uses
    it to keep Nasadiť disabled until the (version, customer) pair is accepted
    (the never-bypassed gate, §3.5). Carries NO secret material (§4/OQ-5).
    """

    customer_id: UUID
    customer_name: str
    customer_slug: str
    subdomain: Optional[str] = None
    uat_version: Optional[str] = Field(default=None, description="Currently deployed UAT version (None = never).")
    prod_version: Optional[str] = Field(default=None, description="Currently deployed PROD version (None = never).")
    prod_previous_version: Optional[str] = Field(
        default=None,
        description="DEV-941: the version PROD ran before the current one (None before a second version) — the PROD "
        "page offers the changes tried at the deployment of the versions after it until their result is recorded.",
    )
    prod_machine: str = Field(
        default="", description="DEV-274: the machine PROD is deployed to, as the screen names it."
    )
    uat_last_attempt_failed: bool = Field(
        default=False,
        description="True when the customer's newest UAT deploy attempt FAILED (the cell shows the last-good "
        "version but the upgrade didn't land) — surfaced so a failed deploy never reads as a green cell (#5).",
    )
    prod_last_attempt_failed: bool = Field(
        default=False,
        description="True when the customer's newest PROD deploy attempt FAILED — same honest flag as UAT (#5).",
    )
    uat_last_deploy_at: Optional[datetime] = Field(
        default=None,
        description="When the newest SUCCESSFUL UAT deploy happened (None = never). ICCINT-117: the green "
        "confirmation used to live only in the browser's memory, so the first refresh erased it — a status "
        "that does not survive F5 is not a status.",
    )
    uat_last_deploy_detail: Optional[str] = Field(
        default=None,
        description="What that deploy reported, without its warnings. Non-secret by construction (§4).",
    )
    uat_last_deploy_warnings: list[str] = Field(
        default_factory=list,
        description="DEV-129: that deploy's warnings, one sentence each — the only place the page reads them from, "
        "so each is said once.",
    )
    uat_last_deploy_information: list[str] = Field(
        default_factory=list,
        description="DEV-992: that deploy's sentences that are only information — the page draws them apart from "
        "the warnings, with ℹ.",
    )
    prod_last_deploy_at: Optional[datetime] = Field(
        default=None, description="Same, for PROD (None = never deployed there)."
    )
    prod_last_deploy_detail: Optional[str] = Field(default=None, description="Same, for PROD.")
    prod_last_deploy_warnings: list[str] = Field(default_factory=list, description="Same, for PROD.")
    prod_last_deploy_information: list[str] = Field(default_factory=list, description="Same, for PROD.")
    uat_last_deploy_seconds: Optional[int] = Field(
        default=None,
        description="DEV-644: how long the newest successful UAT deploy took — the page says it after its date and "
        "time. None for a deploy recorded before the times were kept.",
    )
    prod_last_deploy_seconds: Optional[int] = Field(default=None, description="Same, for PROD.")
    accepted_versions: list[str] = Field(
        default_factory=list,
        description="Versions accepted-for-PROD for this customer — the only versions whose PROD Nasadiť is open.",
    )
    uat_older_versions: list[str] = Field(
        default_factory=list,
        description=(
            "DEV-420: the offered versions older than the one this UAT runs — deployable there only built anew "
            "(force_fresh), never preselected."
        ),
    )
    prod_older_versions: list[str] = Field(
        default_factory=list,
        description="DEV-420: the offered versions older than the one this PROD runs — never deployed there.",
    )
    uat_missing: DeployMissing = Field(
        default_factory=DeployMissing,
        description="DEV-584/585: what the customer lacks before a deploy to UAT — the row asks before the click.",
    )
    prod_missing: DeployMissing = Field(
        default_factory=DeployMissing,
        description="DEV-584/585: what the customer lacks before a deploy to PROD.",
    )
    uat_versions_to_test: list[str] = Field(
        default_factory=list,
        description=(
            "DEV-247: the versions the customer's UAT carries that it has not accepted, oldest first, ending with "
            "the one on UAT — the UAT guide shows the walkthrough of each. Empty without a UAT installation."
        ),
    )
    uat_url: Optional[str] = Field(
        default=None,
        description="Link to the customer's live UAT instance (the UAT tab link, §3.5); None until a UAT deploy.",
    )
    prod_url: Optional[str] = Field(
        default=None,
        description="Link to the customer's live PROD instance (the PROD tab link); None until a PROD deploy.",
    )
    manager_uat_url: Optional[str] = Field(
        default=None,
        description=(
            "DEV-728: a token app's customer's NEX Manager in UAT — where one signs in as another person and opens the "
            "app from; None for an app with its own sign-in, NEX Manager itself, or a customer without that UAT."
        ),
    )
    uat_launch_pairing: Optional[str] = Field(
        default=None,
        description=(
            "DEV-1068: why the customer's NEX Manager in UAT cannot open this app now (deployed before it, a key that "
            "differs) and the click that puts it right; None when it opens it, or there is nothing to compare."
        ),
    )
    uat_tester_busy: Optional[str] = Field(
        default=None,
        description=(
            "DEV-1113: why a deploy to this customer's UAT (Nasadiť, Nasadiť znova, Postaviť nanovo, Prevziať "
            "nastavenie verzie…, Prevziať inštaláciu…) would cut a run of Tester UAT off — the run tries this project "
            "there, or this project is the customer's NEX Manager; None when nothing would be cut off."
        ),
    )
    acceptance_refusal: Optional[str] = Field(
        default=None,
        description=(
            "DEV-1130: why „Akceptovať“ of the version on this customer's UAT waits — a card to try in UAT that is not "
            "„Vyskúšané“ yet, counted (uat_checks.acceptance_refusal); None when every card is, the version is "
            "accepted already or nothing runs on UAT. The acceptance route refuses by the same sentence."
        ),
    )
    uat_urls: list[FrontendLinkRead] = Field(
        default_factory=list,
        description="DEV-164: a Web project's UAT link for every frontend (Administrácia, Web); empty otherwise.",
    )
    prod_urls: list[FrontendLinkRead] = Field(
        default_factory=list,
        description="DEV-164: a Web project's PROD link for every frontend; empty otherwise.",
    )


#: Nothing is blocking a deploy — at least one version is deployable.
DEPLOY_CAUSE_OK = "ok"
#: The version WAS finished, but the project's code moved past the point it was checked at, so it
#: auto-un-verified. Recoverable in place with ``overit_znovu`` — the ONLY cause that offers a button.
DEPLOY_CAUSE_DRIFT = "drift"
#: A drifted version whose re-verification is running RIGHT NOW (evidence-checked, not merely "busy").
DEPLOY_CAUSE_REVERIFY_RUNNING = "reverify_running"
#: A drifted version that is mid-work or stuck for some OTHER reason (a build turn, a block, a pause).
#: ``overit_znovu`` fail-closes on anything but a settled state, so no button — and no self-unlock promise.
DEPLOY_CAUSE_VERSION_BUSY = "version_busy"
#: The check PASSED and the version is only waiting for the manager's Hotovo approval — it has not reached
#: the deployable stage yet. One approval click away; never describe this as "stale".
DEPLOY_CAUSE_AWAITING_SIGNOFF = "awaiting_signoff"
#: Later work outranked the sign-off. ``overit_znovu`` is not offered for this shape anywhere and its
#: handler rejects it — the screen must route to the version instead of drawing a button that would fail.
DEPLOY_CAUSE_STALE_SIGNOFF = "stale_signoff"
#: No version of this project was ever finished — nothing to deploy, and nothing to re-verify.
DEPLOY_CAUSE_NONE_FINISHED = "none_finished"

#: DEV-51: the version is finished, but the project's checks (CI) on the code that would be deployed FAILED —
#: including a run that started after the Verifikácia gate (the version tag's own release gate).
DEPLOY_CAUSE_CI_RED = "ci_red"
#: DEV-51: the version is finished, but a check (CI) on the code that would be deployed is still running.
DEPLOY_CAUSE_CI_RUNNING = "ci_running"

#: The closed cause vocabulary. Declared as a ``Literal`` (like ``Environment`` / ``EventType`` above) so
#: FastAPI emits an OpenAPI enum and ``npm run codegen`` carries it to the frontend as a union — the cause
#: vocabulary then has ONE source of truth instead of a hand-synced copy in the TS types.
DeployCause = Literal[
    "ok",
    "drift",
    "reverify_running",
    "version_busy",
    "awaiting_signoff",
    "stale_signoff",
    "none_finished",
    "ci_red",
    "ci_running",
]


class DeployBlock(BaseModel):
    """WHY the Nasadiť button is closed — the cause the UAT/PROD screen renders (v4.0.54).

    "Verified" is recomputed against live git on every read, so a version drops out of
    ``verified_versions`` the moment the project's code moves past the commit it was checked at. Without
    this block the screen could only grey the button out in silence (incident 2026-07-26). Carries the
    machine-readable cause, the implicated version's identity (so the screen can name it and act on it)
    and whether THIS user may trigger the recovery.
    """

    cause: DeployCause = Field(
        default=DEPLOY_CAUSE_OK,
        description=(
            "'ok' (a version is deployable) | 'drift' (code moved past the checked commit — re-verifiable "
            "in place, the only cause with a button) | 'reverify_running' (that re-verification is running "
            "now) | 'version_busy' (drifted, but mid-work or stuck — re-verify would be rejected) | "
            "'awaiting_signoff' (the check passed; it only needs the manager's Hotovo approval) | "
            "'stale_signoff' (later work outranked the sign-off — must be re-checked on the version) | "
            "'none_finished' (no version was ever finished) | 'ci_red' (the project's checks on the code that "
            "would be deployed failed) | 'ci_running' (those checks are still running)."
        ),
    )
    version_number: Optional[str] = Field(
        default=None,
        description="The implicated version (the one a manager would deploy); None when no version is implicated.",
    )
    version_id: Optional[UUID] = Field(
        default=None,
        description="The implicated version's id — what the re-verify action is posted against.",
    )
    can_reverify: bool = Field(
        default=False,
        description=(
            "True iff THIS user may post 'overit_znovu' for this version right now. Backend-computed: the "
            "matrix is readable more widely than the pipeline action is writable, and only the 'drift' cause "
            "has a handler that accepts the action."
        ),
    )
    ci_detail: Optional[str] = Field(
        default=None,
        description="For 'ci_red' / 'ci_running': which check, which run, what it said (the human sentence).",
    )
    ci_url: Optional[str] = Field(
        default=None,
        description="For 'ci_red' / 'ci_running': the link to that run on GitHub.",
    )
    next_version_id: Optional[UUID] = Field(
        default=None,
        description=(
            "For 'ci_red' (DEV-57): the fix already begun — the newest version started after the blocked one and "
            "not finished (a fast fix or a new version). The screen leads there instead of offering a new fix."
        ),
    )
    next_version_number: Optional[str] = Field(default=None, description="For 'ci_red': that version's number.")
    dedo_brief: Optional[str] = Field(
        default=None,
        description=(
            "For 'ci_red' (DEV-57): the action of Dedo's brief waiting on the project ('fast_fix' | 'new_version'), "
            "None when none waits. The screen leads to it before offering to start a fast fix by hand."
        ),
    )


class DeployMatrix(BaseModel):
    """The full version × customer matrix payload for a project's UAT/PROD tabs.

    One read feeds both tabs: ``verified_versions`` populates the Nasadiť
    dropdown (only Hotovo/verified versions are deployable, §3.4/CR-V2-014), and
    ``rows`` carries each customer's per-environment deployed version + the
    accepted-for-PROD set (§3.3/§3.5).
    """

    project_slug: str
    #: The project's launch mode ('token' | 'password') — drives whether the UAT tab offers a
    #: token-launch 'Spustiť' (opens the app logged-in) vs the plain 'Otvoriť aplikáciu' link (v4.0.30).
    auth_mode: str = "password"
    verified_versions: list[str] = Field(
        default_factory=list,
        description="Deployable (verified / Hotovo) version_numbers — the Nasadiť dropdown options.",
    )
    #: WHY Nasadiť is closed when ``verified_versions`` is empty — cause + implicated version + whether this
    #: user may re-verify it (v4.0.54). Defaulted so an older client / a fixture-built matrix stays valid.
    deployability: DeployBlock = Field(default_factory=DeployBlock)
    can_accept: bool = Field(
        default=False,
        description=(
            "True iff THIS user may record a UAT acceptance (``require_ri_role``). Acceptance is what OPENS "
            "PROD for a (version, customer) — the ri-only gate of v4.0.35/D3, deliberately narrower "
            "than the owner-or-ri UAT deploy. Surfaced so the button can be disabled WITH a reason instead of "
            "looking live and then failing with 403."
        ),
    )
    can_deploy_prod: bool = Field(
        default=False,
        description=(
            "True iff THIS user may deploy to PROD (the deploy route's ``environment == 'prod'`` role gate). "
            "PROD deploy is ri-only by the same v4.0.35/D3 gate as acceptance, while UAT deploy is "
            "open to the project owner — so the PROD 'Nasadiť' cannot be hidden by page-level role and needs "
            "its own flag, or it looks live to a Junior/Medior and then fails with 403."
        ),
    )
    can_deploy: bool = Field(
        default=True,
        description=(
            "Či tento používateľ smie nasadzovať tento projekt VÔBEC — prvá bránka trasy "
            "nasadenia (vlastník alebo správca), platná pre UAT aj PROD. Bez nej sa tlačidlo "
            "„Nasadiť“ tvárilo živo aj pre Mediora, ktorý projekt nevlastní, a skončilo "
            "zamietnutím — tá istá chyba, akú ``can_deploy_prod`` rieši pre PROD."
        ),
    )
    rows: list[DeployMatrixRow] = Field(default_factory=list)


class UatGuideReplacedRead(BaseModel):
    """DEV-1124 — a card of an older version a change of the guide replaces: its title and its version."""

    title: str
    version: str


class UatGuideSectionRead(BaseModel):
    """DEV-90 — one change of the UAT test guide: where, with what, the steps and what has to happen."""

    title: str
    screen: Optional[str] = None
    data: Optional[str] = None
    steps: list[str] = Field(default_factory=list)
    expected: list[str] = Field(default_factory=list)
    #: DEV-634 — the same at every customer (tried once), depends on the customer (tried at each), or not said (an
    #: older guide: tried at each).
    same_for_all: Optional[bool] = None
    #: DEV-634 — why it depends on the customer.
    customer_reason: Optional[str] = None
    #: DEV-690 — the app (and its least version) the change needs in the customer's UAT, as the card writes it.
    requires: Optional[str] = None
    #: DEV-727 — ``True``: the change is tried at the moment of a deployment (in UAT it waits, PROD offers it at the
    #: deployment); ``None`` or ``False`` an ordinary change.
    at_deploy: Optional[bool] = None
    #: DEV-749 — how the test data comes about: steps on the screens before step 1, in order.
    preparation: list[str] = Field(default_factory=list)
    #: DEV-751 — files of the version's test set the card uses (``skuska/<meno>``), offered for download.
    files: list[str] = Field(default_factory=list)
    #: DEV-1075 — programs of the version's test set (``skuska/<meno>.py``) that NEX Studio Visual runs in the app's UAT
    #: backend before Tester tries the card: the data no screen can make.
    programs: list[str] = Field(default_factory=list)
    #: DEV-749 — the day from which the change can be tried (``Kedy: od …``), ISO; ``None`` any day.
    available_from: Optional[str] = None
    #: DEV-1124 — the cards of older versions this change replaces („Nahrádza:“, DEV-750): the UAT page says them on the
    #: card, since the replaced cards leave its list.
    replaces: list[UatGuideReplacedRead] = Field(default_factory=list)


class UatGuideLoginRead(BaseModel):
    """How a customer's first admin signs in to UAT — a login, never a password."""

    customer_id: UUID
    login: Optional[str] = None


class UatGuideAddressRead(BaseModel):
    """DEV-340 — what one placeholder of the guide (``<adresa-inštalácie>``) stands for at one customer's UAT."""

    customer_id: UUID
    placeholder: str
    url: str


class UatGuideRead(BaseModel):
    """DEV-90 — what to try in UAT for one version of the project."""

    version_number: str
    #: ``guide`` the agent's test guide of the verified commit; ``release_notes`` a version from before the guide —
    #: the changes its release note lists; ``none`` nothing to show (the version is not verified, or has neither).
    source: Literal["guide", "release_notes", "none"]
    sections: list[UatGuideSectionRead] = Field(default_factory=list)
    #: The guide says the version changes nothing a user can try — and why.
    nothing_to_test: Optional[str] = None
    changes: list[str] = Field(default_factory=list)
    logins: list[UatGuideLoginRead] = Field(default_factory=list)
    #: DEV-340 — every customer's full UAT address for each placeholder the guide may write; the tab links it.
    addresses: list[UatGuideAddressRead] = Field(default_factory=list)


class UatCheckRead(BaseModel):
    """DEV-91 — what the manager recorded for one change in UAT: tried, or does not work (with what happened)."""

    item: str
    #: DEV-690 — ``postponed``: it cannot be tried now, the note says why.
    status: Literal["tested", "broken", "postponed"]
    note: Optional[str] = None
    checked_by: Optional[str] = None
    #: DEV-839 — the account that recorded it: who recorded it is known by the account, not by the person's name.
    checked_by_id: Optional[UUID] = None
    updated_at: datetime
    #: DEV-550 — „Bolo to pre teba jasné?“: yes, not quite, or not asked (``None``).
    clear: Optional[bool] = None
    #: DEV-634 — a change the same at every customer, recorded at this customer (its name); ``None`` = recorded here.
    from_customer: Optional[str] = None
    #: DEV-981 — recorded by Tester UAT (``checked_by`` is then „Tester UAT“): its result with the evidence — the words
    #: on the screen and whether a screenshot is kept (``GET /skusac/results/{id}/screenshot``).
    skusac_result_id: Optional[UUID] = None
    quote: Optional[str] = None
    has_screenshot: Optional[bool] = None
    #: The ticket „Nefunguje v UAT“ Tester filed (its identifier), or why it could not — then the Manažér files it.
    ticket: Optional[str] = None
    ticket_error: Optional[str] = None


class UatGroupRead(BaseModel):
    """DEV-1331 — a group a card that did not pass goes into after Tester UAT, as the UAT page names it."""

    group: int
    label: str


class UatSortedCardRead(BaseModel):
    """DEV-1331 — a card of the acceptance that did not pass after Tester UAT: its group, why, who decided it and its
    one step (:mod:`backend.services.uat_next_step`)."""

    #: The card as the acceptance names it — „0.2.0: <nadpis>“ when it covers several versions.
    item: str
    #: The card as its guide titles it — what ``checks`` and the guide carry.
    title: str
    #: The version whose guide the card is in.
    version_number: str
    #: 1–5 (:data:`backend.services.uat_triage.GROUPS`); ``None`` while the agent is yet to judge the card.
    group: Optional[int] = None
    label: str
    why: str
    decided_by: Literal["rule", "agent", "person"]
    #: A person confirmed the group — always for a person's own choice; the agent's verdict waits for it.
    confirmed: bool = False
    #: The kind of the one step — the page draws its controls by it.
    step: Literal["confirm", "person", "outside", "new_version", "agent"]
    #: The step in a sentence for the Manažér.
    said: str
    #: Of groups 1 and 2 — the open tickets a new version takes for the card, oldest first.
    tickets: list[str] = Field(default_factory=list)
    #: Of group 5 — what the cockpit's vendor calls the fault, once it has it.
    fault: Optional[str] = None
    #: The rule left the card to the agent — a person confirms its verdict or chooses another group.
    may_decide: bool = False


class UatTriageRead(BaseModel):
    """DEV-1331 — the acceptance of the version on the customer's UAT after Tester UAT: every card that did not pass in
    its group with its one step, and the sentence above the cards."""

    #: The version on UAT — the acceptance's.
    version_number: str
    #: The customer's latest run of Tester UAT: none yet, at work, or ended.
    run: Literal["none", "live", "ended"]
    #: Nothing holds the acceptance.
    ready: bool
    #: „Po Testerovi UAT u zákazníka …: …“ — after a run, while a card still holds the acceptance; else ``None``.
    summary: Optional[str] = None
    cards: list[UatSortedCardRead] = Field(default_factory=list)
    #: The cards nothing was found about after the run — a new run tries them.
    untried: list[str] = Field(default_factory=list)
    #: The groups a person may choose from, in their order.
    groups: list[UatGroupRead] = Field(default_factory=list)


class UatCardGroupWrite(BaseModel):
    """DEV-1331 — a person's decision about the group of a card the rule leaves to the agent: ``group`` empty confirms
    the agent's verdict, a group with ``reason`` is the person's choice."""

    #: The version whose guide the card is in.
    version_number: str = Field(..., min_length=1, max_length=50)
    item: str = Field(..., min_length=1, max_length=2000)
    group: Optional[int] = Field(default=None, ge=1, le=5)
    reason: Optional[str] = Field(default=None, max_length=4000)


class UatMoveRead(BaseModel):
    """DEV-1331 — a card the Manažér marked „Vyskúša sa v PROD“: tried at the deployment to PROD, not in UAT."""

    item: str
    reason: str
    moved_by: Optional[str] = None
    moved_at: datetime
    #: The ticket „Nefunguje v PROD“ a „Nefunguje“ at the deployment filed (its identifier).
    ticket: Optional[str] = None
    #: Why the ticket could not be filed just now — then the Manažér files it himself.
    ticket_error: Optional[str] = None


class UatProdMoveWrite(BaseModel):
    """DEV-1331 — mark a card outside the app „Vyskúša sa v PROD“, always with why."""

    #: The version whose guide the card is in.
    version_number: str = Field(..., min_length=1, max_length=50)
    item: str = Field(..., min_length=1, max_length=2000)
    reason: Optional[str] = Field(default=None, max_length=4000)


class UatProgressRead(BaseModel):
    """DEV-91 — the changes to try in one version for one customer, and how far the testing got."""

    version_number: str
    #: The changes in the guide's order — its section titles, or the release note's changes of an older version.
    items: list[str] = Field(default_factory=list)
    checks: list[UatCheckRead] = Field(default_factory=list)
    tested: int = 0
    total: int = 0
    untested: list[str] = Field(default_factory=list)
    broken: list[str] = Field(default_factory=list)
    #: DEV-550 — the changes that work but were not clear to the person.
    unclear: list[str] = Field(default_factory=list)
    #: DEV-690 — the changes the Manažér could not try now (their check's note says why).
    postponed: list[str] = Field(default_factory=list)
    #: DEV-690 — the changes waiting for the app their card needs in the customer's UAT: {change: why}.
    waiting: dict[str, str] = Field(default_factory=dict)
    #: DEV-995 — of an earlier version the customer's UAT carries under a newer one: ``items`` are only its cards that
    #: were not green when the newer version came, and here is what each had recorded before then — its history; the
    #: card waits to be tried again.
    previous: list[UatCheckRead] = Field(default_factory=list)
    #: DEV-1124 — the changes tried at the deployment to PROD (DEV-727), apart from ``items``: the UAT page shows them
    #: at the end of its list in grey and „everything green“ in UAT does not count them; their records are in
    #: ``checks``. (A change a newer version replaced is in neither — it is never tried.)
    at_deploy: list[str] = Field(default_factory=list)
    #: DEV-1331 — of the version on the customer's UAT: the acceptance after Tester UAT, every card that did not pass in
    #: its group; ``None`` for an earlier version the UAT carries (its cards are in the acceptance of the one on UAT).
    triage: Optional[UatTriageRead] = None
    #: DEV-1331 — of ``at_deploy``, the cards the Manažér marked „Vyskúša sa v PROD“, with why and who.
    moved: list[UatMoveRead] = Field(default_factory=list)


class UatCheckWrite(BaseModel):
    """DEV-91 — record what the manager found for one change; ``status`` empty takes the record back."""

    version_number: str = Field(..., min_length=1, max_length=50)
    item: str = Field(..., min_length=1, max_length=2000)
    status: Optional[Literal["tested", "broken", "postponed"]] = None
    note: Optional[str] = Field(default=None, max_length=4000)
    #: DEV-550 — the answer to „Bolo to pre teba jasné?“ for a change that works.
    clear: Optional[bool] = None
