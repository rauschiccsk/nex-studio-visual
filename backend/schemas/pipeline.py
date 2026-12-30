"""Pydantic schemas for the pipeline cockpit API (F-007 §6, CR-NS-018 Phase 3)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from backend.db.models.pipeline import (
    ACTOR_VALUES,
    BLOCK_REASON_VALUES,
    FLOW_TYPE_VALUES,
    MESSAGE_KIND_VALUES,
    STAGE_VALUES,
    STATUS_VALUES,
)

# Literal aliases sourced from the DB CHECK value tuples (v0.7.0 R2, D2) — the response-schema enums
# and the DB constraints share ONE source so they cannot drift. FastAPI introspects each ``Literal``
# into an OpenAPI ``enum``, which drives the generated FE pipeline types (R2-b). ``Literal[<tuple>]``
# is equivalent at runtime to spelling the members out (``Literal["a", "b"]`` already passes a tuple),
# and Pydantic validates them; the backend uses no static type-checker (intentional), so the dynamic
# construction needs no ``# type: ignore``.
FlowType = Literal[FLOW_TYPE_VALUES]
PipelineStage = Literal[STAGE_VALUES]
PipelineActor = Literal[ACTOR_VALUES]
PipelineStatus = Literal[STATUS_VALUES]
BlockReason = Literal[BLOCK_REASON_VALUES]
MessageKind = Literal[MESSAGE_KIND_VALUES]


class PipelineStateRead(BaseModel):
    """Serialised ``pipeline_state`` row — "who is on turn and what's next"."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    version_id: UUID
    flow_type: FlowType
    current_stage: PipelineStage
    current_actor: PipelineActor
    status: PipelineStatus
    next_action: str
    is_regate: bool
    iteration: int
    #: R4 (D1): why the pipeline is ``blocked`` (authoritative; replaces the FE ``isErrorBlock`` heuristic).
    #: ``None`` whenever ``status != 'blocked'`` (and on legacy blocked rows pre-067 → FE heuristic fallback).
    block_reason: Optional[BlockReason] = None
    #: ICCINT-126: prečo je stavba ``paused``. ``fix_ready`` je VÝZVA (oprava podľa pokynu Manažéra je
    #: pripravená a čaká na jedno kliknutie) — kokpit na ňu vykreslí rovnako nápadný pruh ako na
    #: ``decision_needed``. ``token_limit`` je prekážka, ``manazer`` si pozastavenie vyžiadal sám.
    #: ``None`` vždy, keď ``status != 'paused'`` (a na starých riadkoch) — okrem ``agent_working`` +
    #: ``manazer``: pauza je vyžiadaná a AI Agent ešte dokončuje rozrobenú úlohu (ICCINT-163).
    pause_reason: Optional[str] = None
    #: STEP 5 (step5-kontrola-design.md MAJOR): the build register — ``'conversation'`` for a spine build,
    #: ``None`` for the legacy phase automaton. ADDITIVE (``mode`` already exists on the ``PipelineState``
    #: model — CR spine STEP 1): the FE PhaseBar branches its phase strip on ``board.state.mode`` and could
    #: not compile without it exposed here. Legacy consumers ignore the extra optional field.
    mode: Optional[str] = None
    #: ICCINT-13: Dedo has fixed the NEX Studio bug this build escalated and the build is waiting for the
    #: Manažér to start the next agent turn. Exposed so the cockpit can render the ONE resume affordance
    #: (``PokracovatPoOpraveBar``) with the right words — "we fixed it, press Pokračovať" — rather than the
    #: generic build-resume rung, which is about a PAUSED build and would be a lie here.
    resume_after_framework_fix: bool = False
    #: DEV-204 — a restart cut the build off; the screen offers „Pokračovať“ in whichever phase.
    resume_after_restart: bool = False
    #: ICCINT-75: odkedy sa na tomto ťahu pracuje (``None``, keď sa nepracuje).
    #:
    #: „Pracuje sa“ bez toho, odkedy, je polovičná odpoveď. Manažér potrebuje rozoznať ťah spustený pred
    #: pol minútou od ťahu, ktorý visí tretiu hodinu — inak ticho pri práci a ticho pri poruche vyzerajú
    #: rovnako a on nemá ako rozhodnúť, či počkať, alebo volať pomoc.
    working_since: Optional[datetime] = None
    #: DEV-1104 — the Staviteľ and Poradca agree on where the build stopped (DEV-540, Poradca answers the round): the
    #: status label of Riadiace centrum shows the agents conferring instead of a stop. Set where the state goes out
    #: (``action_labels.read_state``) from the round the agreement bar reads; a bare row reads ``False``.
    agreement_running: bool = False
    created_at: datetime
    updated_at: datetime


