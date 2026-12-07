"""Orchestration pipeline models — F-007 Orchestration Cockpit (CR-NS-018).

Backend-owned single source of truth for the multi-agent pipeline. Two
tables:

* :class:`PipelineState` — one row per version (``version_id`` UNIQUE). A
  single ``SELECT`` answers "who is on turn and what's next" — the root
  problem F-007 solves. Created lazily by the orchestrator when a pipeline
  actually starts via the cockpit (never eager-seeded).
* :class:`PipelineMessage` — append-only typed message log. The v1 5-role
  file-bus is retired (v2.0.0 CR-V2-017): with only the AI Agent + Auditor
  there are no roles to bus between, so the engine records every turn here as
  a typed in-DB message — Manažér decisions, agent reports, and the Auditor's
  verdict — giving a queryable audit trail (alongside the PTY log + phase tabs).

Enums follow the codebase convention (``String`` + DB ``CHECK`` constraint,
not native PG ENUM). Phase 1 of F-007 §12.
"""

from datetime import datetime, timezone

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    Float,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    event,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP, UUID

from backend.db.models.base import Base, TimestampMixin, UUIDMixin

# Canonical enum value tuples — the SINGLE SOURCE OF TRUTH for both the DB CHECK constraints
# (below) and the Pydantic ``Literal`` schemas (``backend/schemas/pipeline.py`` imports these),
# so the two can never drift (v0.7.0 R2, D2). String + CHECK rather than native PG enum follows
# the codebase convention (F-007 §3.1, §12). Declaration order is meaningful — it is preserved
# into the OpenAPI ``enum`` arrays and the generated FE union member order (R2-b).
# v2.0.0 (CR-V2-001): the v1 5-role serial waterfall (Designer/Customer/Implementer/Auditor/
# Coordinator across 11 stages) collapses to TWO agents — AI Agent (doer) + Auditor (independent
# verifier) — across 5 phases (priprava → navrh → vizual → programovanie → verifikacia) + done. flow_type
# drops 'cr'/'bug' (OQ-1): every change is a 'new_version' (full 4-phase) or a 'fast_fix' (short path).
FLOW_TYPE_VALUES = ("new_version", "fast_fix")
STAGE_VALUES = (
    "priprava",
    "navrh",
    # CR-1 (nex-studio-visual): the live-preview "Vizuálna konzultácia" phase — the AI-built FE renders
    # live in the cockpit for the Manažér to walk + approve BEFORE Programovanie (spec §3.A). Inserted
    # after ``navrh`` so the phase order is Príprava → Návrh → Vizuál → Programovanie → Verifikácia → Hotovo.
    "vizual",
    "programovanie",
    "verifikacia",
    "done",
)
# Actors (PipelineState.current_actor) = the AGENTS on turn: AI Agent + Auditor. Participants
# (message author/recipient) additionally include the human operator (``manazer`` — renamed from
# ``director`` in CR-V2-004), ``system`` (message-only) and ``dedo`` (message-only). (F-007 §3.1, §4.2.)
ACTOR_VALUES = ("ai_agent", "auditor")
# ICCINT-12: ``dedo`` — the NEX Studio technical team. The AI Agent can already escalate TO Dedo
# (``block_reason='framework_issue'``, delivered by :mod:`backend.services.dedo_escalation`); the way BACK did
# not exist, so Dedo's answer had to be retyped by a human into the Manažér's box. Dedo is a PARTICIPANT,
# never an ACTOR: he is never "on turn" — he does not build, he only answers — so ``current_actor`` stays
# restricted to :data:`ACTOR_VALUES` and no state machine can ever wait on him. Appended LAST so the
# declaration order of the existing values (which is preserved into OpenAPI enums, see the note above) is
# untouched. See :mod:`backend.services.dedo_message` for the write path + prompt delivery.
# DEV-540: ``poradca`` — in the agreement of the Staviteľ and Poradca his answers are build messages, so Riadiace
# centrum shows the whole conversation; a participant, never an actor, like Dedo.
PARTICIPANT_VALUES = ACTOR_VALUES + ("manazer", "system", "dedo", "poradca")
STATUS_VALUES = ("agent_working", "awaiting_manazer", "blocked", "paused", "done")
# Why a ``blocked`` state happened (v0.7.0 R4, D1) — the authoritative, persisted reason the FE
# reads INSTEAD of the fragile ``lastMessage.author == "system"`` heuristic. ``agent_question`` = the
# worker asked something (Manažér answers); ``agent_error`` = the worker's turn failed
# (a build-task / phase deliverable fail); ``parse_exhaustion`` = the worker produced no parseable output
# after retries; ``system_error`` = an engine-side step failed (UAT deploy / release verify / task-plan
# write / gate mechanical). SET deterministically at each block site (orchestrator), CLEARED when the
# status leaves ``blocked`` (the set-listener below). NULL whenever the pipeline isn't blocked.
# CR-V2-041: ``decision_needed`` — the build is blocked on a multi-decision CONSULTATION (the AI Agent
# translated a problem/Auditor-findings into a queue of plain-language decisions the Manažér answers by
# click). Distinct from ``agent_question`` (a single free-text Q) so the FE renders Decision Cards.
# Director observation #6: ``framework_issue`` — AGENT-INITIATED escalation to Dedo. The AI Agent hit an
# error it CANNOT fix because the fix requires a change to NEX Studio ITSELF (the framework/tooling, §15) —
# something the Manažér objectively cannot do. The build settles ``blocked``/``framework_issue`` with a
# message for Dedo (delivered via the Dedo escalation channel inbox + a Telegram ping) and offers the Manažér
# the ONE move he has — ``nahlasit_znova`` (re-send the report). Only DEDO clears the block, from the host
# (``backend.services.dedo_unblock`` — ICCINT-13); the build then waits on the Manažér's "Pokračovať".
# ICCINT-43: ``check_failed`` — a CHECK the engine ran itself came back negative. Nobody failed: not the
# agent (``agent_error``), not the engine (``system_error``). The work is simply not finished, and the
# measurement says so. It earns its own value because the FE renders these reasons as a sentence to the
# Manažér, and the sentence for the other reasons NAMES A CULPRIT. On 29.08.2026 the end-of-Programovanie
# boot re-check borrowed ``agent_error`` and the screen read "Agent zlyhal" over an agent whose fix had
# worked — the exact class of untruth ICCINT-42 had been written to remove.
BLOCK_REASON_VALUES = (
    "agent_question",
    "decision_needed",
    "agent_error",
    "system_error",
    "parse_exhaustion",
    "framework_issue",
    "check_failed",
    # DEV-7: the AI Agent needs a database change only Ri may approve — a card with „Schváliť", not a free answer.
    "schema_approval",
    # DEV-571: the build stands on another project of the cockpit — the ticket for it, then the wait, then „Pokračovať“.
    "other_project",
)
MESSAGE_KIND_VALUES = (
    "kickoff",
    "question",
    "answer",
    "gate_report",
    "directive",
    "approval",
    "return",
    "verdict",
    "notification",
    # CR-V2-041: a CONSULTATION — the AI Agent's ai_agent→manazer queue of decisions (each plain-language,
    # with options + a recommendation) the Manažér resolves one-at-a-time; payload carries the decisions[].
    "consultation",
)
#: Lifecycle of one recorded message. ``pending`` is a PROMISE OF DELIVERY: the message is queued for the
#: agent and the next turn WILL carry it (ICCINT-12 — ``dedo_message.pending_for_prompt`` folds it into the
#: top of the prompt, then flips it ``delivered``).
#:
#: ``proposed`` (ICCINT-24) is the opposite of that promise and exists to make the difference structural
#: rather than a matter of care: the message is a FINDING WAITING FOR THE MANAŽÉR'S CLICK, and the agent
#: does not know it exists. Nothing delivers a ``proposed`` row — every delivery query keys on ``pending``
#: — so a proposal reaches the agent only when the Manažér presses send, and then as HIS message, through
#: the ordinary ``uprav``/``answer``/``ask`` verbs. It ends ``archived`` — sent, rejected, or superseded by
#: a newer finding — never ``pending``: there is no transition from "proposed" to "queued for the agent".
MESSAGE_STATUS_VALUES = ("pending", "delivered", "answered", "archived", "proposed")


