"""REST + WebSocket router for the Orchestration Cockpit (F-007 §6, CR-NS-018 Phase 3).

* ``GET    /pipeline/{version_id}``          → board (state + last N messages)
* ``POST   /pipeline/{version_id}/action``   → Director action → orchestrator,
  then broadcasts ``state_changed`` + ``message_added`` to live board sockets.
* ``POST   /pipeline/{version_id}/dedo-proposal/send|reject`` → ICCINT-24: the Manažér sends (through the
  ordinary action the proposal names) or declines a finding our technical team left for him.
* ``WS     /pipeline/ws/{version_id}?token`` → live board feed + §9 presence.

v4.0.35: owner-or-admin (was Director-only). Any authenticated user reaches these routes; the authz layer
(``backend.core.authz``, owner-or-admin) scopes them to the version's project OWNER or an ``ri`` — a
Junior drives their OWN project's pipeline, a Medior does not gain the ri-tier drive on projects they
don't own. The WS applies the same owner-or-admin check after ``verify_ws_token``.
"""

from __future__ import annotations

import json
import logging
import uuid
from dataclasses import asdict
from typing import Any, Callable, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect, status
from fastapi.responses import FileResponse, HTMLResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.config.settings import settings
from backend.core import authz
from backend.core.errors import ConflictError, NotFoundError
from backend.core.security import require_shu_or_above, verify_ws_token
from backend.db.models.foundation import User
from backend.db.models.pipeline import PipelineMessage, PipelineState
from backend.db.models.projects import Project
from backend.db.models.versions import Version
from backend.db.session import SessionLocal, get_db
from backend.schemas.agreement import AgreementRead, AgreementTopicRead
from backend.schemas.pipeline import (
    AgentSession,
    BoardCiGate,
    BoardTask,
    CiStatusRead,
    CockpitTicketRead,
    DedoProposalRead,
    DedoProposalRejectRequest,
    DedoProposalSendRequest,
    PipelineActionRequest,
    PipelineBoardRead,
    PipelineMessageRead,
    PipelineRelayRequest,
    PipelineRelayResponse,
    ProjectWaitRead,
    ScreenshotLimits,
    VizualPreviewRead,
)
from backend.services import action_labels as action_labels_service
from backend.services import (
    agreement,
    ci_status,
    claude_agent,
    cockpit_fault,
    conversation_images,
    orchestrator,
    pipeline_publish,
    pipeline_runner,
    plane_tickets,
    project_wait,
)
from backend.services import dedo_message as dedo_message_service
from backend.services.orchestrator import OrchestratorError
from backend.services.pipeline_ws import registry
from backend.services.plane_gateway import PlaneError
from backend.services.poradca.attachments import AttachmentRefused

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Pipeline"])

_DEFAULT_RECENT = 50


def _recent_messages(db: Session, version_id: uuid.UUID, limit: int) -> list[PipelineMessage]:
    rows = (
        db.execute(
            select(PipelineMessage)
            .where(PipelineMessage.version_id == version_id)
            .order_by(PipelineMessage.seq.desc())
            .limit(limit)
        )
        .scalars()
        .all()
    )
    return list(reversed(rows))  # display oldest→newest


