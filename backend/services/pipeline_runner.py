"""Background runner for asynchronous agent dispatch (CR-NS-018 fix-round).

``apply_action`` leaves the pipeline in ``agent_working`` and returns instantly;
the route then calls :func:`schedule_dispatch`, which runs the agent turn as a
tracked background task (single backend process) against a **fresh** session,
then broadcasts the settled state + new messages over the cockpit WS. Keeping
the agent run out of the request is the whole point — real stages take minutes
to tens of minutes (F-007 §9).

The orchestrator engine stays WS-free: broadcasting lives here (and in the
route), never in :mod:`backend.services.orchestrator`.
"""

from __future__ import annotations

import asyncio
import logging
import uuid

from sqlalchemy import select

from backend.config.settings import settings
from backend.db.models.foundation import User
from backend.db.models.pipeline import PipelineMessage, PipelineState
from backend.db.models.projects import Project
from backend.db.models.versions import Version
from backend.db.session import SessionLocal
from backend.schemas.pipeline import PipelineMessageRead
from backend.services import action_labels, agreement, notify, orchestrator, turn_survival
from backend.services.pipeline_activity import RESULT, HelperTracker, activity_line, turn_line
from backend.services.pipeline_ws import registry
from backend.services.poradca import readiness

logger = logging.getLogger(__name__)

# Settled states that warrant a system → Manažér notification (F-007 §9; CR-V2-009 status rename;
# CR-V2-017 COMMS-5). Never agent_working. The 4-phase model has three notify-worthy settles, mapping to
# the design §5.3 "away / escalation / done" notification events:
#   * ``awaiting_manazer`` — a dial-governed schvaľovací bod or the Špecifikácia approval needs the Manažér
#     (the "you're up" away nudge — the original F-007 §9 case).
#   * ``blocked``          — an agent question / error / Auditor-loop ESCALATION needs the Manažér.
#   * ``done``             — the build reached Hotovo (verified). Added in CR-V2-017 so an autonomously
#     completed build (dial=plná, no human stops) still pings an away Manažér that it is DONE — otherwise a
#     hands-off build would finish silently. (Deploy stays a separate per-customer action, D6.)
#   * ``paused``           — the spine's token-stop poistka paused the build past the token cap (STEP 1,
#     REDESIGN §9). Only the AUTOMATIC token-stop pause nudges — a Manažér's OWN ``pause`` click must not
#     ping them about their own action, so ``_maybe_notify`` further gates ``paused`` on
#     :func:`_is_token_stop_pause` (the last message being the ``token_stop`` notification).
_NOTIFY_STATUSES = ("awaiting_manazer", "blocked", "done", "paused")

# Strong refs to in-flight tasks so the event loop doesn't GC them mid-run
# (mirrors the idle/retention tasks in ``main.py``). Discarded on completion.
_BG_TASKS: set[asyncio.Task] = set()

# Backstop on the per-task relay drain (CR-V2-015): how many queued Manažér relay messages a single
# settled dispatch will drain as follow-up turns before returning (each drained relay still runs serially —
# this only bounds a pathological flood so the single-flight task always returns).
_MAX_RELAY_DRAIN = 20

# At most one in-flight dispatch per version (CR-NS-027). The event loop is single-threaded, so the
# check-and-set in ``schedule_dispatch`` is race-free. This is the concurrency fix for the incident:
# an action that left ``agent_working`` (the no-op pause) re-dispatched while a build loop was already
# running, spawning a SECOND loop — two tasks then built concurrently on the same baseline and their
# ``baseline..HEAD`` audit diffs overlapped. The guard skips the duplicate; the entry is popped when
# the task completes.
_ACTIVE_DISPATCH: dict[uuid.UUID, asyncio.Task] = {}

#: ICCINT-163: how long a Manažér action waits for a dispatch that is only finishing up (status already
#: written; the task still broadcasting, notifying, cleaning up) before it is refused as "agent still works".
SETTLE_GRACE_SECONDS = 5.0


async def idle_within(version_id: uuid.UUID, timeout: float) -> bool:
    """``True`` when no dispatch for ``version_id`` runs in this process — now, or after waiting ``timeout``.

    The in-memory registry is what :func:`schedule_dispatch` consults before it SKIPS a dispatch, so it is the
    authority on whether an action's dispatch can start at all. The durable ``dispatch_in_flight`` flag is
    the restart-proof guard; this one cannot drift from the runner it describes (ICCINT-163)."""
    active = _ACTIVE_DISPATCH.get(version_id)
    if active is None or active.done():
        return True
    await asyncio.wait({active}, timeout=timeout)
    return active.done()