class PipelineMessageRead(BaseModel):
    """Serialised ``pipeline_message`` row (append-only log entry)."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    version_id: UUID
    stage: str
    author: str
    recipient: str
    kind: MessageKind
    content: str
    status: str
    #: Free-form per-message structured data (deliverables / commits / findings / usage / timing / the
    #: synthesis & autonomous markers …). Legible-cockpit-output fix adds ``report``: the agent's full
    #: human-readable markdown report body — the rich source the cockpit bubble renders, while ``content``
    #: stays the one-line summary. Additive within the existing freeform dict — no schema / codegen change.
    payload: Optional[dict[str, Any]] = None
    created_at: datetime
    #: Monotonic insertion order (CR-NS-018). Carried in the payload so both the REST
    #: board and the incremental WS broadcast expose the authoritative order — clients
    #: can sort by it instead of relying on arrival timing.
    seq: int


class CockpitTicketRead(BaseModel):
    """DEV-549 — the ticket a build stopped on a fault of the cockpit waits on, as Plane has it now."""

    identifier: str
    url: str
    #: The column it stands in — ``None`` when Plane did not answer (``problem`` says why).
    state: Optional[str] = None
    #: The technical team closed it with its answer — „Prečítaj odpoveď v tikete“ has something to read.
    answered: bool = False
    problem: Optional[str] = None


class ProjectWaitRead(BaseModel):
    """DEV-571 — the build stands on another project of the cockpit: the ticket for it and where it stands."""

    #: ``proposed`` — Poradca prepared the ticket, the Manažér founds it; ``waiting`` — the ticket is in the other
    #: project; ``delivered`` — that project's version with it is done.
    status: Literal["proposed", "waiting", "delivered"]
    project_name: str
    project_slug: str
    title: str
    identifier: Optional[str] = None
    url: Optional[str] = None
    #: The version of the other project the ticket is in — ``None`` until the Manažér puts it in one.
    in_version: Optional[str] = None
    delivered_version: Optional[str] = None
    #: The build goes on by itself once delivered (the agreement of the Staviteľ and Poradca).
    by_itself: bool = False


class DedoProposalRead(BaseModel):
    """A finding from our technical team WAITING for the Manažér's click (ICCINT-24).

    Board-level rather than "the FE finds it in ``recent_messages``" on purpose: that list is the last N
    messages, so on a busy build a proposal would silently scroll out of the tail and the cockpit would
    stop offering something that still exists. A bar that renders from THIS field is honest in both
    directions — present exactly when there is an open proposal, absent exactly when there is not.

    ``proposed_action`` is the verb the send will use (``uprav`` / ``answer`` / ``ask``) — the same one the
    Manažér would have clicked himself. The cockpit says in plain Slovak what it will do; it never asks him
    to choose an engine verb.
    """

    message_id: UUID
    #: Dedo's own wording, verbatim. The cockpit shows it EDITABLE — the Manažér may add to it or rephrase
    #: it, and what he actually sends is what goes to the agent (this text stays on the archived row).
    content: str
    proposed_action: str
    created_at: datetime


class DecisionCardContextRead(BaseModel):
    """DEV-4: what one open decision card says about where its question came from and what a choice reopens —
    computed from the version's whole record (:func:`orchestrator.decision_card_context`), not the message tail."""

    #: The question of the decision this ``dosledok`` card follows from; ``None`` when that one is not on record.
    origin_of_question: Optional[str] = None
    #: What the Manažér chose in that decision.
    origin_of_choice: Optional[str] = None
    #: How many closed (answered) decisions follow from this card's decision — a figure, never a recommendation.
    reopens_closed: int = 0