def _board(db: Session, version_id: uuid.UUID, limit: int = _DEFAULT_RECENT) -> PipelineBoardRead:
    """Assemble the Vývoj board snapshot (CR-V2-021) — the 4-phase model.

    The horizontal phase bar + per-phase artifacts are derived FE-side from ``state.current_stage`` (the
    build-position ``●``) + ``recent_messages`` (each phase's durable Špecifikácia / design doc / coding log
    / Auditor verdict, carried in the gate_report / verdict ``payload['report']``). The route supplies only:
    the offerable dial-governed actions, the Programovanie split-view task progress (build-readiness +
    current task), and the two-agent who's-up liveness. The v1 Gate-E / gate_g / Coordinator board fields
    are gone (no Gate E, no release-gate, no Coordinator hub in the 4-phase model)."""
    state = db.execute(select(PipelineState).where(PipelineState.version_id == version_id)).scalar_one_or_none()
    # WS-C1 (CR-NS-030): build-readiness facts for the FE to disable the Programovanie sign-off button when
    # not satisfiable (the state-only available_actions can't see todos / open findings) + drive the
    # Programovanie split-view task progress (design §4.5).
    all_tasks_done, build_open_findings = (
        orchestrator.build_readiness(db, version_id) if state is not None else (True, 0)
    )
    # WS-C2 (CR-NS-035): the task in focus for the who's-up status (only during the Programovanie phase).
    ct = (
        orchestrator.current_build_task(db, version_id)
        if (state is not None and state.current_stage == "programovanie")
        else None
    )
    # Per-agent liveness for the who's-up status — a bounded one-query scan over the two v2 agent sessions.
    sessions = orchestrator.agent_sessions(db, version_id, state) if state is not None else []
    # WS-C1 (CR-NS-030): backend-authoritative offerable actions (dial-governed v2 verbs) so the FE can't
    # show no-op buttons. CR-V2-037: drop the dial-governed "Schváliť" out of Návrh while the task plan is
    # still EMPTY (a per-feat pass crashed past its retries → 0 tasks) — advancing then would build nothing.
    # apply_action enforces the same rule authoritatively; this just hides the dead button (the state-only
    # determine_available_actions can't see the DB-derived plan presence).
    # DEV-351: a version that has not started offers its start — the engine takes ``start`` exactly then; Riadiace
    # centrum showed an empty window without it (NEX Knowledge 1.1.0, 10.11.2026).
    available_actions: list[str] = (
        sorted(orchestrator.determine_available_actions(state)) if state is not None else ["start"]
    )
    # DEV-615: the start the engine would refuse stands greyed with its reason — the version has nothing to work from.
    start_held = orchestrator.why_cannot_start(db, version_id) if state is None else None
    # Durable spec-approval signal (STEP 2 follow-up) — the SINGLE shared probe (orchestrator.spec_approved,
    # step3-plan-design.md FIX2): drives both the FE Špecifikácia badge below AND the STEP-3 zostav_plan
    # post-filter here. One indexed exists query; correct for conversation + legacy builds alike.
    spec_approved = orchestrator.spec_approved(db, version_id)
    # NOTE (Director 2026-07-17): the old "drop schvalit at navrh unless the task plan is materialized"
    # post-filter is GONE. It was correct when the EPIC→FEAT→TASK plan was built DURING Návrh (CR-V2-011),
    # but the Director 2026-07-13 change moved plan generation to Programovanie START (_run_build_round) —
    # so navrh_plan_materialized is now ALWAYS False at the Návrh gate, which permanently HID the Návrh
    # "Schváliť" button (nex-shopify, 2026-07-17: awaiting_manazer at navrh with no clickable action).
    # apply_action's schvalit handler already dropped its matching empty-plan gate on 2026-07-13 (approving
    # Návrh with no plan is the normal path now: schvalit advances navrh→vizual; the plan is built later at
    # Programovanie start, which _run_build_round guards). The board must mirror that — so no filter here.
    # STEP 3 (step3-plan-design.md FIX2): the state-only ``determine_available_actions`` offers ``zostav_plan``
    # unconditionally at ``priprava``; POST-FILTER it here (mirror of the schvalit filter above) — drop it
    # unless this is a conversation build whose Špecifikácia is approved and whose plan is not yet
    # materialized. ``apply_action`` enforces the same rule authoritatively; this hides the dead button.
    if (
        state is not None
        and "zostav_plan" in available_actions
        and not (
            state.mode == "conversation" and spec_approved and not orchestrator.navrh_plan_materialized(db, version_id)
        )
    ):
        available_actions = [a for a in available_actions if a != "zostav_plan"]
    # STEP 4 (step4-programovanie-design.md MD-A): POST-FILTER ``spustit_stavbu`` (mirror of the zostav_plan
    # filter above) — the state-only ``determine_available_actions`` offers it unconditionally at ``priprava``;
    # drop it here unless this is a conversation build whose Špecifikácia is approved, whose task plan is
    # MATERIALIZED, and whose build has NOT yet started. ``apply_action`` enforces the same rule
    # authoritatively; this hides the dead button.
    if (
        state is not None
        and "spustit_stavbu" in available_actions
        and not (
            state.mode == "conversation"
            and spec_approved
            and orchestrator.navrh_plan_materialized(db, version_id)
            and not orchestrator._build_started(db, version_id)
        )
    ):
        available_actions = [a for a in available_actions if a != "spustit_stavbu"]
    # CR-1 (nex-studio-visual): POST-FILTER ``spustit_vizual`` (mirror of the ``spustit_stavbu`` filter above) —
    # the state-only ``determine_available_actions`` offers it at ``priprava`` AND ``vizual``; drop it here
    # unless this is a conversation build whose Špecifikácia is approved, whose task plan is MATERIALIZED, whose
    # build has NOT yet started, AND which is NOT already IN the Vizuál stage (so it is offered ALONGSIDE
    # ``spustit_stavbu`` right after the plan, and SELF-HIDES once you have entered Vizuál — while
    # ``spustit_stavbu`` STAYS offered there so the Manažér can proceed to the build). ``apply_action`` enforces
    # the same rule authoritatively; this hides the dead button. Reuses the ``spec_approved`` local above.
    if (
        state is not None
        and "spustit_vizual" in available_actions
        and not (
            state.mode == "conversation"
            and spec_approved
            and orchestrator.navrh_plan_materialized(db, version_id)
            and not orchestrator._build_started(db, version_id)
            and state.current_stage != "vizual"
        )
    ):
        available_actions = [a for a in available_actions if a != "spustit_vizual"]
    # ICCINT-25: POST-FILTER ``zopakovat_konzultaciu`` — ``determine_available_actions`` offers it at every
    # settled state (it is state-only); drop it unless the Decision Cards are actually worth asking for again,
    # which is a message-history question. ``apply_action`` enforces the same rule authoritatively; this hides
    # the dead button rather than letting the Manažér press one that will refuse.
    if (
        state is not None
        and "zopakovat_konzultaciu" in available_actions
        and orchestrator.consultation_retry_pending(db, version_id) is None
    ):
        available_actions = [a for a in available_actions if a != "zopakovat_konzultaciu"]
    # DEV-367: POST-FILTER „Vrátiť do Prípravy" — the state-only set offers it on a settled Návrh / Vizuál; once
    # Programovanie has begun (a task moved past ``todo``) the version is no longer one to send back. ``apply_action``
    # refuses it the same way; this hides the dead button.
    if (
        state is not None
        and orchestrator.BACK_TO_PRIPRAVA in available_actions
        and orchestrator._build_started(db, version_id)
    ):
        available_actions = [a for a in available_actions if a != orchestrator.BACK_TO_PRIPRAVA]
    # STEP 5 (step5-kontrola-design.md K-1): POST-FILTER ``skontrolovat`` (mirror of the spustit_stavbu filter
    # above) — the state-only ``determine_available_actions`` offers it unconditionally at ``priprava``; drop it
    # here unless this is a conversation build whose Špecifikácia is approved, whose Programovanie has COMPLETED,
    # and whose latest completed build has not already PASSED a kontrola (K-4). ``apply_action`` enforces the
    # same rule authoritatively; this hides the dead button. Reuses the ``spec_approved`` local computed above.
    # Audit P0 (2026-07-28): gate on kontrola_PASSED, not the pass-blind kontrola_done — a RED-floor Kontrola
    # settles with "oprav to a spusti kontrolu znova" and Kontrola is the ONLY gate a conversation build has,
    # so hiding the button on a red floor left the Manažér with an instruction they could not follow. One
    # kontrola per GREEN build (mirrors the ``skontrolovat`` guard in ``orchestrator.apply_action``).
    if (
        state is not None
        and "skontrolovat" in available_actions
        and not (
            state.mode == "conversation"
            and spec_approved
            and orchestrator.programming_complete(db, version_id)
            and not orchestrator.kontrola_passed(db, version_id)
        )
    ):
        available_actions = [a for a in available_actions if a != "skontrolovat"]
    # STEP 6 (step6-hotovo-design.md MD-1): POST-FILTER ``hotovo`` (mirror of the skontrolovat filter above) —
    # the state-only ``determine_available_actions`` offers it unconditionally at ``priprava``; drop it here
    # unless this is a conversation build whose Špecifikácia is approved, whose Kontrola has run for the latest
    # build, and which is NOT already ``done`` (the terminal Hotovo state itself blocks a re-sign — MD-2).
    # ``apply_action`` enforces the same rule authoritatively; this hides the dead button. Reuses ``spec_approved``.
    if (
        state is not None
        and "hotovo" in available_actions
        and not (
            state.mode == "conversation"
            and spec_approved
            # K-3: gate on kontrola_PASSED (ran AND runtime floor not red), not the pass-blind kontrola_done —
            # a red-floor Kontrola must not leave "Označiť ako hotové" enabled next to the red note.
            and orchestrator.kontrola_passed(db, version_id)
            and state.current_stage != "done"
        )
    ):
        available_actions = [a for a in available_actions if a != "hotovo"]
    # Bug 1 (cockpit-timeout-and-activity-fix.md): the state-only ``determine_available_actions`` ALWAYS
    # offers ``schvalit`` at a SETTLED Programovanie — but ``schvalit`` ADVANCES programovanie → verifikacia
    # (FINISH). After a build TIMEOUT settles the round ``awaiting_manazer`` ("review & continue") with tasks
    # still REMAINING, that is a footgun: it would FINISH a half-built version, and there is no clean
    # "Pokračovať v stavbe". Gate ``schvalit`` vs ``pokracovat`` on the DB-derived tasks-remaining signal
    # (``all_tasks_done`` from ``build_readiness`` above — the SAME probe, no extra query; it counts a
    # ``failed`` / stuck ``in_progress`` task as remaining too, so a timeout on the LAST task of the plan no
    # longer reads as a finished build and re-offers the FINISH): tasks REMAIN →
    # DROP ``schvalit`` and OFFER ``pokracovat`` (resume the build loop, ``apply_action`` re-dispatches
    # ``_run_build_round`` from awaiting_manazer); ``all_tasks_done`` → keep ``schvalit`` (advance to
    # Verifikácia), as today. Placed BEFORE the conversation-mode ``schvalit`` drop so a conversation build's
    # timeout ALSO gets a clean "Pokračovať" (its ``schvalit`` is dropped below either way). ``uprav`` / ``ask``
    # (and ``answer`` on a blocked settle) stay in both cases.
    if (
        state is not None
        and state.current_stage == "programovanie"
        and "schvalit" in available_actions
        and not all_tasks_done
    ):
        remaining = [a for a in available_actions if a != "schvalit"]
        if "pokracovat" not in remaining:
            remaining.append("pokracovat")
        available_actions = sorted(remaining)  # keep the sorted invariant of the initial computation
    # STEP 4 (step4-programovanie-design.md MAJOR): a conversation build NEVER walks the phase automaton (its
    # Programovanie returns to the rozhovor; kontrola is STEP 5), so the legacy phase-gate verb ``schvalit``
    # (and, defensively, the Auditor ``verdict``) must never be OFFERED on it — DROP them when
    # mode=='conversation' (two-layer belt with the ``apply_action('schvalit')`` raise, mirroring zostav_plan).
    # A legacy (mode NULL) build is UNTOUCHED.
    if state is not None and state.mode == "conversation":
        available_actions = [a for a in available_actions if a not in ("schvalit", "verdict")]
    # STEP 4 (step4-programovanie-design.md MINOR): once a conversation build's Špecifikácia is approved it is
    # FROZEN (STEP 2), so ``approve_spec`` is spent — DROP it so the settled-priprava board never re-offers a
    # phantom "Schváliť špecifikáciu". Still offered PRE-approval (the real end-Príprava stop). Mirrors the
    # zostav_plan post-filter and cleans a pre-existing latent re-offer on the conversation register.
    if state is not None and "approve_spec" in available_actions and state.mode == "conversation" and spec_approved:
        available_actions = [a for a in available_actions if a != "approve_spec"]
    # DEV-261: after Programovanie the step to Verifikácia is held by the CI of the pushed commit — while it runs the
    # state-only set already lacks ``schvalit``; a red one swaps it for „Vrátiť agentovi na opravu“ (opravit_podla_ci).
    # DEV-308: after Verifikácia the sign-off waits for the CI of the last commit the same way (DEV-201) — the board
    # says so there too, or the strip reads „Čaká na súhlas“ while nothing can be approved.
    ci_gate: Optional[BoardCiGate] = None
    if state is not None and state.status == "awaiting_manazer" and state.ci_pending_since is not None:
        if state.current_stage == "programovanie":
            ci_gate = BoardCiGate(
                state="pending", message=orchestrator.programovanie_ci_pending_sentence(db, version_id)
            )
        elif state.current_stage == "verifikacia":
            ci_gate = BoardCiGate(state="pending", message=orchestrator.VERIFIKACIA_CI_PENDING_GATE)
    elif state is not None and state.current_stage == "programovanie" and state.status == "awaiting_manazer":
        red = orchestrator.programovanie_ci_red(db, version_id)
        if red is not None:
            available_actions = sorted({*available_actions, "opravit_podla_ci"} - {"schvalit"})
            ci_gate = BoardCiGate(state="red", message=orchestrator.CI_RED_SENTENCE.format(detail=red))
    # CR-V2-056 (reality-anchoring): compute "verified" LIVE from the repo (PASS-bound SHA vs current HEAD) so
    # the board never shows a frozen PASS — a version whose HEAD drifted past its verified commit reads
    # 'sha_drift' and the FE flags it. One HEAD read for this single-version view.
    verified, verified_provenance = (
        orchestrator.version_verified(db, version_id) if state is not None else (False, "no_pass")
    )
    # CR-1 (nex-studio-visual, cockpit Vizuál surface): the live-preview URL of the running dev-server sandbox,
    # read off the latest ``vizual`` ∧ ``notification`` message that carries one (None if the version never
    # entered the ``vizual`` stage). The FE Vizuál page embeds this in an iframe. One indexed probe; mirrors the
    # ``spec_approved`` / ``verified`` reads above.
    vizual_url = orchestrator.latest_vizual_url(db, version_id)
    # Director 2026-07-17: when the AI's self-contained mockup exists, the preview IS that mockup (walkable,
    # NO login, NO backend) via the same-origin route — override any (possibly stale) recorded live-sandbox
    # URL. Guarded to the vizual stage so the filesystem probe only runs when the preview is actually shown.
    if state is not None and state.current_stage == "vizual" and orchestrator.has_vizual_mockup(db, version_id):
        vizual_url = f"/api/v1/pipeline/{version_id}/vizual-mockup"
    # CR-V2-057 + audit #8 (drift re-verify): OFFER ``overit_znovu`` when the live provenance is a DRIFT — the
    # version WAS verified but HEAD moved past the verified commit, so the green "overená" is stale. Both drift
    # shapes get the button (the handler routes each correctly): ``sha_drift`` (a phase build's Auditor PASS) →
    # re-run the Auditor; ``hotovo_drift`` (a CONVERSATION build's manager Hotovo signature) → re-run the self-
    # check + auto re-anchor on green. Without this the ``hotovo_drift`` case was a DEAD END — the version could
    # neither deploy (not verified) nor re-verify (no button), leaving it permanently stuck. Honest-by-
    # construction: appended ONLY when actually drifted AND settled (done/awaiting_manazer), so the FE bar is
    # gated by available_actions like every other verb (a drifted version otherwise has an EMPTY action set).
    if (
        state is not None
        and verified_provenance in ("sha_drift", "hotovo_drift")
        and state.status in ("done", "awaiting_manazer")
        and "overit_znovu" not in available_actions
    ):
        available_actions = sorted([*available_actions, "overit_znovu"])
    # v4.0.10 (Director 2026-07-20): OFFER ``overit_bez_opravy`` inside a Verifikácia-originated fix-loop — a
    # Programovanie state (blocked / paused) that has a Verifikácia fix-scope on record (the version reached
    # Verifikácia, FAILed, and is now churning a targeted fix). When the ROOT CAUSE was fixed OUTSIDE the
    # project (engine / framework / infra) the fix task has nothing to commit → it wedges (self-check demands a
    # commit) or pressures the AI Agent into a spurious §15 patch; this gives the Manažér a clean "re-run the
    # Verifikácia gate" exit. Honest-by-construction: appended ONLY when actually in that loop, so the FE bar
    # is gated by available_actions like every other verb.
    _in_fix_loop = (
        state is not None
        and state.current_stage == "programovanie"
        and state.status in ("blocked", "paused")
        and orchestrator._latest_verifikacia_fix_scope(db, version_id) is not None
    )
    # v4.0.49: ALSO offer it when the Verifikácia's OWN turn ERRORED (the Auditor verdict timed out / could
    # not be parsed). The app may already be GREEN (the smoke passed); the only other recovery was "Uprav" →
    # the FIX Agent (the wrong tool — nothing to fix). This is the clean "just re-run the failed check" exit.
    _verif_stall = (
        state is not None
        and state.current_stage == "verifikacia"
        and state.status == "blocked"
        and state.block_reason in orchestrator.VERIF_STALL_BLOCK_REASONS
    )
    # DEV-231: and on the round cap — the cause may have been outside the project and be gone by now.
    _at_round_cap = state is not None and orchestrator.verifikacia_round_cap_reached(state)
    if (_in_fix_loop or _verif_stall or _at_round_cap) and "overit_bez_opravy" not in available_actions:
        available_actions = sorted([*available_actions, "overit_bez_opravy"])
    # ICCINT-13 — THE SINGLE-BUTTON CLAMP. A build stopped on a NEX Studio bug, and a build Dedo has just
    # released from one, are the two states whose whole point is that the Manažér has exactly ONE move:
    # ``nahlasit_znova`` while it is blocked, ``pokracovat`` once it is released. The route-level appends
    # above do not know that — ``overit_znovu`` in particular attaches to ANY settled drifted version, and a
    # released build is settled (``awaiting_manazer``), so the promised one button arrived as two (audit
    # finding, 2026-08-22: ``['overit_znovu', 'pokracovat']`` through the real route). Re-verifying a build
    # that is mid-escalation is also simply the wrong move. So the offered set is clamped back to exactly
    # what the state-only :func:`determine_available_actions` returned — stated once, here, where every
    # present and future append is already behind us. (Removals above cannot apply: neither verb is one of
    # the post-filtered ones.)
    if state is not None and (
        (state.status == "blocked" and state.block_reason == "framework_issue")
        or (state.status == "awaiting_manazer" and state.resume_after_framework_fix)
    ):
        available_actions = sorted(orchestrator.determine_available_actions(state))
    # DEV-411 — released from a cockpit bug in a fix after Verifikácia: the check may run again without a fix, beside
    # „Pokračovať“, which goes on with the fix. The cause decides which, and Dedo's reason for the release says it.
    if state is not None and orchestrator.released_in_verifikacia_fix_loop(db, version_id, state):
        available_actions = sorted({*available_actions, "overit_bez_opravy"})
    # DEV-549 — stopped on a fault of the cockpit Poradca filed a ticket for: the one move is to read the technical
    # team's answer in it (the ticket is the report — „Nahlásiť znova“ would only repeat it).
    if state is not None and cockpit_fault.ticket_of(db, version_id) is not None:
        available_actions = ["precitat_odpoved"]
    # DEV-571 — stands on another project: the ticket before it is founded, „Pokračovať“ once that project delivered.
    waits = project_wait.view(db, version_id) if state is not None else None
    if state is not None and project_wait.stands_on(state):
        available_actions = project_wait.offered(waits, available_actions)
    # DEV-640 — Poradca assesses where the build stopped: nothing is offered until he answers, every move would throw
    # his answer away. Last, so no append above brings a button back.
    if state is not None and agreement.assessing(db, state) is not None:
        available_actions = []
    # ICCINT-24: the open proposal from our technical team, read from the DB rather than left for the FE to
    # find in the ``recent_messages`` tail — a busy build would push it out of that tail and the cockpit
    # would stop offering a proposal that still exists. One indexed query; ``None`` in the ordinary case.
    proposal = dedo_message_service.open_proposal(db, version_id) if state is not None else None
    # DEV-373: the buttons' names for this state — the screen and Poradca read the same words; DEV-376: the state's
    # sentence names its buttons with these very labels.
    labels = action_labels_service.action_labels(db, state, available_actions) if state is not None else {}
    if ci_gate is not None:
        ci_gate = ci_gate.model_copy(update={"message": action_labels_service.name_buttons(ci_gate.message, labels)})
    return PipelineBoardRead(
        state=action_labels_service.read_state(db, state, labels) if state is not None else None,
        recent_messages=[PipelineMessageRead.model_validate(m) for m in _recent_messages(db, version_id, limit)],
        available_actions=available_actions,
        start_held=start_held,
        ci_gate=ci_gate,
        all_tasks_done=all_tasks_done,
        build_open_findings=build_open_findings,
        current_task=BoardTask(number=ct.number, title=ct.title) if ct is not None else None,
        agent_sessions=[AgentSession(**s) for s in sessions],
        verified=verified,
        verified_provenance=verified_provenance,
        spec_approved=spec_approved,
        vizual_url=vizual_url,
        action_labels=labels,
        # DEV-371: only while the build stands blocked on that check — the screen's „Skús znova“ reads it.
        check_failed_on_download=(
            state is not None
            and state.status == "blocked"
            and state.block_reason == "check_failed"
            and orchestrator.check_failed_on_download(db, version_id)
        ),
        vizual_checklists=orchestrator.vizual_checklists(db, version_id),
        database_schema=orchestrator.database_schema_status(db, version_id),
        project_wait=ProjectWaitRead(**asdict(waits)) if waits is not None else None,
        dedo_proposal=(
            DedoProposalRead(
                message_id=proposal.id,
                content=proposal.content,
                proposed_action=str((proposal.payload or {}).get("proposed_action", "")),
                created_at=proposal.created_at,
            )
            if proposal is not None
            else None
        ),
        # DEV-4: the cards read where each question came from in the WHOLE record — only while a decision is offered.
        decision_context=(orchestrator.decision_card_context(db, version_id) if "decide" in available_actions else {}),
        # DEV-5: direction over the cards and what the latest round gained — from the whole record, same condition.
        consultation_direction=(
            orchestrator.consultation_direction(db, version_id) if "decide" in available_actions else None
        ),
    )