def schedule_dispatch(version_id: uuid.UUID, directive: str | None = None) -> None:
    """Fire-and-forget the agent run for ``version_id`` as a tracked task.

    ``directive`` (CR-NS-018) carries the Manažér's framed ``uprav``/``ask``/
    ``answer`` message through to :func:`orchestrator.run_dispatch` so the
    re-dispatched agent acts on it instead of re-running the generic phase
    directive blind. The value is captured in-memory at schedule time (same
    process/event loop) — no DB round-trip needed.

    (The v1 ``gate_e_dispatch`` sub-flow selector param was removed in CR-V2-017 — the 4-phase model has
    no Gate E; the Auditor's upfront review after Návrh replaces it.)

    Single-flight per version (CR-NS-027): if a dispatch for ``version_id`` is already
    in-flight, skip this one (log + return) rather than starting a second concurrent loop.
    """
    active = _ACTIVE_DISPATCH.get(version_id)
    if active is not None and not active.done():
        logger.warning(
            "schedule_dispatch: a dispatch for version %s is already in-flight — skipping duplicate", version_id
        )
        return
    task = asyncio.create_task(_run(version_id, directive))
    _ACTIVE_DISPATCH[version_id] = task
    _BG_TASKS.add(task)
    task.add_done_callback(_BG_TASKS.discard)

    def _clear_active(t: asyncio.Task) -> None:
        if _ACTIVE_DISPATCH.get(version_id) is t:
            del _ACTIVE_DISPATCH[version_id]

    task.add_done_callback(_clear_active)


def hold(version_id: uuid.UUID, task: asyncio.Task) -> None:
    """DEV-577 — the build counts as busy while ``task`` runs: a turn that outlived an update of NEX Studio Visual is
    still working on its session, so no second dispatch may start there and no action may arm one."""
    _ACTIVE_DISPATCH[version_id] = task

    def _clear(t: asyncio.Task) -> None:
        if _ACTIVE_DISPATCH.get(version_id) is t:
            del _ACTIVE_DISPATCH[version_id]

    task.add_done_callback(_clear)


def activity_feed(version_id: uuid.UUID, stage: str, actor: str):
    """DEV-577 — the live activity of a turn that outlived an update: the same frames as a dispatch's own."""
    return _activity_callback(version_id, stage, actor)


async def _broadcast_state(db, version_id: uuid.UUID, state: PipelineState) -> None:
    # DEV-376: the state goes out with its sentence's buttons named as the screen draws them.
    await registry.broadcast(
        version_id,
        {"type": "state_changed", "state": action_labels.read_state(db, state).model_dump(mode="json")},
    )


async def _broadcast_message(version_id: uuid.UUID, msg: PipelineMessage) -> None:
    await registry.broadcast(
        version_id,
        {"type": "message_added", "message": PipelineMessageRead.model_validate(msg).model_dump(mode="json")},
    )


async def settle_ci_waits(db) -> None:
    """DEV-201 — settle the versions that wait for the CI of their last commit, then show it and go on.

    Called by the cockpit's CI watcher loop every minute. What :func:`orchestrator.settle_ci_waits` wrote is committed
    first, then sent to the open screens (the state, every new message); a version the red CI sent back to work (a fast
    fix's own fix loop) gets its turn scheduled, as a Manažér's action would. DEV-570: a green CI after Programovanie
    is the agreement's step to Verifikácia (:func:`agreement.step_to_verification`)."""
    written: list[PipelineMessage] = []

    async def _keep(msg: PipelineMessage) -> None:
        written.append(msg)

    settled = await orchestrator.settle_ci_waits(db, on_message=_keep)
    if not settled:
        return
    db.commit()
    for msg in written:
        await _broadcast_message(msg.version_id, msg)
    from backend.services import agreement

    for state in settled:
        await _broadcast_state(db, state.version_id, state)
        if state.status == "agent_working":
            schedule_dispatch(state.version_id)
        elif not await agreement.step_to_verification(db, state.version_id) and not await agreement.fix_red_ci(
            db, state.version_id
        ):
            # DEV-570: a green CI after Programovanie — with the agreement the cockpit steps to Verifikácia itself.
            # DEV-939: a red one goes back to the Staviteľ by itself, at most the agreement's rounds in a row.
            # DEV-682: otherwise the step is the Manažér's now — the checks ended, so now he hears it (the stop that
            # began the wait did not tell him: :func:`waits_on_others`).
            db.refresh(state)
            await _maybe_notify(db, state.version_id, state)