class RoundGainRead(BaseModel):
    """DEV-5: what the latest Auditor round of the phase found — told to the Manažér as what it GAINED."""

    findings: int
    blocking: int
    #: How many would have passed every automatic test and shown only at the customer; ``None`` when the round's
    #: findings do not say (records from before DEV-5, the cockpit's own engine findings).
    escaped: Optional[int] = None


class ConsultationDirectionRead(BaseModel):
    """DEV-5 (ICCINT-124): direction, not state — from the version's whole record
    (:func:`orchestrator.consultation_direction`)."""

    closed: int
    open: int
    #: Blocking findings per Auditor round of the open consultation's phase, in order — raw numbers, no verdict.
    blocking_by_round: list[int] = []
    last_round: Optional[RoundGainRead] = None


class BoardTask(BaseModel):
    """The Programovanie task currently in focus, for the who's-up status (WS-C2, CR-NS-035; v2 §4.4.2)."""

    number: int
    title: str


class AgentSession(BaseModel):
    """Per-agent liveness for the who's-up status — ``idle`` / ``active`` / ``stale`` from R1's
    ``OrchestratorSession.last_input_at`` heartbeat. v2: only the two agents (AI Agent / Auditor)."""

    role: str
    status: Literal["idle", "active", "stale"]


class CiStatusRead(BaseModel):
    """Čo hovorí CI o commite, na ktorom projekt stojí (ICCINT-129, druhá polovica).

    Manažér sa o červenom zostavení dozvedel až na bráne Verifikácie — čiže vtedy, keď je verzia
    „hotová" a prerába sa. Kto vidí červenú pri druhom commite, sa do toho stavu nedostane.

    ⚠️ Verdikt vynáša :func:`backend.services.ci_status.verdikt` — to isté pravidlo, podľa ktorého
    sa riadi brána. Dva kusy kódu, ktoré si samostatne vykladajú „čo je červená", sa raz rozídu.
    """

    #: ``green`` · ``red`` · ``unknown``. Nevedomosť sa nesmie tváriť ako dobrá správa.
    stav: str
    #: Veta pre človeka — pri červenej menuje POSTUP aj číslo behu, nie len číslo.
    detail: str
    #: Commit, o ktorom to platí.
    sha: Optional[str] = None
    #: DEV-51: niektorý beh ešte nedobehol — verzia sa nasadí, až keď dobehne.
    bezi: bool = False
    #: DEV-51: odkaz na zlyhaný (alebo ešte bežiaci) beh na GitHube.
    url: Optional[str] = None


class VizualCheckRead(BaseModel):
    """One thing to check in the Vizuál, with the engine-made link to its screen (DEV-36); ``url`` is ``None``
    when the screen cannot be opened directly."""

    screen: str
    action: str
    expected: str
    url: Optional[str] = None
    #: DEV-162: the frontend the screen is in, by its name (Administrácia / Web) — only when there is more than one.
    frontend: Optional[str] = None


class VizualChecklistRead(BaseModel):
    """What to check in the Vizuál after one turn (DEV-36). ``seq`` is the message that carries it — the key the
    cockpit ticks items under; ``round`` is ``first`` (the first draft) or ``change``."""

    seq: int
    round: str
    items: list[VizualCheckRead]
    not_verifiable: list[str] = []


class DatabaseSchemaRead(BaseModel):
    """The version's database schema against the approved one in the Knowledge Base (DEV-7) — what the Manažér
    approves when the Návrh or a Programovanie stop changes the database. ``approver_role`` is the only role that
    may approve it (``icc/SCHEMA_GOVERNANCE.md``); the screen greys the approval out for anyone else."""

    path: str
    kb_path: str
    kb_exists: bool
    changes: bool
    added_lines: int
    removed_lines: int
    approver_role: str