def _map_orch_error(db: Session, version_id: Optional[uuid.UUID], exc: OrchestratorError) -> HTTPException:
    """A refused action as the Manažér reads it. DEV-376: its buttons are named as the screen he is looking at draws
    them — the state read after the rollback, before the refused action."""
    msg = str(exc)
    if action_labels_service.names_a_button(msg):
        state = (
            db.execute(select(PipelineState).where(PipelineState.version_id == version_id)).scalar_one_or_none()
            if version_id is not None
            else None
        )
        msg = action_labels_service.say(db, state, msg)
    # DEV-385: the kind by the error's type — the text is Slovak and free to change.
    if isinstance(exc, NotFoundError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=msg)
    if isinstance(exc, ConflictError):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=msg)
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=msg)


@router.get("/{version_id}/ci", response_model=CiStatusRead)
async def get_ci_status(
    version_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_shu_or_above),
) -> CiStatusRead:
    """Stav posledného zostavenia — aby ho Manažér videl PRIEBEŽNE, nie až na bráne (ICCINT-129).

    ⚠️ **Vlastná cesta, nie pole v prehľade stavby.** Prehľad je dopyt do databázy a vracia sa
    okamžite; toto sa pýta GitHubu. Zliať ich do jedného by znamenalo, že sa celá obrazovka
    oneskorí o cudziu sieť. Takto sa prehľad vykreslí hneď a veta o zostavení pribudne, keď príde.

    ⚠️ **Nikdy nečaká a nikdy nepadá.** Keď sa čokoľvek z reťaze nedá zistiť, vráti ``unknown``
    s vetou, ktorá hovorí prečo — nevedomosť sa nesmie tváriť ako dobrá správa.
    """
    authz.assert_version_access(db, current_user, version_id)
    koren = claude_agent.PROJECTS_ROOT / orchestrator._project_slug_for_version(db, version_id)
    v = await ci_status.snapshot(koren)
    return CiStatusRead(stav=v.stav, detail=v.detail, sha=v.sha, bezi=v.bezi, url=v.url)