async def settle_project_waits(db) -> None:
    """DEV-571 — the builds that wait on another project of the cockpit, once a minute: a build whose ticket's version
    of that project is done is told so and, with the agreement, goes on by itself (as a press of „Pokračovať“ — the
    Staviteľ gets it as the answer to his question). A build that could not go on gets the button and the reason."""
    from backend.services import agreement, pipeline_publish, project_wait

    delivered = project_wait.settle(db)
    db.commit()
    for item in delivered:
        db.refresh(item.message)
        await _broadcast_message(item.version_id, item.message)
        state = db.execute(select(PipelineState).where(PipelineState.version_id == item.version_id)).scalar_one()
        await _broadcast_state(db, item.version_id, state)
        if not item.by_itself:
            continue
        try:
            await pipeline_publish.apply_and_publish(
                db, item.version_id, "pokracovat", {"via": agreement.VIA, "by": agreement.BY_COCKPIT}
            )
        except Exception as exc:  # the build stays delivered — the Manažér's „Pokračovať“, with the reason
            logger.exception("version %s: the build did not go on after the other project delivered", item.version_id)
            db.rollback()
            before = pipeline_publish.message_ids(db, item.version_id)
            project_wait.refused_to_go_on(db, item.version_id, str(exc)[:160] or type(exc).__name__)
            db.commit()
            await project_wait.announce(item.version_id, before)


def _message_callback(db, version_id: uuid.UUID):
    """Build the incremental-broadcast hook (CR-NS-018): commit + broadcast one message
    the moment it's recorded, so bubbles appear as each agent finishes — not batched at
    round end. Commit (durability boundary) THEN broadcast; refresh first so the
    DB-generated ``seq`` / ``created_at`` are populated on the instance."""

    async def _cb(msg: PipelineMessage) -> None:
        db.commit()
        db.refresh(msg)
        await _broadcast_message(version_id, msg)

    return _cb


def _activity_callback(version_id: uuid.UUID, stage: str, fallback_actor: str):
    """Build the streaming callback that broadcasts ``agent_activity`` + ``helpers`` frames.

    The frame ``actor`` is the **real** invoked role (``evt["_role"]`` tagged by
    :func:`orchestrator.invoke_agent`), so the rail shows the live AI Agent / Auditor;
    falls back to the nominal phase actor. A one-shot ``active_role`` event (no tool
    line) still emits a frame so a tool-less turn steps the rail.

    CR-V2-018 Helpers feed: a per-dispatch :class:`HelperTracker` watches the same
    stream-json for ephemeral helper (sub-agent / ``Task``) spawn+finish and broadcasts
    a ``helpers`` frame whenever the active set changes (``count == 0`` → panel hides).
    The Auditor is **excluded from helpers** (independence): the tracker is only fed
    events whose real role is the AI Agent, so the Auditor can never register a helper
    even if a future Auditor charter were to spawn a sub-agent."""

    helpers = HelperTracker()

    purpose: dict[str, str] = {}

    async def _cb(evt: dict) -> None:
        role = (evt.get("_role") if isinstance(evt, dict) else None) or fallback_actor
        # Auditor exclusion (independence): only the AI Agent's events feed the helper tracker.
        if role == orchestrator.AI_AGENT_ROLE:
            feed = helpers.observe(evt)
            if feed is not None:
                await registry.broadcast(
                    version_id,
                    {
                        "type": "helpers",
                        "stage": stage,
                        "count": feed.count,
                        "line": feed.line,
                        "helpers": list(feed.descriptions),
                    },
                )
        if isinstance(evt, dict) and evt.get("type") == "active_role":
            # DEV-692: what the turn does — the engine says it („plánuje úlohy funkcie …“), else its role and phase.
            line, kind = str(evt.get("line") or "") or turn_line(role, stage), "status"
            purpose["turn"] = line
        elif isinstance(evt, dict) and evt.get("type") == orchestrator.COCKPIT_STEP:
            # DEV-551: a step of the cockpit's own work (the start check) — said as the cockpit's, not an agent's.
            line, kind = str(evt.get("line") or ""), "cockpit"
        else:
            line, kind = activity_line(evt)
            # DEV-692: a hand-in whose content says nothing known names the turn it ends.
            if line == RESULT and purpose.get("turn"):
                line = f"{RESULT} — {purpose['turn']}"
        if not line:
            return
        await registry.broadcast(
            version_id,
            {"type": "agent_activity", "stage": stage, "actor": role, "kind": kind, "line": line},
        )

    return _cb