class VizualFrontendPreviewRead(BaseModel):
    """DEV-162: the live preview of one frontend of a Web project."""

    name: str
    label: str
    directory: str
    state: Literal["running", "starting", "failing", "stopped", "missing"]
    url: Optional[str] = None
    reason: Optional[str] = None


class VizualPreviewRead(BaseModel):
    """DEV-127: the live preview of the Vizuál step as it really is — running, stopped (and why), or not needed."""

    needed: bool = Field(description="False outside the Vizuál step and when the AI's mockup is the preview.")
    state: Literal["running", "starting", "failing", "stopped", "missing", "not_needed"]
    url: Optional[str] = None
    reason: Optional[str] = Field(default=None, description="The last error line a stopped preview left.")
    #: DEV-162: each frontend's preview when the project has more than one (a Web project); empty otherwise.
    frontends: list[VizualFrontendPreviewRead] = Field(default_factory=list)


class BoardCiGate(BaseModel):
    """DEV-261 — the step from Programovanie to Verifikácia held by the CI of the commit the cockpit pushed: still
    running (``pending``) or red (``red`` — „Vrátiť agentovi na opravu“ is offered instead of the step). DEV-308 — also
    the sign-off after Verifikácia while the CI of the last commit runs (``pending``; DEV-201)."""

    state: Literal["pending", "red"]
    #: The sentence the Manažér reads beside the held step.
    message: str