@router.get("/{version_id}/agreement", response_model=Optional[AgreementRead])
def get_agreement(
    version_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_shu_or_above),
) -> Optional[AgreementRead]:
    """DEV-540 — the round of the agreement where the build stands now: Poradca answering, or why the Manažér decides
    and Poradca's proposals for the cards left to him; ``None`` when the agreement has nothing to say there."""
    authz.assert_version_access(db, current_user, version_id)
    found = agreement.current(db, version_id)
    return AgreementRead(**found) if found is not None else None


@router.get("/{version_id}/agreement/dialog", response_model=list[AgreementTopicRead])
def get_agreement_dialog(
    version_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_shu_or_above),
) -> list[AgreementTopicRead]:
    """DEV-547 — the dialog of the Staviteľ and Poradca as topics with their rounds, for Riadiace centrum."""
    authz.assert_version_access(db, current_user, version_id)
    return [AgreementTopicRead(**topic) for topic in agreement.dialog(db, version_id)]


@router.get("/{version_id}/cockpit-ticket", response_model=Optional[CockpitTicketRead])
def get_cockpit_ticket(
    version_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_shu_or_above),
) -> Optional[CockpitTicketRead]:
    """DEV-549 — the ticket the build waits on and whether the technical team answered; ``None`` without one."""
    authz.assert_version_access(db, current_user, version_id)
    ticket = cockpit_fault.ticket_of(db, version_id)
    if ticket is None:
        return None
    try:
        found = cockpit_fault.answer_of(plane_tickets.gateway(), ticket["identifier"])
    except PlaneError as exc:
        return CockpitTicketRead(identifier=ticket["identifier"], url=ticket.get("url", ""), problem=str(exc))
    return CockpitTicketRead(
        identifier=found.identifier, url=found.url, state=found.state, answered=found.answer is not None
    )