async def run_one_turn(
    db,
    version_id: uuid.UUID,
    on_event=None,
    directive: str | None = None,
    on_message=None,
    *,
    state: PipelineState | None = None,
) -> PipelineState | None:
    """Run ONE engine turn through the runner that owns this build's state; return the settled state.

    THE single source of truth for "which turn runner does this state use" — extracted out of :func:`_run`
    so that tests exercising a press end-to-end route the way production routes instead of calling one
    runner directly and hoping it is the right one. That gap is not hypothetical: an ICCINT-13 test asserted
    delivery by calling ``run_conversation_turn`` — the correct runner for Príprava and for nothing else —
    and so never touched the Vizuál path, where the press reached no agent at all (audit, 2026-08-22).

    ``state`` may be passed by a caller that already loaded it (``_run`` needs it for the activity
    callback); otherwise it is read here.
    """
    if state is None:
        state = db.execute(select(PipelineState).where(PipelineState.version_id == version_id)).scalar_one_or_none()
    # Spine STEP 1: a ``mode='conversation'`` build runs the non-phase conversation loop
    # (``run_conversation_turn``) instead of the 4-phase automaton (``run_dispatch``) — NULL mode = the phase
    # automaton, UNCHANGED. STEP 4 (step4-programovanie-design.md MD-A): a conversation build that is
    # MID-BUILD (``current_stage == 'programovanie'``, set by ``spustit_stavbu``) routes through
    # ``run_dispatch`` → ``_run_build_round`` (the EXISTING self-checking loop, reused VERBATIM — routed by
    # STAGE); the completion tail (MD-B) returns the stage to ``priprava``, so subsequent turns route back to
    # the conversation loop. CR-1 (nex-studio-visual): a conversation build at ``current_stage == 'vizual'``
    # (set by ``spustit_vizual``) ALSO routes through ``run_dispatch`` → ``_run_vizual_round`` — a fresh entry
    # (directive None) spins up the live preview; a ``directive`` threads a change-request into the SAME round
    # (the "type a request → AI edits the live FE" HMR loop, spec §1) — and, ICCINT-13, that is also how a
    # resume after a framework fix reaches the agent instead of re-showing the preview.
    if state is not None and state.mode == "conversation" and state.current_stage not in ("programovanie", "vizual"):
        return await orchestrator.run_conversation_turn(db, version_id, on_event, directive, on_message=on_message)
    return await orchestrator.run_dispatch(db, version_id, on_event, directive, on_message=on_message)