class PipelineBoardRead(BaseModel):
    """Vývoj board snapshot: current 5-phase state + the most recent messages (CR-V2-021).

    The v2 Vývoj board (design §4.4.2) renders a horizontal bar (Príprava → Návrh → Vizuál →
    Programovanie → Verifikácia → Hotovo) whose chips ARE the tabs. The description used to enumerate
    four phases and omit VIZUÁL — the phase this product is named for and the one added by CR-1 —
    while ``STAGE_VALUES`` has carried it all along; the count and the list are taken from there.
    Each phase's durable artifact (Špecifikácia .md /
    design doc / coding log / Auditor verdict) is read by the FE from ``recent_messages`` (the phase
    gate_report / verdict carries it in ``payload['report']``). ``state`` is ``None`` until ``start``.

    The v1 Gate-E / gate_g / Coordinator board fields (``gate_e_open_findings`` / ``release_acceptance_
    satisfied`` / ``regate_proposal`` / ``coordinator_triage`` / ``autonomous_decisions_summary``) are
    DROPPED — there is no Gate E, no gate_g release-gate, and no Coordinator hub in this model.
    """

    state: Optional[PipelineStateRead] = None
    recent_messages: list[PipelineMessageRead] = Field(default_factory=list)
    #: Backend-authoritative set of schvaľovacie-body actions valid to OFFER right now (WS-C1, CR-NS-030;
    #: rebuilt to the dial-governed v2 verbs in CR-V2-009 — ``approve_spec`` / ``schvalit`` / ``uprav`` /
    #: ``pokracovat`` / ``ask`` / ``answer`` / ``verdict`` / ``pause``). The FE renders only these; empty when
    #: the pipeline hasn't started.
    available_actions: list[str] = Field(default_factory=list)
    #: DEV-615 — why „Spustiť tvorbu špecifikácie“ would be refused (the version has no Zadanie and no ticket); the
    #: button stands greyed with this sentence. ``None`` once the version can start, and on a started one.
    start_held: Optional[str] = None
    #: DEV-261 — why „Prejsť na overenie“ is held after Programovanie; ``None`` when nothing holds it.
    ci_gate: Optional[BoardCiGate] = None
    #: Build-readiness facts (WS-C1, CR-NS-030) the FE uses to DISABLE the Programovanie sign-off button when
    #: not satisfiable. ``all_tasks_done`` is TRUE only when the plan exists and EVERY task reached ``done`` —
    #: a ``todo``, a ``failed`` or a stuck ``in_progress`` task all read as work remaining (the last of those
    #: used to slip through and let the board finish a half-built version). ``build_open_findings`` > 0 → a
    #: failed/unverified task. Defaults are the permissive "ready" values so an absent field never disables.
    #: Also feeds the Programovanie split-view task progress (design §4.5).
    all_tasks_done: bool = True
    build_open_findings: int = 0
    #: The Programovanie task currently in focus (WS-C2, CR-NS-035) — in_progress while coding, else the held
    #: failed task at a fix-loop HALT; the who's-up status shows "#N: title". ``None`` outside Programovanie.
    current_task: Optional[BoardTask] = None
    #: Per-agent liveness (idle / active / stale) for the who's-up status — one entry per v2 agent role
    #: (AI Agent / Auditor). An absent field on an older board → the FE renders no staleness indicator.
    agent_sessions: list[AgentSession] = Field(default_factory=list)
    #: CR-V2-056 (reality-anchoring): is this version VERIFIED *right now*, COMPUTED from the live repo (the
    #: Verifikácia PASS verdict's bound commit SHA vs the current HEAD) — NOT a stored 'done' snapshot. Lets
    #: the board reflect reality: a version whose HEAD drifted past its verified commit shows a stale-PASS
    #: warning instead of a frozen green. ``verified_provenance`` is the reason: ``sha_match`` (verified) /
    #: ``sha_drift`` (was verified, HEAD moved past it — the frozen PASS the FE flags) / ``unbound`` /
    #: ``legacy`` / ``repo_unreadable`` / ``no_pass`` (never passed / re-judge pending).
    verified: bool = False
    verified_provenance: str = "no_pass"
    #: Durable "the Špecifikácia was frozen" flag (STEP 2 follow-up): TRUE iff at least one
    #: ``kind='approval'`` message exists for this version. The FE Špecifikácia badge reads THIS
    #: (not the truncated ``recent_messages`` tail, and not ``available_actions`` — ``approve_spec``
    #: stays offerable after approval). Correct for BOTH conversation and legacy builds; additive,
    #: no migration. Defaults False so an absent field on an older board never reads as approved.
    spec_approved: bool = False
    #: CR-1 (nex-studio-visual, cockpit Vizuál surface): the live-preview URL of the running dev-server sandbox
    #: (``https://vizual-<slug>.isnex.eu``) — the ``payload.vizual_url`` of the LATEST ``vizual`` ∧
    #: ``notification`` message that carries one, else ``None``. The cockpit Vizuál page embeds this in an
    #: iframe so the Manažér can walk the running app while the AI edits it. Additive, no migration; ``None``
    #: whenever the version never entered the ``vizual`` stage (or no URL was recorded yet).
    vizual_url: Optional[str] = None
    #: DEV-373: the name of every build button in this state, by its action — the screen draws these words and
    #: Poradca reads them (``backend/services/action_labels.py``). Empty only on a board without a state.
    action_labels: dict[str, str] = {}
    #: DEV-371: the build stands blocked because the start check after a fix failed twice on a download (the
    #: network, not the code) — the screen's „Skús znova“ then sends a plain retry, not „find the cause and fix it“.
    check_failed_on_download: bool = False
    #: DEV-36: every list of what to check in the Vizuál, oldest first — read from the database, so the count at
    #: „Schváliť vizuál" covers them all even when the first one fell out of ``recent_messages``.
    vizual_checklists: list[VizualChecklistRead] = []
    #: DEV-7: the version's database schema — ``None`` when the version has no schema document.
    database_schema: Optional[DatabaseSchemaRead] = None
    #: ICCINT-24: the open proposal from our technical team, or ``None`` when there is none (the usual
    #: case). Honest-by-construction: the cockpit bar renders IF AND ONLY IF this field is set, so a
    #: proposal can never be silently pending behind a screen that offers nothing — and a handled one
    #: (sent or rejected) is never offered twice, because resolving it archives the row.
    dedo_proposal: Optional[DedoProposalRead] = None
    #: DEV-571: what the build waits on in another project of the cockpit — ``None`` when it does not.
    project_wait: Optional[ProjectWaitRead] = None
    #: DEV-4: per open decision card (by its ``key``) — the decision it follows from and how many closed decisions a
    #: different choice reopens, from the whole record. Empty when no decision is offered.
    decision_context: dict[str, DecisionCardContextRead] = {}
    #: DEV-5: the direction line over the cards and the latest round's gain — ``None`` when no decision is offered.
    consultation_direction: Optional[ConsultationDirectionRead] = None