@router.get("/{version_id}", response_model=PipelineBoardRead)
def get_board(
    version_id: uuid.UUID,
    limit: int = Query(default=_DEFAULT_RECENT, ge=1, le=200),
    current_user: User = Depends(require_shu_or_above),
    db: Session = Depends(get_db),
) -> PipelineBoardRead:
    """Return the board snapshot. ``state`` is ``None`` until the pipeline starts."""
    authz.assert_version_access(db, current_user, version_id)
    return _board(db, version_id, limit)


@router.get("/{version_id}/vizual-preview", response_model=VizualPreviewRead)
async def get_vizual_preview(
    version_id: uuid.UUID,
    current_user: User = Depends(require_shu_or_above),
    db: Session = Depends(get_db),
) -> VizualPreviewRead:
    """DEV-127: is the live preview of the Vizuál step running — and when not, why."""
    authz.assert_version_access(db, current_user, version_id)
    return VizualPreviewRead(**await orchestrator.vizual_preview(db, version_id))


@router.post("/{version_id}/vizual-preview/restart", response_model=VizualPreviewRead)
async def restart_vizual_preview(
    version_id: uuid.UUID,
    current_user: User = Depends(require_shu_or_above),
    db: Session = Depends(get_db),
) -> VizualPreviewRead:
    """DEV-127: „Spustiť náhľad znova" — start the live preview again without an agent turn."""
    authz.assert_version_access(db, current_user, version_id)
    try:
        return VizualPreviewRead(**await orchestrator.restart_vizual_preview(db, version_id))
    except OrchestratorError as exc:
        raise _map_orch_error(db, version_id, exc) from exc


@router.get("/{version_id}/vizual-mockup", response_class=HTMLResponse)
def get_vizual_mockup(version_id: uuid.UUID, db: Session = Depends(get_db)) -> HTMLResponse:
    """PUBLIC (no auth): serve the version's self-contained Vizuál mockup HTML into the cockpit iframe (which
    cannot carry the JWT header). Director 2026-07-17: the Vizuál preview serves the AI's self-contained
    mockup — walkable with NO backend and NO login — instead of the auth-gated raw FE Vite scaffold. The mockup
    is a design preview (mock data, no secrets), keyed on the unguessable version UUID;
    ``read_vizual_mockup`` is path-scoped to ``docs/.../visual/`` (no arbitrary file read). 404 when no mockup
    exists → the board's ``vizual_url`` then points at the live Vite sandbox instead.

    Called by: the cockpit's Vizuál iframe — the board hands out this URL as ``vizual_url``."""
    html = orchestrator.read_vizual_mockup(db, version_id)
    if html is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Táto verzia nemá maketu Vizuálu.")
    return HTMLResponse(content=html)