async def _run(version_id: uuid.UUID, directive: str | None = None) -> None:
    """Run one agent dispatch and broadcast the result. Owns its own session."""
    db = SessionLocal()
    try:
        pre = db.execute(select(PipelineState).where(PipelineState.version_id == version_id)).scalar_one_or_none()
        on_event = _activity_callback(version_id, pre.current_stage, pre.current_actor) if pre else None
        # Incremental broadcast (CR-NS-018): each dispatch message is committed + streamed
        # via on_message the moment it's recorded — so the end batch is gone.
        on_message = _message_callback(db, version_id)
        try:
            # WHICH runner this build's turn belongs to — and why — is :func:`run_one_turn` above (one
            # source of truth, so a test can take the SAME road a press takes). What matters HERE is what
            # comes back: the conversation loop ALWAYS settles (awaiting_manazer / blocked), so there is no
            # auto-chain to run (``chain_limit`` below stays 0 by the ``agent_working`` guard); the
            # relay-drain loop is KEPT for both — it is the "message-lands-after-the-turn" rhythm, and
            # ``drain_relay_turn`` is itself mode-aware.
            state = await run_one_turn(db, version_id, on_event, directive, on_message, state=pre)
            db.commit()
            # Engine auto-chain (CR-NS-097; v2 4-phase CR-V2-009): run_dispatch returns status=agent_working
            # ONLY when it DELIBERATELY auto-advanced the phase and wants the next phase run in THIS same
            # single-flight task — no Manažér gate between them. In the 4-phase model the chain advances
            # monotonically across STAGE_ORDER (Príprava → Návrh → Programovanie → Verifikácia) under the
            # Miera autonómie dial, plus the Auditor's bounded fix↔re-verify self-loop (Verifikácia FAIL →
            # Programovanie → Verifikácia), implemented in CR-V2-014. The Gate-E self-loop is GONE.
            # Continue dispatching with a phase-correct activity callback, broadcasting each intermediate
            # state so the board steps through the auto-advanced phases live, until it settles. Bounded as a
            # backstop by orchestrator.auto_chain_limit = len(STAGE_ORDER) + 2 * AUDITOR_LOOP_MAX (the FINAL
            # 4-phase bound — R-AUTOCHAIN finalized in CR-V2-014, so a legit 5-round Auditor loop never trips
            # it). Every real path settles (status != agent_working) well before the bound — it only stops a
            # runaway.
            guard = 0
            # Compute the backstop ONLY when we're actually about to auto-chain — avoids the read on a plain
            # settle and the version-vanished (state is None) edge.
            chain_limit = (
                orchestrator.auto_chain_limit(db, version_id)
                if state is not None and state.status == "agent_working"
                else 0
            )
            while state is not None and state.status == "agent_working" and guard < chain_limit:
                guard += 1
                await _broadcast_state(db, version_id, state)
                on_event = _activity_callback(version_id, state.current_stage, state.current_actor)
                state = await orchestrator.run_dispatch(db, version_id, on_event, on_message=on_message)
                db.commit()
            # Relay drain (CR-V2-015 / SPIKE-IO point (1)): a Manažér message typed into the read-only AI
            # Agent tab WHILE a turn was in flight was ENQUEUED (never a concurrent writer). Now that the
            # dispatch (incl. its auto-chain) has settled, drain queued relay(s) as the next turn(s) IN THIS
            # SAME single-flight task — so a relayed turn and the autonomous turn never invoke
            # ``invoke_claude`` concurrently on the session UUID. Bounded by the same backstop as the
            # auto-chain (each drained relay may itself auto-chain). Broadcast each settled state live.
            relay_guard = 0
            while state is not None and orchestrator.has_pending_relay(version_id) and relay_guard < _MAX_RELAY_DRAIN:
                relay_guard += 1
                await _broadcast_state(db, version_id, state)
                on_event = _activity_callback(version_id, state.current_stage, state.current_actor)
                state = await orchestrator.drain_relay_turn(db, version_id, on_event, on_message)
                db.commit()
                # A drained relay may have left the build auto-advancing — let it settle before the next drain.
                inner_guard = 0
                chain_limit = (
                    orchestrator.auto_chain_limit(db, version_id)
                    if state is not None and state.status == "agent_working"
                    else 0
                )
                while state is not None and state.status == "agent_working" and inner_guard < chain_limit:
                    inner_guard += 1
                    await _broadcast_state(db, version_id, state)
                    on_event = _activity_callback(version_id, state.current_stage, state.current_actor)
                    state = await orchestrator.run_dispatch(db, version_id, on_event, on_message=on_message)
                    db.commit()
        except Exception as exc:  # noqa: BLE001 — unexpected; degrade to blocked, don't hang UI.
            logger.exception("run_dispatch failed for version %s", version_id)
            db.rollback()
            # Per-message commits before the crash stay durable (incremental persistence);
            # roll back only the uncommitted tail, then always-settle to blocked.
            state, blocked_msg = _mark_blocked(db, version_id, reason=str(exc))
            db.commit()
            if blocked_msg is not None:  # crash-path message broadcast once, AFTER commit
                db.refresh(blocked_msg)  # populate DB-generated seq/created_at before serialise
                await _broadcast_message(version_id, blocked_msg)

        if state is None:
            return
        # DEV-540: the build stopped on cards, a question, the Špecifikácia or the plan, and the project's account has
        # the agreement — Poradca gets it now, in the background; its trouble never touches the build (the Manažér
        # decides as before). DEV-640: BEFORE the screens hear the stop — its round already stands when they read the
        # board, so no „Schváliť“ shows up for the seconds before Poradca starts (an action in them meets the runner
        # still at work, ICCINT-163).
        # DEV-834: whether Poradca can run waits for dockerd — asked in a thread, and only for an account with the
        # agreement; the session stays on the loop.
        try:
            poradca_problems = await readiness.problems_off_the_loop() if agreement.wanted(db, version_id) else []
            agreement.start_if_wanted(db, version_id, poradca_problems=poradca_problems)
        except Exception:  # noqa: BLE001
            db.rollback()
            logger.exception("version %s: the agreement could not hand the stop to Poradca", version_id)
        db.refresh(state)
        await _broadcast_state(db, version_id, state)
        await _maybe_notify(db, version_id, state)
    finally:
        try:
            _clear_dispatch_flags(db, version_id)
        except Exception:  # noqa: BLE001 — cleanup must never mask the dispatch outcome
            logger.exception("dispatch-flag cleanup failed for version %s", version_id)
        finally:
            db.close()