class DedoProposalSendRequest(BaseModel):
    """Body for ``POST /pipeline/{version_id}/dedo-proposal/send`` (ICCINT-24) — what the Manažér is
    actually sending, and WHICH finding he decided about.

    ``text`` is the content of the box he was shown: Dedo's wording, possibly edited. It is required and
    non-empty on purpose — this endpoint sends what the MANAŽÉR has in front of him, never a text the
    server substitutes on his behalf; an empty box is a mistake, not consent to send the original.

    ``message_id`` is the proposal that was ON HIS SCREEN, and it is what makes the guarantee true rather
    than probable (audit 2026-08-23, finding 1). Without it the server looked up "the currently open
    proposal" again at click time, so a finding Dedo wrote in between — the cockpit reconciles every 25 s,
    and re-measuring is his normal mode — would be executed with ITS verb, not the one written on the
    button the Manažér pressed. Naming the row means the server either does exactly what he decided, or
    refuses (409) and tells him what changed.
    """

    message_id: UUID = Field(..., description="The proposal the Manažér was shown (PipelineBoardRead.dedo_proposal).")
    text: str = Field(..., min_length=1, description="The text to send — Dedo's proposal as the Manažér edited it.")


class DedoProposalRejectRequest(BaseModel):
    """Body for ``POST /pipeline/{version_id}/dedo-proposal/reject`` (ICCINT-24).

    Declining names the proposal too, and for the same reason as the send: a reject that re-resolved "the
    open one" declined whatever had arrived most recently while the finding the Manažér actually rejected
    stayed open, ready to be offered again as though he had never looked at it.
    """

    message_id: UUID = Field(..., description="The proposal the Manažér was shown and is declining.")


class PipelineActionRequest(BaseModel):
    """Director action body for ``POST /pipeline/{version_id}/action``.

    ``action`` and ``payload`` shape are validated by the orchestrator
    (F-007 §5.2); invalid values surface as HTTP 4xx via the router.
    """

    action: str
    payload: Optional[dict[str, Any]] = None


class ScreenshotUpload(BaseModel):
    """DEV-534 — one screenshot as the screen sends it: its name and the content in base64, like Poradca's (DEV-52)."""

    name: str = ""
    data: str


class PipelineRelayRequest(BaseModel):
    """Body for ``POST /pipeline/{version_id}/relay`` (CR-V2-015) — a Manažér message typed in the
    read-only AI Agent tab.

    SPIKE-IO Model B: the message is RELAYED by the engine as the next ``--resume`` turn (the engine is the
    sole writer to the warm ``claude`` session) — it is NEVER keystroked into the PTY. When a turn is in
    flight the message is enqueued behind it; when settled it dispatches immediately as an ``ask``/``answer``.
    """

    text: str = Field(..., min_length=1, description="The Manažér's message to relay to the Staviteľ.")
    images: list[ScreenshotUpload] = Field(
        default_factory=list, description="DEV-534 — screenshots pasted into the message (base64), shown in the thread."
    )


class ScreenshotLimits(BaseModel):
    """DEV-534 — what the conversation box takes: Poradca's limits, images only (one check: attachments.accept)."""

    attachment_max_bytes: int
    attachments_max_count: int
    attachments_max_total_bytes: int
    attachment_types: list[str]


class PipelineRelayResponse(BaseModel):
    """Result of a relay: whether the message was ENQUEUED behind an in-flight turn (``deferred``) or
    dispatched immediately, plus the current board snapshot."""

    deferred: bool
    board: PipelineBoardRead