async def _apply_and_publish(
    db: Session,
    version_id: uuid.UUID,
    action: str,
    payload: Optional[dict],
    *,
    on_applied: Optional[Callable[[PipelineState], None]] = None,
    acting_user: Optional[User] = None,
    screenshots: Optional[list[dict[str, Any]]] = None,
) -> PipelineState:
    """Run one Manažér action and publish its consequences — the ONE path an action takes to the engine.

    Extracted from ``post_action`` when ICCINT-24 added a second caller, precisely so there is no second
    path: apply, commit, broadcast the new state + every message the action wrote, and schedule the
    background dispatch with the action's own directive. A caller that skipped any of those would be a
    button that half-works.

    ``on_applied`` runs INSIDE the same transaction, after the action succeeded and before the commit — so
    a bookkeeping write that belongs to the action (ICCINT-24 marks the proposal handled) lands if and only
    if the action itself did. An ``OrchestratorError`` rolls back both.

    ICCINT-163: an action is refused while the runner still works on this version. ``schedule_dispatch``
    would skip its dispatch and the Manažér's words with it — after the action had already written them down
    as delivered. ``pause`` is the one action meant for a running build; it never dispatches.
    """
    if action != "pause" and not await pipeline_runner.idle_within(version_id, pipeline_runner.SETTLE_GRACE_SECONDS):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=pipeline_publish.RUNNER_BUSY)
    pre_ids = pipeline_publish.message_ids(db, version_id)
    slug, stored = _stored_screenshots(db, version_id, screenshots or [])
    try:
        state = await orchestrator.apply_action(
            db, version_id=version_id, action=action, payload=payload, acting_user=acting_user
        )
    except OrchestratorError as exc:
        db.rollback()
        conversation_images.discard(slug, version_id, stored)
        raise _map_orch_error(db, version_id, exc) from exc
    if on_applied is not None:
        on_applied(state)
    _pin_screenshots(db, version_id, pre_ids, slug, stored)
    db.commit()
    db.refresh(state)

    # Async dispatch (CR-NS-018 fix-round): the action left an agent working —
    # run it in the background; its result lands later via WS. POST returns now.
    # The Manažér's uprav/ask/answer content is threaded into the re-dispatch prompt so
    # the agent acts on it (else it re-runs blind on the generic directive);
    # fresh-phase dispatch (start/approve/verdict) → directive None.
    # (The v1 Gate-E sub-flow selector was removed in CR-V2-017 — the 4-phase model has no Gate E;
    # the Auditor's upfront review after Návrh replaces it.)
    # ICCINT-163: a pause pressed during a task leaves the build ``agent_working`` (the request waits for the
    # loop's boundary) — the loop is already running, so there is nothing to schedule.
    # DEV-540: the broadcast and the dispatch are pipeline_publish's — the agreement of the Staviteľ and Poradca takes
    # the same path.
    await pipeline_publish.publish(db, version_id, state, pre_ids, action, payload)
    return state


@router.post("/{version_id}/action", response_model=PipelineBoardRead)
async def post_action(
    version_id: uuid.UUID,
    payload: PipelineActionRequest,
    current_user: User = Depends(require_shu_or_above),
    db: Session = Depends(get_db),
) -> PipelineBoardRead:
    """Apply a Director action; broadcast the resulting state + new messages. DEV-534: screenshots pasted into the
    message (``payload.images``, Uprav) are taken off the payload, stored and pinned to the message the action
    writes."""
    authz.assert_version_access(db, current_user, version_id)
    action_payload = payload.payload
    uploads: list[dict[str, Any]] = []
    if action_payload is not None and "images" in action_payload:
        action_payload = dict(action_payload)
        uploads = list(action_payload.pop("images") or [])
    await _apply_and_publish(
        db, version_id, payload.action, action_payload, acting_user=current_user, screenshots=uploads
    )
    return _board(db, version_id)


def _stored_screenshots(
    db: Session, version_id: uuid.UUID, uploads: list[dict[str, Any]]
) -> tuple[str, list[dict[str, Any]]]:
    """DEV-534 — the message's screenshots checked and stored before the action runs, with the project they lie
    under; a refusal says why, in a sentence for the Manažér, and nothing is sent."""
    if not uploads:
        return "", []
    slug = conversation_images.slug_of(db, version_id)
    try:
        return slug, conversation_images.store(db, version_id, conversation_images.accept(uploads))
    except AttachmentRefused as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


def _pin_screenshots(
    db: Session, version_id: uuid.UUID, before: set[uuid.UUID], slug: str, stored: list[dict[str, Any]]
) -> None:
    """DEV-534 — pin them to the Manažér's message the action wrote; one that wrote none takes none."""
    if stored and not conversation_images.pin(db, version_id, before, stored):
        logger.warning("screenshots of version %s: the action wrote no message of the Manažér — discarded", version_id)
        conversation_images.discard(slug, version_id, stored)


@router.get("/{version_id}/screenshot-limits", response_model=ScreenshotLimits)
def get_screenshot_limits(
    version_id: uuid.UUID,
    current_user: User = Depends(require_shu_or_above),
    db: Session = Depends(get_db),
) -> ScreenshotLimits:
    """DEV-534 — what the conversation box takes: Poradca's limits (one decision), images only."""
    authz.assert_version_access(db, current_user, version_id)
    return ScreenshotLimits(
        attachment_max_bytes=settings.poradca_attachment_max_bytes,
        attachments_max_count=settings.poradca_attachments_max_count,
        attachments_max_total_bytes=settings.poradca_attachments_max_total_bytes,
        attachment_types=list(conversation_images.IMAGE_TYPES),
    )


@router.get("/{version_id}/screenshots/{image_id}", response_class=FileResponse)
def get_screenshot(
    version_id: uuid.UUID,
    image_id: str,
    current_user: User = Depends(require_shu_or_above),
    db: Session = Depends(get_db),
) -> FileResponse:
    """DEV-534 — one screenshot pinned to a message of this version, to whoever may read the conversation."""
    authz.assert_version_access(db, current_user, version_id)
    found = conversation_images.find(db, version_id, image_id)
    if found is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Snímka už nie je — verzia je dokončená.")
    path, meta = found
    return FileResponse(path, media_type=meta["mime"])


def _proposal_he_decided_about(
    db: Session,
    version_id: uuid.UUID,
    message_id: uuid.UUID,
    *,
    verb: str,
) -> PipelineMessage:
    """The proposal the Manažér was LOOKING AT, or an HTTP refusal — never a substitute (ICCINT-24).

    Shared by send and reject so the two cannot drift into treating "which finding is this decision about"
    differently. 404 when the build has no such proposal at all (a stale link, a wrong version); 409 when it
    exists but was already sent, declined, or replaced by a newer one — with the reason in the Manažér's own
    words, because "409" on a screen he cannot correlate with anything is not an answer.
    """
    try:
        return dedo_message_service.proposal_for_decision(db, version_id, message_id)
    except dedo_message_service.ProposalNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Pre túto verziu nie je taký návrh od technického tímu — nie je čo {verb}.",
        ) from exc
    except dedo_message_service.ProposalGone as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=exc.message_sk) from exc