def _clear_dispatch_flags(db, version_id: uuid.UUID) -> None:
    """R1-b backstop: clear the durable single-flight flag + reset the dispatch baseline on settle.

    The :class:`PipelineState.status` set listener already clears both on every ORM settle (the DRY path);
    this runner-level backstop covers a dispatch that ended WITHOUT a clean ORM status transition (e.g. the
    fast_fix auto-chain exhausting its guard while still ``agent_working``). No-op — and **no commit** — when
    neither is set, so the commit cadence is unchanged for flows that never armed them. Guarded against a
    missing :class:`PipelineState` row (version deleted mid-flight — Seam #3).

    ICCINT-163: a dispatch that ends still ``agent_working`` while the Manažér's pause is pending never reached
    the boundary that would land it — so it lands here, or the board would say "Pozastavujem…" over a build
    nothing is running for."""
    if turn_survival.detaching():
        # DEV-614: the update lets the turn go on (DEV-577) — its dispatch has not ended, and the next backend reads
        # the baseline to say what the turn committed. Erased here, it said „žiadna zmena nezistená“ over commits.
        return
    state = db.execute(select(PipelineState).where(PipelineState.version_id == version_id)).scalar_one_or_none()
    if state is None or (not state.dispatch_in_flight and not state.dispatch_baseline_sha):
        return
    if orchestrator.pause_pending(state):
        state.status = "paused"
        state.next_action = orchestrator.PAUSED_BY_MANAZER_NEXT_ACTION
    state.dispatch_in_flight = False
    state.dispatch_baseline_sha = None
    db.commit()


def _owner_chat_id(db, version_id: uuid.UUID) -> str | None:
    """Telegram chat_id of the version's project owner, or ``None``."""
    return db.execute(
        select(User.telegram_chat_id)
        .join(Project, Project.owner_id == User.id)
        .join(Version, Version.project_id == Project.id)
        .where(Version.id == version_id)
    ).scalar_one_or_none()


def _notify_chat_ids(db, version_id: uuid.UUID) -> list[str]:
    """Distinct Telegram recipients for the out-of-band nudge (Class J fix, CR-NS-074).

    Primary = the Director(s) who toggled **away** on an open board for this version (the registry
    knows their ``user_id``) → ping their OWN ``telegram_chat_id``. That is the whole point of the
    "Preč" toggle: get pinged when you stepped away, regardless of whether you own the project.
    Fallback = the project owner's chat_id (the original F-007 §9 recipient) for the fully-absent
    case — nobody has the board open at all.
    """
    away_ids = registry.away_director_ids(version_id)
    if away_ids:
        rows = db.execute(select(User.telegram_chat_id).where(User.id.in_(away_ids))).scalars().all()
        seen: set[str] = set()
        chat_ids: list[str] = []
        for chat in rows:
            if chat and chat not in seen:
                seen.add(chat)
                chat_ids.append(chat)
        if chat_ids:
            return chat_ids
    owner = _owner_chat_id(db, version_id)
    return [owner] if owner else []


def _is_token_stop_pause(db, version_id: uuid.UUID) -> bool:
    """True iff the version's MOST RECENT message is the automatic token-stop notification (spine STEP 1).

    Distinguishes the token-stop poistka pause (``_run_build_round`` wrote a ``system→manazer``
    notification with ``payload.token_stop=True`` immediately before settling ``paused``) from a Manažér's
    OWN ``pause`` click (which records NO message — ``apply_action`` just sets ``status='paused'``). Keying
    on the LATEST message means a token-stop → resume → later manual pause correctly reads as NOT a
    token-stop (the latest message is then the resumed work, not the stale token_stop note), so only the
    genuine automatic pause nudges an away Manažér. The append-only log IS the source of truth — no state
    flag to keep in sync."""
    msg = db.execute(
        select(PipelineMessage)
        .where(PipelineMessage.version_id == version_id)
        .order_by(PipelineMessage.seq.desc())
        .limit(1)
    ).scalar_one_or_none()
    return bool(msg is not None and msg.author == "system" and (msg.payload or {}).get("token_stop") is True)