def _sql_in_list(values: tuple[str, ...]) -> str:
    """Render a tuple of enum values as a SQL ``IN`` list fragment (``'a', 'b', 'c'``).

    Builds the CHECK-constraint body from the canonical tuples above so the DB constraint and the
    Pydantic ``Literal`` schema share one source. The output is byte-identical to the previously
    hand-written fragments — no schema change, no migration (v0.7.0 R2).
    """
    return ", ".join(f"'{v}'" for v in values)


class PipelineState(Base, UUIDMixin, TimestampMixin):
    """Current orchestration state for one version's pipeline (F-007 §4.1)."""

    __tablename__ = "pipeline_state"

    version_id = Column(
        UUID(as_uuid=True),
        ForeignKey("versions.id", ondelete="CASCADE"),
        nullable=False,
    )
    flow_type = Column(String(16), nullable=False)
    current_stage = Column(String(16), nullable=False)
    current_actor = Column(String(16), nullable=False)
    # The longest status value ('agent_working' / 'awaiting_manazer') needs > 16. Kept String(20)
    # (CR-V2-004 renamed the value, not the width — 'awaiting_director' was 17, 'awaiting_manazer' is 16).
    status = Column(String(20), nullable=False)
    #: Human-readable "what happens next" sentence rendered on the board.
    next_action = Column(Text, nullable=False, server_default="")
    is_regate = Column(Boolean, nullable=False, server_default="false")
    iteration = Column(Integer, nullable=False, server_default="0")
    #: WS-D (CR-NS-036): when the pipeline ENTERED its current Manažér-wait status
    #: (``awaiting_manazer`` / ``blocked``). Maintained by the ``status`` ``set`` event listener
    #: below — set on entry, preserved across wait→wait, cleared on leaving. Powers the future
    #: metrics page's Manažér-wait time (now − ``awaiting_director_since``). Nullable; NULL whenever
    #: the pipeline isn't waiting on the Manažér. (Column name kept as ``awaiting_director_since`` —
    #: CR-V2-004 renamed the operator label + status VALUE, not the live column, to avoid needless DDL churn.)
    awaiting_director_since = Column(TIMESTAMP(timezone=True), nullable=True)
    #: DEV-152: when this build last reminded the Manažér on Telegram that it waits for him — kept here, so a
    #: restart of the cockpit never sends one twice in an interval (:mod:`backend.services.build_reminders`).
    last_reminder_at = Column(TIMESTAMP(timezone=True), nullable=True)
    #: E5 (CR-NS-043): accumulated total Manažér-wait time for this version (seconds). The status
    #: listener folds each finished wait interval (now − awaiting_director_since) in here on EXIT, so
    #: the metrics page has the lifetime total; a live open wait is added on top at read time. Starts
    #: fresh — versions finished before this column show 0 (no backfill, documented). (Column name kept
    #: as ``total_director_wait_seconds`` — operator/status relabel only, no column rename DDL; CR-V2-004.)
    total_director_wait_seconds = Column(Float, nullable=False, server_default="0")
    #: R1 dispatch resilience (v0.7.0, D1/D2). Repo HEAD captured at the START of a dispatch
    #: (``_begin_dispatch``), FROZEN across that dispatch's parse-retries (Seam #4) and reset to NULL on
    #: settle (the ``status`` set listener below + the ``pipeline_runner._run`` backstop). On an agent
    #: envelope-loss (timeout/crash) the engine audits ``dispatch_baseline_sha..HEAD`` so committed-but-lost
    #: work is surfaced to the Director, never silently lost. Distinct from the per-task ``Task.baseline_sha``
    #: (verify anchor) — a turn-start snapshot, not a verify anchor (Seam #7). Nullable; NULL when idle.
    dispatch_baseline_sha = Column(String(40), nullable=True)
    #: R1 durable single-flight (D2, CR-NS-027 hardening): True while a dispatch is in flight for this
    #: version. Enforced at the DB level so it survives a backend restart, complementing — not replacing —
    #: the in-memory ``pipeline_runner._ACTIVE_DISPATCH`` guard. Set by ``_begin_dispatch``; cleared on every
    #: settle (the ``status`` listener below) + the ``_run`` backstop + startup orphan recovery.
    dispatch_in_flight = Column(Boolean, nullable=False, server_default="false")
    #: R4 operator legibility (v0.7.0, D1): WHY the pipeline is ``blocked`` — one of ``BLOCK_REASON_VALUES``
    #: (agent_question / agent_error / system_error / parse_exhaustion), SET deterministically at each block
    #: site in the orchestrator and CLEARED to NULL by the ``status`` set-listener the moment the state leaves
    #: ``blocked`` (never stale). Authoritative replacement for the FE ``isErrorBlock`` heuristic — the banner
    #: + action-bar derive question-vs-error from this, falling back to the heuristic only for NULL (legacy)
    #: rows. Nullable; NULL whenever ``status != 'blocked'``.
    block_reason = Column(String(20), nullable=True)
    #: ICCINT-126 — PREČO je stavba pozastavená. ``paused`` znamenalo tri rôzne veci naraz a všetky
    #: vyzerali rovnako: oprava podľa pokynu Manažéra čaká na jeho potvrdenie (VÝZVA), stavba
    #: prekročila strop spracovania (PREKÁŽKA), alebo ju Manažér sám pozastavil (to VIE). Prvé si
    #: žiada rovnako nápadný pruh ako ``decision_needed``; ostatné nie. Bez tohto stĺpca sa to dá
    #: rozlíšiť len hádaním z textu ``next_action`` — a text sa preformuluje.
    #: Nullable; NULL vždy, keď ``status != 'paused'`` (rovnaká disciplína ako pri ``block_reason``) — s jednou
    #: výnimkou (ICCINT-163): ``agent_working`` + ``'manazer'`` znamená, že Manažér pauzu vyžiadal počas úlohy
    #: a slučka ju zapíše až na najbližšej hranici úlohy (:func:`orchestrator.pause_pending`).
    pause_reason = Column(String(32), nullable=True)
    #: Per-build Miera autonómie override (v2.0.0, CR-V2-008 / AUTON-6). The TOP layer of the
    #: dial resolution order (per-build → per-project → global): a non-NULL value here overrides
    #: both the per-project (``projects.miera_autonomie``) and the global default for THIS build;
    #: NULL (the default) inherits the per-project value, which itself inherits the global. One of
    #: the four presets (plna | len_na_konci | pri_klucovych_bodoch | po_kazdej_faze) — validated
    #: by the orchestrator resolver, not a DB CHECK (the dial value set lives in one place in code;
    #: an unrecognised stored value degrades to the next layer). Written on ``start`` by CR-V2-009.
    miera_autonomie = Column(String(32), nullable=True)
    #: Spine STEP 1 (the redesign's Riadiace centrum): selects the NON-PHASE conversation loop
    #: (``orchestrator.run_conversation_turn``, driven by ``pipeline_runner._run``) over the legacy 4-phase
    #: automaton (``run_dispatch``). ``'conversation'`` = the spine's live 1:1 with the Manažér; NULL (the
    #: default) = the phase automaton, so EVERY existing v2 PROD row + every new_version/fast_fix build is
    #: unaffected (ADDITIVE — migration 079, nullable, no backfill). A free column with NO CHECK constraint
    #: (the value set lives in code, mirroring ``miera_autonomie``); it does NOT touch STAGE_VALUES/
    #: ACTOR_VALUES — a conversation turn still carries the valid ``current_stage='priprava'`` +
    #: ``current_actor='ai_agent'``; the mode column, not the stage, distinguishes the loop.
    mode = Column(String(16), nullable=True)
    #: ICCINT-13: Dedo has FIXED the NEX Studio bug this build escalated, and the build is now waiting for the
    #: Manažér to start the next agent turn. Written ONLY by
    #: :func:`backend.services.dedo_unblock.unblock_framework_issue` (the host-side tool — the Manažér cannot
    #: set it: he cannot judge whether NEX Studio was really fixed, and resuming into the same broken version
    #: would just burn another round and re-block).
    #:
    #: It exists as a COLUMN because :func:`~backend.services.orchestrator.determine_available_actions` is
    #: state-only by design — the button presence must be derivable from ``pipeline_state`` alone. With the
    #: flag set the board offers exactly ONE action, ``pokracovat``, in WHICHEVER phase the escalation
    #: happened (a NEX Studio bug can strike in any of them), instead of the phase's usual menu.
    #:
    #: Cleared caller-agnostically the moment a turn actually starts (``status`` → ``agent_working``) by
    #: :func:`_clear_framework_resume_on_work` below — it is a WAITING flag, not a history record; the
    #: history lives in the ``author='dedo'`` message the unblock writes.
    resume_after_framework_fix = Column(Boolean, nullable=False, server_default="false")

    #: DEV-201 — since when the version, passed by the Auditor, waits for the CI of its last commit to finish. While
    #: set, the version is not passed (:func:`~backend.services.orchestrator._verifikacia_passed`): no Hotovo, by hand
    #: or by the fast fix's own sign-off, and no deploy. The cockpit's CI watcher settles it
    #: (:func:`~backend.services.orchestrator.settle_ci_waits`); a COLUMN, so a restart of the cockpit loses nothing
    #: and :func:`~backend.services.orchestrator.determine_available_actions` stays state-only. Cleared when a turn
    #: starts.
    ci_pending_since = Column(TIMESTAMP(timezone=True), nullable=True)

    #: DEV-204 — a restart of the cockpit cut this build off
    #: (:func:`~backend.services.orchestrator.recover_orphaned_builds_on_startup`) and it waits for the Manažér to run
    #: the interrupted phase again. A COLUMN for the same reason as
    #: ``resume_after_framework_fix``: the offered actions are state-only. Set by the recovery, cleared when a turn
    #: starts. 23.10.2026 NEX Inbox 1.10.2, cut off in Verifikácia, was told „Pokračuj“ with no way to.
    resume_after_restart = Column(Boolean, nullable=False, server_default="false")

    #: ICCINT-25 — "build the Decision Cards again", after the ONE turn that was meant to build them did not
    #: come back (the model briefly unreachable, an unparseable answer). The engine's fail-open is right, but
    #: it used to be a ONE-WAY door: a transient failure permanently downgraded the Manažér from deciding one
    #: question at a time to reading a wall of findings under two buttons.
    #:
    #: A COLUMN for the same reason as the flag above —
    #: :func:`~backend.services.orchestrator.determine_available_actions`
    #: is state-only by design. Unlike that flag this one is set TOGETHER with ``agent_working`` (it arms the
    #: very turn it describes), so a status listener would clear it before the dispatch could read it. It is
    #: consumed and cleared by :func:`~backend.services.orchestrator.run_dispatch` instead, before any routing,
    #: so it can never outlive one turn.
    retry_consultation = Column(Boolean, nullable=False, server_default="false")

    #: Manažér schválil Vizuál a dokončenie toho schválenia beží na pozadí (ICCINT-75).
    #:
    #: Skladanie dohodnutého späť do dokumentov a Auditorova previerka toho, čo pribudlo, trvajú minúty.
    #: Kým bežali vnútri kliknutia, nezapísalo sa nič a obrazovka celý čas čítala „čaká na súhlas“ —
    #: Manažér videl ticho a nevedel, či sa pracuje, alebo je rozbité. Kliknutie preto iba zapíše tento
    #: príznak a vráti sa; prácu urobí ten istý mechanizmus na pozadí ako pri každom inom ťahu.
    #:
    #: Spotrebuje sa a zmaže hneď na začiatku ťahu — rovnaký vzor ako ``retry_consultation`` (ICCINT-25),
    #: aby nemohol prežiť do ďalšieho kola.
    pending_vizual_signoff = Column(Boolean, nullable=False, server_default="false")

    #: Odkedy sa na tomto ťahu pracuje (ICCINT-75). ``NULL``, keď sa nepracuje.
    #:
    #: „Pracuje sa“ bez toho, odkedy, je polovičná odpoveď — Manažér potrebuje rozoznať ťah spustený pred
    #: pol minútou od ťahu, ktorý visí tretiu hodinu. Nastavuje sa v ``_begin_dispatch`` a zhasína spolu
    #: s ``dispatch_in_flight``, keď sa priebeh usadí.
    working_since = Column(TIMESTAMP(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("version_id", name="uq_pipeline_state_version_id"),
        CheckConstraint(
            # v2.0.0 (CR-V2-001, OQ-1): two flow_types — 'new_version' (full 4-phase) and 'fast_fix'
            # (the lighter short path). 'cr'/'bug' dropped — every change is a version or a fast-fix.
            f"flow_type IN ({_sql_in_list(FLOW_TYPE_VALUES)})",
            name="ck_pipeline_state_flow_type",
        ),
        CheckConstraint(
            f"current_stage IN ({_sql_in_list(STAGE_VALUES)})",
            name="ck_pipeline_state_current_stage",
        ),
        CheckConstraint(
            f"current_actor IN ({_sql_in_list(ACTOR_VALUES)})",
            name="ck_pipeline_state_current_actor",
        ),
        CheckConstraint(
            f"status IN ({_sql_in_list(STATUS_VALUES)})",
            name="ck_pipeline_state_status",
        ),
        CheckConstraint(
            # Nullable enum (R4, D1): NULL is valid (not blocked); a non-NULL value must be in the canonical
            # tuple. Single source via ``_sql_in_list`` (R2 pattern) so the DB CHECK + the Pydantic Literal
            # never drift. (``X IN (...)`` already passes for NULL — the explicit ``IS NULL OR`` documents intent.)
            f"block_reason IS NULL OR block_reason IN ({_sql_in_list(BLOCK_REASON_VALUES)})",
            name="ck_pipeline_state_block_reason",
        ),
    )


def waits_on_checks(state: PipelineState) -> bool:
    """DEV-663 — the version waits for its checks on GitHub (after Programovanie or Verifikácia): nobody's turn.

    The cockpit goes on by itself once they finish, so the screen says that one thing and offers nothing beside it.
    Director 07.12.2026: „…ešte beží CI ale paralelne systém ponúka niečo iné.“ The status is read first, so a state
    that is not settled needs no ``ci_pending_since``."""
    return state.status == "awaiting_manazer" and state.ci_pending_since is not None


class PipelineMessage(Base, UUIDMixin):
    """Append-only typed message in a version's pipeline (F-007 §4.2).

    Append-only — no ``updated_at`` (carries ``created_at`` only).
    """

    __tablename__ = "pipeline_message"

    version_id = Column(
        UUID(as_uuid=True),
        ForeignKey("versions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    stage = Column(String(16), nullable=False)
    author = Column(String(16), nullable=False)
    recipient = Column(String(16), nullable=False)
    kind = Column(String(16), nullable=False)
    content = Column(Text, nullable=False)
    status = Column(String(16), nullable=False, server_default="pending")
    payload = Column(JSONB, nullable=True)
    created_at = Column(
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    # Monotonic insertion order (CR-NS-018). ``created_at`` uses ``func.now()``,
    # which is constant within a transaction, so same-transaction messages (a
    # worker's gate_report + the Coordinator's verify gate_report) tie on
    # ``created_at`` and order non-deterministically. ``seq`` disambiguates →
    # the board always shows the worker's report before its verification.
    seq = Column(BigInteger, Identity(), nullable=False)

    __table_args__ = (
        CheckConstraint(
            f"stage IN ({_sql_in_list(STAGE_VALUES)})",
            name="ck_pipeline_message_stage",
        ),
        CheckConstraint(
            f"author IN ({_sql_in_list(PARTICIPANT_VALUES)})",
            name="ck_pipeline_message_author",
        ),
        CheckConstraint(
            f"recipient IN ({_sql_in_list(PARTICIPANT_VALUES)})",
            name="ck_pipeline_message_recipient",
        ),
        CheckConstraint(
            f"kind IN ({_sql_in_list(MESSAGE_KIND_VALUES)})",
            name="ck_pipeline_message_kind",
        ),
        CheckConstraint(
            f"status IN ({_sql_in_list(MESSAGE_STATUS_VALUES)})",
            name="ck_pipeline_message_status",
        ),
        Index("ix_pipeline_message_version_created", "version_id", "created_at"),
        Index("ix_pipeline_message_version_seq", "version_id", "seq"),
    )


#: Statuses in which the pipeline is waiting on a Manažér decision (WS-D, CR-NS-036). CR-V2-004
#: renamed the operator status VALUE ``awaiting_director`` → ``awaiting_manazer``; the frozenset
#: membership is updated in lock-step so the 3 status listeners below keep firing on the renamed
#: value (a value rename WITHOUT this update would silently stop them). R-LISTENERS re-wire COMPLETE
#: (CR-V2-009): the 4-phase engine (``orchestrator.run_dispatch`` / ``apply_action``) now WRITES the
#: renamed ``awaiting_manazer`` value, so all three sync, lock-free listeners — the Manažér-wait timer
#: (:func:`_stamp_awaiting_director_since`), the single-flight clear (:func:`_clear_dispatch_on_settle`)
#: and the block_reason clear (:func:`_clear_block_reason_on_unblock`) — fire on the new value. The
#: listener BODIES key only on this frozenset + the UNCHANGED literals (``agent_working`` / ``blocked``),
#: so no body edit was needed; the sync iteration / lock-free invariant is preserved (no async refactor).
_DIRECTOR_WAIT_STATUSES = frozenset({"awaiting_manazer", "blocked"})


@event.listens_for(PipelineState.status, "set")
def _stamp_awaiting_director_since(target, value, oldvalue, initiator):
    """Maintain :attr:`PipelineState.awaiting_director_since` on every ``status`` change (WS-D).

    * ENTER a Manažér-wait status from a non-wait status → stamp ``now``.
    * wait → wait (e.g. ``blocked`` → ``awaiting_manazer``) → keep the original clock (don't reset).
    * LEAVE to any non-wait status → clear (``None``).

    All status writes go through this ORM attribute (no bulk ``UPDATE`` bypasses it), so this is the
    single, caller-agnostic source of truth — no need to touch the ~18 transition sites individually.
    ``oldvalue`` may be SQLAlchemy's ``NO_VALUE`` sentinel for a never-loaded attribute; ``not in``
    then treats it as a non-wait prior, which yields the correct stamp-on-entry behaviour.
    """
    if value == oldvalue:
        return
    if value in _DIRECTOR_WAIT_STATUSES:
        if oldvalue not in _DIRECTOR_WAIT_STATUSES:
            target.awaiting_director_since = datetime.now(timezone.utc)
    else:
        # LEAVE a wait status → fold the finished interval into the accumulated total (E5, CR-NS-043),
        # then clear. Only when we were actually waiting (awaiting_director_since set) — a non-wait→
        # non-wait set or an initial stamp has it None and contributes nothing.
        if target.awaiting_director_since is not None:
            elapsed = (datetime.now(timezone.utc) - target.awaiting_director_since).total_seconds()
            target.total_director_wait_seconds = (target.total_director_wait_seconds or 0.0) + elapsed
        target.awaiting_director_since = None


@event.listens_for(PipelineState.status, "set")
def _clear_dispatch_on_settle(target, value, oldvalue, initiator):
    """Clear the durable single-flight flag + dispatch baseline the moment the pipeline SETTLES (R1, D2).

    A dispatch is in flight only while ``status == 'agent_working'``. Any settle (``awaiting_manazer`` /
    ``blocked`` / ``paused`` / ``done``) means the dispatch has ended → drop ``dispatch_in_flight`` and reset
    ``dispatch_baseline_sha`` to NULL. This is the DRY "settle paths" clear the design calls for: every status
    write goes through this ORM attribute, so the ~18 transition sites need no individual touch, and a fresh
    dispatch re-captures the baseline from a clean NULL. ``pipeline_runner._run`` keeps a backstop clear for a
    settle that never goes through an ORM status set. A re-entry that keeps ``agent_working`` (the fast_fix
    one-touch chain) is NOT a settle, so the flag + baseline survive the chain (Seam #4). The lost-work audit
    reads the baseline BEFORE the settling status write, so the value is captured before this clears it."""
    if value == oldvalue or value == "agent_working":
        return
    target.dispatch_in_flight = False
    target.dispatch_baseline_sha = None
    target.working_since = None  # ICCINT-75: „pracuje sa od…“ nesmie prežiť usadenie


@event.listens_for(PipelineState.status, "set")
def _clear_block_reason_on_unblock(target, value, oldvalue, initiator):
    """Clear :attr:`PipelineState.block_reason` the moment the status LEAVES ``blocked`` (R4, D1).

    ``block_reason`` is meaningful only while ``status == 'blocked'``. Every block site sets it explicitly
    alongside ``status = 'blocked'``; entering ``blocked`` (``value == 'blocked'``) is a no-op here so the
    site's set survives regardless of write order, and any transition AWAY from ``blocked`` (settle /
    re-dispatch / done) drops it to NULL so it can never be stale. All status writes go through this ORM
    attribute (no bulk UPDATE bypass), so the ~18 transition sites need no individual touch — mirrors
    :func:`_clear_dispatch_on_settle`. A ``blocked`` → ``blocked`` re-block (``value == oldvalue``) is a
    no-op too; that site overwrites ``block_reason`` with the fresh reason itself."""
    if value == oldvalue or value == "blocked":
        return
    target.block_reason = None


@event.listens_for(PipelineState.status, "set")
def _clear_pause_reason_on_resume(target, value, oldvalue, initiator):
    """Clear :attr:`PipelineState.pause_reason` the moment the status LEAVES ``paused`` (ICCINT-126).

    Tá istá disciplína ako pri ``block_reason`` a z toho istého dôvodu: zastaraný dôvod je horší než
    žiadny — pruh „stavba čaká na tvoje potvrdenie" nad stavbou, ktorá už beží, je presne ten druh
    nepravdy, ktorý sa Manažér naučí ignorovať, a potom prehliadne aj ten pravdivý.
    """
    if value == oldvalue or value == "paused":
        return
    target.pause_reason = None


@event.listens_for(PipelineState.status, "set")
def _clear_framework_resume_on_work(target, value, oldvalue, initiator):
    """Clear :attr:`PipelineState.resume_after_framework_fix` the moment a turn STARTS (ICCINT-13).

    The flag means "Dedo fixed NEX Studio, the build is waiting for the Manažér to start the next turn" —
    so it is spent the instant anything flips the pipeline to ``agent_working``, whether that was the
    ``pokracovat`` button, a relayed chat message (``relay_manazer_message`` → ``ask``/``answer``) or any
    future path. Keyed on the status write rather than on ``_begin_dispatch`` for exactly that reason:
    a flag left set behind a turn that started some OTHER way would re-offer the resume button after that
    turn settled, telling the Manažér to restart a build that is already running. Mirrors
    :func:`_clear_block_reason_on_unblock` (same listener discipline, same no-bulk-UPDATE assumption)."""
    if value == oldvalue or value != "agent_working":
        return
    target.resume_after_framework_fix = False
    # DEV-201: a turn that starts (a fix, a re-run of Verifikácia) makes the wait for the old commit's CI moot.
    target.ci_pending_since = None
    # DEV-204: the interrupted phase is running again.
    target.resume_after_restart = False