@router.post("/{version_id}/dedo-proposal/send", response_model=PipelineBoardRead)
async def send_dedo_proposal(
    version_id: uuid.UUID,
    body: DedoProposalSendRequest,
    current_user: User = Depends(require_shu_or_above),
    db: Session = Depends(get_db),
) -> PipelineBoardRead:
    """Send the technical team's finding to the agent — as the Manažér, with one click (ICCINT-24).

    NO NEW PATH TO THE AGENT. The text travels through :func:`_apply_and_publish` on the action the
    proposal named (``uprav`` / ``answer`` / ``ask``) — byte for byte what happens when the Manažér types
    the same words into the same verb himself, including every guard: ``uprav`` needs a non-empty comment,
    ``answer`` is refused unless the build is actually blocked on a question, a build stopped on a NEX
    Studio bug refuses all of them, and the single-flight guard refuses a second turn while one is running.
    A refusal leaves the proposal OPEN (the whole call rolls back), so the bar is still there to try again
    once the state allows it.

    WHAT IS SENT IS WHAT HE HAD IN THE BOX — ``body.text``, i.e. Dedo's wording as the Manažér edited it.
    The recorded ``manazer`` message therefore says what he really sent; Dedo's original stays on the
    archived proposal row and is stamped onto that message (``dedo_proposal_origin``), so "what did Dedo
    propose vs. what went out" is answerable months later.

    WHAT RUNS IS THE VERB HE SAW. ``body.message_id`` names the proposal that was on his screen and the
    verb is read off THAT row — never off "whatever is open now" (audit 2026-08-23, finding 1). The cockpit
    reconciles every 25 s and Dedo re-measures constantly, so re-resolving at click time meant a finding
    written in that gap could be executed with its own verb: the Manažér pressed "Spýtať sa agenta" and the
    engine ran ``uprav`` — work handed back, failed tasks reset, the whole loop re-dispatched — while the
    finding he had read was archived as "sent" without going anywhere. If the named proposal is no longer
    open, this refuses with 409 and says what changed; it never substitutes another one.

    Handling the proposal happens in the SAME transaction as the action (``on_applied``): it cannot be
    marked sent by an action that did not run, and it cannot run twice.
    """
    authz.assert_version_access(db, current_user, version_id)
    proposal = _proposal_he_decided_about(db, version_id, body.message_id, verb="odoslať")
    action = str((proposal.payload or {}).get("proposed_action", ""))
    if action == "fast_fix":
        # DEV-492: a fast fix is founded as a version and started from its tickets — never from a proposal's text.
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=dedo_message_service.FAST_FIX_IS_A_TICKET)
    if action not in dedo_message_service.PROPOSAL_ACTIONS:
        # A proposal whose verb we no longer honour is not sendable — refusing beats guessing a verb the
        # Manažér never saw described.
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Návrh nesie neznámu akciu ({action!r}) — odoslať sa nedá.",
        )
    text = body.text.strip()
    if not text:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Text návrhu je prázdny.")

    # ICCINT-56: ``decide`` answers a DECISION CARD, so it carries the card's key alongside the text. The key
    # was PINNED onto the proposal when Dedo wrote it; re-check it against the card that is open NOW and refuse
    # if they differ, for the same reason the verb is read off the proposal row (audit 2026-08-23, finding 1):
    # between Dedo measuring and the Manažér clicking, the engine may have moved to a different question, and
    # answering THAT one with text written for the previous one is worse than refusing.
    #
    # No option_id is sent. ``apply_action`` accepts free text alone, and the fix brief prefers ``free_text``
    # over the option label — which is exactly the card's own „Vlastné rozhodnutie“ path (DEV-220), reached
    # without the Manažér typing it.
    if action == "decide":
        pinned = str((proposal.payload or {}).get("decision_key") or "")
        lc = orchestrator._latest_consultation(db, version_id)
        open_keys = {d.get("key") for d in (lc[0].get("decisions") or [])} if lc is not None else set()
        if not pinned or pinned not in open_keys:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "Rozhodnutie, ku ktorému bol návrh napísaný, už na tejto stavbe otvorené nie je — "
                    "návrh sa neodoslal. Nechaj si pripraviť nový k aktuálnej otázke."
                ),
            )
        action_payload: dict[str, Any] = {"decision_key": pinned, "free_text": text}
    else:
        # The payload key each verb reads (orchestrator.apply_action): ``uprav`` takes a comment, the other two
        # take text. One mapping, in one place — the FE never composes engine payloads.
        action_payload = {"comment": text} if action == "uprav" else {"text": text}

    def _mark_sent(_state: PipelineState) -> None:
        sent = db.execute(
            select(PipelineMessage)
            .where(PipelineMessage.version_id == version_id, PipelineMessage.author == "manazer")
            .order_by(PipelineMessage.seq.desc())
            .limit(1)
        ).scalar_one_or_none()
        if sent is not None:
            # Provenance ON the message that actually went out: this is Dedo's finding, sent by the
            # Manažér, and here is what Dedo originally wrote (which differs whenever he edited it).
            sent.payload = {
                **(sent.payload or {}),
                "dedo_proposal_origin": {
                    "proposal_message_id": str(proposal.id),
                    "original_content": proposal.content,
                    "proposed_action": action,
                },
            }
        dedo_message_service.resolve_proposal(
            db,
            proposal,
            resolution="sent",
            sent_text=text,
            sent_action=action,
            sent_message_id=sent.id if sent is not None else None,
        )

    await _apply_and_publish(db, version_id, action, action_payload, on_applied=_mark_sent, acting_user=current_user)
    logger.info("Dedo proposal %s sent by %s as %r on version %s", proposal.id, current_user.id, action, version_id)
    return _board(db, version_id)