#: Appended to a nudge when the deployment has no public URL configured. The nudge exists to bring an AWAY
#: Manažér back into the cockpit; with ``app_public_url`` empty the link was silently dropped and they got a
#: ping with no way in — and nothing anywhere said why. Naming the missing setting in the message reaches
#: exactly the person who can fix it (they are the one holding the phone), and ``GET /health`` carries
#: ``app_public_url_configured`` for the operator side.
_NO_LINK_NOTE = "\n(odkaz do NEX Studio Visual chýba — na serveri nie je nastavené APP_PUBLIC_URL)"

#: Log the missing-URL warning ONCE per process, not once per nudge — the condition is static config.
_no_link_warning_logged = False


def _cockpit_link() -> str:
    """The ``/riadiace-centrum`` deep link for a Telegram nudge, or an explicit note that it is unconfigured.

    Returns the trailing line appended to every nudge body (leading newline included, empty never)."""
    global _no_link_warning_logged

    base = settings.app_public_url.strip()
    if base:
        return f"\n{base.rstrip('/')}/riadiace-centrum"
    if not _no_link_warning_logged:
        logger.warning(
            "app_public_url is not configured — Telegram nudges carry NO cockpit link, so an away Manažér "
            "has no way back into the board from the notification. Set APP_PUBLIC_URL to the deployment's "
            "public frontend URL."
        )
        _no_link_warning_logged = True
    return _NO_LINK_NOTE


def waits_on_others(db, state: PipelineState) -> bool:
    """DEV-681, DEV-682 — the stop is not the Manažér's yet, so nothing calls him to the cockpit.

    * GitHub still runs the checks of the last commit (``ci_pending_since``): the CI watcher goes on when they end
      (:func:`settle_ci_waits`) and tells him then, if the next step is his.
    * Poradca assesses the stop with the Staviteľ (:func:`agreement.assessing`): the round's end tells him when it
      leaves the stop to him (:func:`agreement.settle_in`); when they agree the build goes on without him.

    08.12.2026 eleven nudges in an hour and a half went out, six of them to a screen with nothing to press — five
    stops Poradca settled within two minutes, one end of Programovanie whose checks the cockpit waited for and then
    went on by itself. Director: „…len ak skutočne je potrebné aby som išiel k počítaču.“ — „…hlásenie potrebujem
    vtedy ak už daná úloha je hotová“."""
    if state.ci_pending_since is not None:
        return True
    from backend.services import agreement

    return agreement.assessing(db, state) is not None


async def _maybe_notify(db, version_id: uuid.UUID, state: PipelineState) -> None:
    """Presence-aware Telegram nudge (F-007 §9). Never blocks dispatch.

    Fires only when the pipeline settled to a Director-actionable state AND no
    Director is actively watching the board (E6: an "away" Director counts as not
    watching). Recipient = the away Director(s) on the board → project owner fallback
    (see :func:`_notify_chat_ids`). A stop GitHub or Poradca still works on is not his yet (:func:`waits_on_others`).
    """
    if state.status not in _NOTIFY_STATUSES:
        return
    # Spine STEP 1: a ``paused`` settle nudges ONLY for the automatic token-stop pause — a Manažér who
    # paused the build themselves just acted, so pinging them about their own pause would be spurious noise.
    if state.status == "paused" and not _is_token_stop_pause(db, version_id):
        return
    if waits_on_others(db, state):
        return
    # E6 (CR-NS-038; multi-user fix v4.0.51): ping the AWAY user(s) even if OTHER non-away directors are
    # watching — an away user explicitly asked for the nudge (a Junior who OWNS the project stepped away
    # while the admin happens to watch must still be pinged). Only the owner-FALLBACK nudge (nobody stepped
    # away) is suppressed when an active director is on the board — they will see it there. Was: any active
    # director suppressed ALL nudges, so an away Nazar never got pinged while Zoltán watched.
    away = registry.away_director_ids(version_id)
    if registry.active_director_ids(version_id) and not away:
        return
    chat_ids = _notify_chat_ids(db, version_id)
    if not chat_ids:
        logger.info("version %s: no telegram recipient — skip notify", version_id)
        return
    # Generic nudge only — NEVER embed the raw next_action (it carries machine
    # tokens like the phase id / actor). Specifics live on the board.
    proj_ver = db.execute(
        select(Project.name, Version.version_number)
        .join(Version, Version.project_id == Project.id)
        .where(Version.id == version_id)
    ).one_or_none()
    label = f"{proj_ver[0]} {proj_ver[1]}" if proj_ver else "NEX Studio Visual"
    # Spine STEP 1 (adversarial fix): deep-link straight to /riadiace-centrum (the spine page) instead of the
    # retired /vyvoj route (which now only redirects onward), so the out-of-band nudge lands the away Manažér
    # on the live conversation, not a bounce.
    link = _cockpit_link()
    # CR-V2-017 COMMS-5: a Hotovo (``done``) settle is a "build finished" notification, not a "you're up"
    # nudge — distinct copy so an away Manažér knows the autonomous build COMPLETED (vs needing an action).
    # Spine STEP 1: a ``paused`` settle is the token-stop poistka — distinct copy so an away Manažér knows
    # the build hit the token cap (and should check the token-limit state), not that it needs a review.
    if state.status == "done":
        message = f"✅ {label}: build hotová (overené) — NEX Studio Visual{link}"
    elif state.status == "paused":
        message = f"⏸️ {label}: build pozastavený — prekročený token-limit — NEX Studio Visual{link}"
    else:
        message = f"🔔 {label}: si na rade v NEX Studio Visual{link}"
    # The send is VERIFIED now (notify.send_telegram runs the script in checked mode and returns whether
    # Telegram accepted the message). Delivery is still best-effort — a nudge must never sink a settle — but
    # a nudge that reached NOBODY is stated plainly instead of being indistinguishable from a delivered one.
    delivered = 0
    for chat_id in chat_ids:
        if await notify.send_telegram(message, chat_id):
            delivered += 1
    if delivered == len(chat_ids):
        logger.info("version %s: telegram nudge delivered to %d recipient(s)", version_id, delivered)
    else:
        logger.warning(
            "version %s: telegram nudge delivered to %d of %d recipient(s) — the away Manažér may never "
            "learn the build settled to %r (see notify.ledger / GET /health)",
            version_id,
            delivered,
            len(chat_ids),
            state.status,
        )


def _mark_blocked(
    db, version_id: uuid.UUID, reason: str | None = None
) -> tuple[PipelineState | None, PipelineMessage | None]:
    """Always-settle fallback when ``run_dispatch`` raises (CR-NS-018 robustness).

    Guarantees the board never stays ``agent_working`` after a dispatch ends — on
    any uncaught failure the state settles to ``blocked`` with a clear, recoverable
    Slovak ``next_action`` and a ``system`` message carrying the reason. The handled
    cases (claude error / parse-fail / timeout) already settle inside
    ``invoke_agent``; this catches anything else. Returns ``(state, message)`` so the
    caller can broadcast the crash-path message AFTER committing it (the incremental
    hook is bypassed here — it commits, and the except path owns its own commit)."""
    state = db.execute(select(PipelineState).where(PipelineState.version_id == version_id)).scalar_one_or_none()
    if state is None:
        return None, None
    state.status = "blocked"
    # Audit P2 (2026-07-12): a crash-path settle MUST stamp its own block_reason — otherwise it INHERITS a
    # stale one (e.g. a prior 'agent_question'), and the board then renders a crashed dispatch as an
    # answerable question (offers 'answer'). A dispatch crash is a system error → recover via 'Skús znova'.
    state.block_reason = "system_error"
    # DEV-384: told in Slovak, with the button the error bar draws; the raw reason is the technical detail, not the
    # sentence (it used to read „Agent dispatch failed: <the exception> — pipeline blocked.“).
    state.next_action = f"Ťah agenta sa nečakane zrútil a stavba stojí. {orchestrator.RETRY_CLAUSE}"
    msg = PipelineMessage(
        version_id=version_id,
        stage=state.current_stage,
        author="system",
        recipient="manazer",  # CR-V2-009: Director → Manažér participant rename (matches PARTICIPANT_VALUES)
        kind="notification",
        content=action_labels.say(
            db,
            state,
            f"Ťah agenta sa nečakane zrútil a stavba sa zastavila. {orchestrator.RETRY_CLAUSE}"
            + (" Dôvod je nižšie v technickom detaile." if reason else ""),
        ),
        payload={"technical_detail": reason[:2000]} if reason else None,
    )
    db.add(msg)
    db.flush()
    return state, msg