@router.post("/{version_id}/dedo-proposal/reject", response_model=PipelineBoardRead)
def reject_dedo_proposal(
    version_id: uuid.UUID,
    body: DedoProposalRejectRequest,
    current_user: User = Depends(require_shu_or_above),
    db: Session = Depends(get_db),
) -> PipelineBoardRead:
    """Decline the technical team's finding (ICCINT-24) — the Manažér is not obliged to forward it.

    Nothing is sent and no turn runs; the proposal is archived, so the bar disappears and never re-offers
    it. The row (and Dedo's wording) stays in the log, marked ``rejected`` — a declined finding is part of
    the record, not something that quietly never existed.

    THE ONE HE DECLINED IS THE ONE THAT GETS DECLINED. ``body.message_id`` names it, for the same reason
    the send does (audit 2026-08-23, finding 1): re-resolving "the open proposal" at click time declined
    whatever had arrived most recently — a finding he had never read — while the one he actually rejected
    stayed open and came back at him as if new. A proposal that is no longer open is a 409 with the reason,
    not a silent substitution.
    """
    authz.assert_version_access(db, current_user, version_id)
    proposal = _proposal_he_decided_about(db, version_id, body.message_id, verb="odmietnuť")
    dedo_message_service.resolve_proposal(db, proposal, resolution="rejected")
    db.commit()
    logger.info("Dedo proposal %s rejected by %s (version %s)", proposal.id, current_user.id, version_id)
    return _board(db, version_id)


@router.post("/{version_id}/relay", response_model=PipelineRelayResponse)
async def post_relay(
    version_id: uuid.UUID,
    payload: PipelineRelayRequest,
    current_user: User = Depends(require_shu_or_above),
    db: Session = Depends(get_db),
) -> PipelineRelayResponse:
    """Relay a Manažér message to the AI Agent as the engine's next turn (CR-V2-015 / SPIKE-IO Model B).

    This is the canonical Manažér→AI-Agent channel for the read-only AI Agent tab: the message is RELAYED
    by the engine (the sole writer to the warm ``claude`` session) as the next ``--resume`` turn — it is
    NEVER keystroked into the PTY (no concurrent second writer). When a turn is in flight the message is
    enqueued behind it (``deferred=True``) and the in-flight dispatch drains it next; when the build is
    settled it dispatches immediately as an ``ask``/``answer`` turn and we schedule the background run."""
    authz.assert_version_access(db, current_user, version_id)

    pre_ids = {
        row for row in db.execute(select(PipelineMessage.id).where(PipelineMessage.version_id == version_id)).scalars()
    }
    slug, stored = _stored_screenshots(db, version_id, [one.model_dump() for one in payload.images])
    try:
        result = await orchestrator.relay_manazer_message(db, version_id=version_id, text=payload.text)
    except OrchestratorError as exc:
        db.rollback()
        conversation_images.discard(slug, version_id, stored)
        raise _map_orch_error(db, version_id, exc) from exc
    _pin_screenshots(db, version_id, pre_ids, slug, stored)
    db.commit()
    db.refresh(result.state)

    new_msgs = [m for m in _recent_messages(db, version_id, 200) if m.id not in pre_ids]
    await registry.broadcast(
        version_id,
        {"type": "state_changed", "state": action_labels_service.read_state(db, result.state).model_dump(mode="json")},
    )
    for m in new_msgs:
        await registry.broadcast(
            version_id,
            {"type": "message_added", "message": PipelineMessageRead.model_validate(m).model_dump(mode="json")},
        )

    # Dispatched-now (settled build) → run the relay turn in the background, exactly like ``post_action``.
    # Deferred (in-flight) → the running dispatch drains the queue itself; do NOT schedule a second loop.
    if not result.deferred and result.state.status == "agent_working":
        directive = orchestrator.dispatch_directive(
            db, version_id, result.action or "ask", {"text": payload.text}, result.state.current_stage
        )
        pipeline_runner.schedule_dispatch(version_id, directive)

    return PipelineRelayResponse(deferred=result.deferred, board=_board(db, version_id))


async def _apply_ws_presence_frame(version_id: uuid.UUID, websocket: WebSocket, raw: str) -> None:
    """Act on an inbound board-WS frame (E6, CR-NS-038). The ONLY actionable frame is the presence
    annotation ``{"type":"presence","away":<bool>}`` → :meth:`registry.set_away`; any other or
    malformed frame is ignored SILENTLY. Never raises — the caller's loop must keep draining so a
    real ``WebSocketDisconnect`` still surfaces."""
    try:
        msg = json.loads(raw)
    except (ValueError, TypeError):
        return  # non-JSON frame — ignore
    # A presence frame is acted on ONLY when well-formed: type "presence" + an explicit BOOL `away`.
    # A frame missing/with a non-bool `away` is malformed → ignored (don't coerce None→False, which
    # would silently clear "away" off a bad frame).
    if isinstance(msg, dict) and msg.get("type") == "presence" and isinstance(msg.get("away"), bool):
        await registry.set_away(version_id, websocket, msg["away"])


@router.websocket("/ws/{version_id}")
async def pipeline_ws(
    websocket: WebSocket,
    version_id: uuid.UUID,
    token: str = Query(...),
) -> None:
    """Live board feed for a version. The connection doubles as the §9 presence.

    Two different refusals, deliberately handled differently:

    * **No / bad token** — rejected BEFORE ``accept()``. An unauthenticated client never gets an
      open socket; that is the property ``test_ws_bad_token_closes_4003`` defends.
    * **Authenticated but not permitted** — ``accept()`` FIRST, then close with 4003. Closing before
      accept makes Starlette reject the handshake, and the browser then reports a plain abnormal
      closure (1006) and never sees the code. That is why a Medior opening someone else's project
      saw a calm empty board while the socket retried forever against a door that will never open:
      the frontend keys its permanent-refusal latch on 4003, which could not arrive.
    """
    db = SessionLocal()
    try:
        user = verify_ws_token(token, db)
        if user is None:
            await websocket.close(code=4003)  # forbidden
            return
        # Authenticated → open the socket, so every refusal below reaches the client AS A CODE.
        await websocket.accept()
        # v4.0.35: owner-or-admin for THIS version's project (ri/ha see all; a Junior only their own).
        version = db.get(Version, version_id)
        if version is None:
            await websocket.close(code=4004)  # not found
            return
        project = db.get(Project, version.project_id)
        if project is None or not authz.is_owner_or_admin(user, project.created_by):
            await websocket.close(code=4003)  # forbidden
            return
        snapshot = _board(db, version_id).model_dump(mode="json")
    finally:
        db.close()

    await registry.connect(version_id, websocket, user.id)
    try:
        # DEV-544: with the run as far as it went — a screen that switched here sees what the agent did meanwhile.
        await websocket.send_json(registry.snapshot_frame(version_id, snapshot))
        # Actions flow through POST. Inbound frames carry only the E6 presence annotation
        # (CR-NS-038) — handled silently; the loop still drains to detect disconnect, exactly as before.
        while True:
            await _apply_ws_presence_frame(version_id, websocket, await websocket.receive_text())
    except WebSocketDisconnect:
        pass
    finally:
        await registry.disconnect(version_id, websocket)
