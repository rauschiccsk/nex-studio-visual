"""REST router for :class:`~backend.db.models.versions.Version`.

Implements DESIGN.md §2.6 *Version Management* — the release-version
container that groups Epics and Bugs targeted at a specific release of a
project. The endpoint set deliberately straddles two URL families
(``/projects/{project_id}/versions`` for project-scoped operations and
``/versions/{version_id}`` for version-scoped operations), so the router
is mounted with the bare ``/api/v1`` prefix in :mod:`backend.main` rather
than a single resource prefix:

* ``GET    /projects/{project_id}/versions`` → list every version of a
  project, the newest version number first, compared as numbers (DESIGN.md §2.6 ``GET
  /projects/{id}/versions``). Each row carries the
  ``epic_count`` / ``epics_done`` aggregates that drive
  the ``VersionsPage`` UI cards. Authenticated users only.
* ``POST   /projects/{project_id}/version-proposal`` → the cockpit's proposal of the new version from the tickets
  the person marked (DEV-1329); ``POST /projects/{project_id}/versions/found-proposed`` founds it — the only door
  „Nová verzia“ founds a version or a fast fix through. Status defaults to ``planned`` (DESIGN.md §4.0 Rule 1).
* ``GET    /versions/{version_id}`` → version detail with all EPICs and
  BUGs eagerly loaded for the ``VersionDetailPage`` UI. Authenticated
  users only.
* ``PATCH  /versions/{version_id}`` → partial update of mutable fields.
  ``ri`` role only.

v4.0.35 (project-ownership authorization): the per-route role annotations
above are superseded — EVERY endpoint here now floors at any authenticated
user (``require_shu_or_above``) and is additionally gated by ownership
(:mod:`backend.core.authz`). A Junior (``shu``) may list / read / create /
patch / release / reset a version ONLY for a project they own
(``Project.created_by == self``); privileged leads (``ri`` / ``ha``) may
touch every project. The "Authenticated users only" / "``ri`` role only"
notes above are retained only as pre-4.0.35 history.

All endpoints are synchronous ``def`` — pg8000 is a synchronous driver
and FastAPI dispatches sync endpoints to a thread pool automatically.
The router delegates every persistence operation to
:mod:`backend.services.version` and handles ``commit`` / ``rollback``
itself so the service layer stays transaction-agnostic.

The router is *prefix-less*; the mount prefix (``/api/v1``) is applied
in ``backend/main.py`` via ``app.include_router(versions_router,
prefix="/api/v1")``.
"""

from __future__ import annotations

import re
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core import authz
from backend.core.errors import http_error
from backend.core.offload import BlockingWorkTimedOut, run_blocking
from backend.core.security import get_current_user, require_shu_or_above
from backend.db.models.foundation import User
from backend.db.models.projects import Project
from backend.db.models.tasks import Epic, Feat, Task
from backend.db.models.versions import VERSION_NUMBER_PATTERN, VERSION_NUMBER_RULE, Version
from backend.db.session import get_db
from backend.schemas.plane_tickets import VersionTicketRead
from backend.schemas.version import (
    ProposalNote,
    ProposedKind,
    ProposedNumber,
    ProposedUpgrade,
    ProposedWorkKind,
    VersionCancelled,
    VersionFounded,
    VersionFoundProposed,
    VersionOverride,
    VersionProposalAsk,
    VersionProposalRead,
    VersionProposalRecord,
    VersionRead,
    VersionTicketItem,
    VersionUpdate,
)
from backend.services import (
    build_forecast,
    conversation_images,
    metrics,
    pipeline_metrics,
    pipeline_runner,
    plane_followups,
    plane_tickets,
    project_archive,
    unsaved_work,
    version_cancel,
    version_founding,
    version_tickets,
)
from backend.services import delivery_statement as statements
from backend.services import version as version_service
from backend.services import version_proposal as proposal_rule
from backend.services.plane_gateway import PlaneError

router = APIRouter(tags=["Versions"])

# Match the canonical ``[<uuid>, <uuid>, ...]`` payload that
# :func:`backend.services.version.release` embeds in its blocking-EPICs
# ``ValueError`` message. Keeps the router free of direct DB queries
# while still surfacing structured IDs in the 422 response.
_BLOCKING_IDS_RE = re.compile(r"\[([^\]]*)\]")

#: Číslo verzie je súčasťou názvu priečinka na disku. Tvar sa preto overuje TU, na vstupe — nie až
#: v službe, kde by z neho bola len záhadná cesta. (Únik zo stromu projektu blokuje aj
#: ``version._zadanie_paths``; toto je prvá z tých dvoch obrán, nie jediná.)


# ---------------------------------------------------------------------------
# Project-scoped endpoints
# ---------------------------------------------------------------------------


def _put_picked_tickets(
    db: Session, project: Project, version: Version, ticket_ids: list[str], user: User
) -> list[VersionTicketRead]:
    """DEV-1109 — the tickets picked on „Nová verzia“ go into the version being founded, as „Zaradiť do verzie“ puts
    them (DEV-455); a refused one is the founding's refusal — the caller rolls back and nothing is founded.

    Plane is asked only when a ticket was picked: a version without tickets is founded as before, Plane or not.
    """
    if not ticket_ids:
        return []
    try:
        assigned = version_tickets.assign_all(db, plane_tickets.gateway(), project, version, ticket_ids, user)
    except version_tickets.TicketRefused as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except PlaneError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    return [
        VersionTicketRead(
            issue_id=link.plane_issue_id,
            identifier=link.plane_identifier,
            version_number=version.version_number,
            plane_warning=warning,
        )
        for link, warning in assigned
    ]


@router.get(
    "/projects/{project_id}/versions",
    response_model=list[VersionRead],
)
def list_versions(
    project_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[VersionRead]:
    """Return every version belonging to ``project_id``.

    Results put the newest version number first, compared as numbers
    (DEV-169: 1.10.0 above 1.9.0, v1.0.0 below 1.1.0) and each row carries the ``epic_count`` / ``epics_done``
    aggregates the ``VersionsPage`` UI cards consume —
    see DESIGN.md §2.6 ``GET /projects/{id}/versions``.

    No pagination envelope: the version list per project is bounded by
    business reality (single-digit to low-double-digit counts) and the
    UI renders the entire collection at once.

    v4.0.35: owner-or-admin — a Junior (``shu``) sees only their OWN
    project's versions; ri/ha see every project.
    """
    authz.assert_project_id_access(db, current_user, project_id)
    rows = version_service.list_versions(db, project_id)
    return [VersionRead.model_validate(row) for row in rows]


def _asked(payload: VersionProposalAsk) -> version_founding.Asked:
    return version_founding.Asked(
        ticket_ids=list(dict.fromkeys(payload.ticket_ids)),
        intent=payload.intent,
        major=payload.major,
        accepted=payload.accepted_upgrades,
    )


def _number_read(number: Optional[proposal_rule.Proposed]) -> Optional[ProposedNumber]:
    return None if number is None else ProposedNumber(value=number.value, reason=number.reason)


def _proposal_read(proposed: version_founding.Proposed) -> VersionProposalRead:
    proposal = proposed.proposal
    return VersionProposalRead(
        kind=ProposedKind(value=proposal.kind.value, reason=proposal.kind.reason),
        version_number=ProposedNumber(value=proposal.version_number.value, reason=proposal.version_number.reason),
        work_kind=ProposedWorkKind(value=proposal.work_kind.value, reason=proposal.work_kind.reason),
        upgrades=[
            ProposedUpgrade(
                package=u.package,
                label=u.label,
                current=u.current,
                target=u.target,
                changes_behavior=u.changes_behavior,
                accepted=u.accepted,
                reason=u.reason,
                demands_app_work=u.demands_app_work,
                **proposed.release_notes[u.package],
            )
            for u in proposal.upgrades
        ],
        notes=[ProposalNote(identifier=n.identifier, text=n.text) for n in proposal.notes],
        regular_number=_number_read(proposal.numbers[proposal_rule.REGULAR]),
        fast_fix_number=_number_read(proposal.numbers[proposal_rule.FAST_FIX]),
        meanings=proposal_rule.KIND_MEANINGS,
    )


@router.post("/projects/{project_id}/version-proposal", response_model=VersionProposalRead)
def propose_version(
    project_id: UUID,
    payload: VersionProposalAsk,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_shu_or_above),
) -> VersionProposalRead:
    """DEV-1329 — what the cockpit proposes for the tickets the person marked (and his intent): the kind, the number,
    the work kind and the upgrades, each with its reason (``version_proposal``). Director 01.01.2027: „Používateľ označí
    čo chce urobiť a kokpit sám navrhne či to bude riadna alebo rýchla oprava.“ Nothing is founded or changed."""
    project = authz.assert_project_id_access(db, current_user, project_id)
    refused = project_archive.work_refusal(project)
    if refused:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=refused)
    try:
        proposed = version_founding.propose(db, project, _asked(payload))
    except PlaneError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    return _proposal_read(proposed)


def _clash_detail(clash: version_service.ZadanieWouldBeOverwritten) -> dict:
    """ICCINT-71: 409 with the existing text IN the answer, not a description of it — the cockpit shows it."""
    return {
        "message": (
            f"Pre túto verziu už zadanie existuje ({len(clash.existing.splitlines())} riadkov, "
            f"{clash.rel_path}). Neprepísal som ho. Pozri, čo v ňom je, a rozhodni sa: doplniť, "
            "alebo nahradiť."
        ),
        "existing": clash.existing,
        "relative_path": clash.rel_path,
    }


@router.post(
    "/projects/{project_id}/versions/found-proposed",
    response_model=VersionFounded,
    status_code=status.HTTP_201_CREATED,
)
def found_proposed_version(
    project_id: UUID,
    payload: VersionFoundProposed,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_shu_or_above),
) -> VersionFounded:
    """DEV-1329 — „Potvrdiť a založiť“: the proposal confirmed with one click. The server computes the proposal again,
    refuses a changed field without its reason, takes the upgrades marked (the same acceptance as the upgrade buttons),
    founds a regular version or a fast fix by their own paths with the picked tickets (DEV-1109), writes the Zadanie of
    a regular version and records what was proposed, chosen and why. An upgrade that fails, a refused ticket or a
    Zadanie that would overwrite a different one (409 with its text, ICCINT-71) founds nothing. A regular version is
    started by the screen (``POST /pipeline/{id}/action`` ``start``); a fast fix waits for more tickets on its page."""
    project = authz.assert_project_id_access(db, current_user, project_id)
    # DEV-703: nothing is founded on an archived project; DEV-175: a version is founded only over saved work.
    refused = project_archive.work_refusal(project) or unsaved_work.refusal(project.id, project.source_path)
    if refused:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=refused)
    tickets: list[VersionTicketRead] = []

    def put(version: Version, ticket_ids: list[str]) -> None:
        tickets.extend(_put_picked_tickets(db, project, version, ticket_ids, current_user))

    confirmed = version_founding.Confirmed(
        asked=_asked(payload),
        chosen=proposal_rule.Choice(
            kind=payload.chosen.kind,
            version_number=payload.chosen.version_number.strip(),
            work_kind=payload.chosen.work_kind,
        ),
        reasons=payload.reasons,
        name=(payload.name or "").strip() or None,
        target_date=payload.target_date,
        replace_existing=payload.replace_existing,
        based_on=payload.based_on,
    )
    try:
        founded = version_founding.found(db, project, current_user, confirmed, put)
        db.commit()
    except version_founding.FoundingRefused as exc:
        db.rollback()
        detail = exc.detail
        if isinstance(detail, version_service.ZadanieWouldBeOverwritten):
            detail = _clash_detail(detail)
        raise HTTPException(
            status_code=exc.status_code, detail=detail if isinstance(detail, dict) else str(detail)
        ) from exc
    except PlaneError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    except HTTPException:
        db.rollback()
        raise
    except ValueError as exc:
        db.rollback()
        raise http_error(exc, default=status.HTTP_400_BAD_REQUEST) from exc
    version = founded.version
    db.refresh(version)
    return VersionFounded.model_validate(version).model_copy(update={"tickets": tickets})


# ---------------------------------------------------------------------------
# Version-scoped endpoints
# ---------------------------------------------------------------------------


@router.get(
    "/versions/{version_id}",
    response_model=VersionRead,
)
def get_version(
    version_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> VersionRead:
    """Return a single version by primary key.

    The service eagerly loads ``epics`` via ``selectinload``
    so the ``VersionDetailPage`` UI can render the EPIC groups
    without an N+1 round-trip — see DESIGN.md §2.6 ``GET /versions/{id}``.

    v4.0.35: owner-or-admin — a Junior may read only their OWN
    project's version.
    """
    authz.assert_version_access(db, current_user, version_id)
    try:
        version = version_service.get_by_id(db, version_id)
    except ValueError as exc:
        raise http_error(exc) from exc
    # DEV-492: the page offers „Zrušiť verziu“ exactly when the route takes it — the same function decides both.
    refused = version_cancel.refusal_of(db, version)
    return VersionRead.model_validate(version).model_copy(
        update={"cancellable": refused is None, "cancel_refusal": refused}
    )


@router.get("/versions/{version_id}/proposal", response_model=Optional[VersionProposalRecord])
def get_version_proposal(
    version_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Optional[VersionProposalRecord]:
    """DEV-1329 — what the version was founded with and every field the person changed from the cockpit's proposal,
    with his reason; ``null`` for a version founded another way (before DEV-1329, a brief, a fast fix moved on)."""
    authz.assert_version_access(db, current_user, version_id)
    row = version_founding.recorded(db, version_id)
    if row is None:
        return None
    return VersionProposalRecord(
        chosen=row.chosen, overrides=[VersionOverride(**o) for o in row.overrides or []], created_at=row.created_at
    )


@router.get("/versions/{version_id}/tickets", response_model=list[VersionTicketItem])
def list_version_tickets(
    version_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[VersionTicketItem]:
    """DEV-492 — the tickets the version solves, in the order they were put in (a fast fix starts from them)."""
    authz.assert_version_access(db, current_user, version_id)
    return [
        VersionTicketItem(identifier=t.plane_identifier, title=t.title, url=t.plane_url)
        for t in version_tickets.for_version(db, version_id)
    ]


@router.delete("/versions/{version_id}", response_model=VersionCancelled)
async def cancel_version(
    version_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_shu_or_above),
) -> VersionCancelled:
    """DEV-491, DEV-492 — „Zrušiť verziu“: a version that did nothing yet goes away whole and frees its number.

    Refused in words (409) when it started (a fast fix past Príprava or on a turn). Its tickets go back to Todo with a
    comment; when Plane does not follow, the version is cancelled anyway and the sentence says so.
    """
    authz.assert_version_access(db, current_user, version_id)
    version = db.get(Version, version_id)
    if not await pipeline_runner.idle_within(version_id, pipeline_runner.SETTLE_GRACE_SECONDS):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=version_cancel.CANCEL_AGENT_WORKING.format(number=version.version_number),
        )
    slug = conversation_images.slug_of(db, version_id)
    try:
        cancelled = version_cancel.cancel(db, version_id)
    except version_cancel.CancelRefused as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    db.commit()
    # DEV-534: the screenshots pasted into its conversation go with it.
    conversation_images.remove_version(slug, version_id)
    # DEV-1384: a ticket with steps kept in Plane takes its own after them; what Plane refuses for its load is kept.
    moved = [t.issue_id for t in cancelled.tickets] + (
        [cancelled.started_from.issue_id] if cancelled.started_from else []
    )
    held = frozenset(issue_id for issue_id in moved if plane_followups.waiting(db, issue_id))
    try:
        given = await run_blocking(
            version_cancel.give_tickets_back,
            plane_tickets.gateway,
            cancelled,
            plane_tickets.person(current_user),
            held,
            cap=60,
        )
    except BlockingWorkTimedOut:
        plane_warning = "Verzia je zrušená, ale Plane do minúty neodpovedal — tikety sa do Todo nevrátili."
    else:
        plane_warning = given.warning
        for issue_id, identifier, steps in given.left:
            plane_followups.keep(db, issue_id, identifier, steps)
        db.commit()
    return VersionCancelled(version_number=cancelled.version_number, plane_warning=plane_warning)


@router.patch(
    "/versions/{version_id}",
    response_model=VersionRead,
)
def update_version(
    version_id: UUID,
    payload: VersionUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_shu_or_above),
) -> VersionRead:
    """Partially update a version's mutable fields.

    Allowed fields: ``version_number``, ``name``, ``status``,
    ``description``, ``target_date``, ``release_date``. ``id``,
    ``project_id`` and ``created_at`` are immutable; ``updated_at`` is
    refreshed by the ORM ``onupdate=func.now()`` trigger.

    v4.0.35: owner-or-admin — a Junior may patch only their OWN
    project's version; ri/ha may patch any.

    .. note::

       This endpoint is **not** how a version is released — the first
       PROD deploy releases it
       (:func:`backend.services.deploy._graduate_version_in_place`). Patching
       ``status = 'released'`` here is reserved for backfill / correction
       flows.
    """
    authz.assert_version_access(db, current_user, version_id)
    try:
        version = version_service.update(db, version_id, payload)
        db.commit()
    except ValueError as exc:
        db.rollback()
        raise http_error(exc) from exc
    db.refresh(version)
    return VersionRead.model_validate(version)


class _TaskPlanForecast(BaseModel):
    """DEV-210 — how long the agent will work on the plan's tasks, as the screen says it (``build_forecast``)."""

    #: „asi 1 h 10 min ± 30 %“ — or, once every task is done, „1 h 5 min (namerané)“
    text: str
    #: „zostáva asi 40 min“ while the build is under way; ``None`` before its first task and after its last
    remaining_text: Optional[str] = None


class _TaskPlanResponse(BaseModel):
    """Response for GET /versions/{version_id}/task-plan."""

    plan: list[dict]
    epic_count: int
    feat_count: int
    task_count: int
    #: DEV-75 — the billing category of a task without its own (``bug`` / ``request``); ``None`` while the version's
    #: work kind is undecided.
    billing_default: Optional[str] = None
    #: DEV-210 — ``None`` when there is nothing measured to go by yet.
    forecast: Optional[_TaskPlanForecast] = None


@router.get(
    "/versions/{version_id}/task-plan",
    response_model=_TaskPlanResponse,
)
def get_task_plan(
    version_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> _TaskPlanResponse:
    """Return the existing task plan (EPICs → Feats → Tasks) for a version.

    Returns an empty plan (``epic_count=0``) when no EPICs exist yet.

    v4.0.35: owner-or-admin — a Junior may read only their OWN
    project's task plan.
    """
    authz.assert_version_access(db, current_user, version_id)
    epics = db.execute(select(Epic).where(Epic.version_id == version_id).order_by(Epic.number)).scalars().all()

    version = db.get(Version, version_id)
    billing_default = statements.version_category(statements.work_kind(db, version)) if version else None
    if not epics:
        return _TaskPlanResponse(plan=[], epic_count=0, feat_count=0, task_count=0, billing_default=billing_default)

    epic_ids = [e.id for e in epics]
    feats = (
        db.execute(select(Feat).where(Feat.epic_id.in_(epic_ids)).order_by(Feat.epic_id, Feat.number)).scalars().all()
    )

    feat_ids = [f.id for f in feats]
    tasks_all = (
        db.execute(select(Task).where(Task.feat_id.in_(feat_ids)).order_by(Task.feat_id, Task.number)).scalars().all()
        if feat_ids
        else []
    )

    # DEV-49: what the agent spent on each node — the task's own turns, summed up to its FEAT and EPIC.
    pricing = metrics.plan_pricing(db)
    by_task = pipeline_metrics.aggregate_usage_by_task(db, version_id)
    by_feat = {
        str(f.id): metrics.merged([by_task.get(str(t.id)) for t in tasks_all if t.feat_id == f.id]) for f in feats
    }

    tasks_by_feat: dict[str, list[dict]] = {}
    for t in tasks_all:
        tasks_by_feat.setdefault(str(t.feat_id), []).append(
            {
                "id": str(t.id),
                "number": t.number,
                "title": t.title,
                "task_type": t.task_type,
                "status": t.status,
                "priority": t.priority,
                "checklist_type": t.checklist_type,
                "description": t.description,
                # STEP 3 (step3-plan-design.md): the plain-language L2 one-liner for the three-layer rail.
                "plain_description": t.plain_description,
                "spend": metrics.node_spend(pricing, by_task.get(str(t.id))),
                # DEV-75: what its delivered work is billed as; None = the version's (``billing_default``).
                "billing_category": t.billing_category,
            }
        )

    feats_by_epic: dict[str, list[dict]] = {}
    for f in feats:
        feats_by_epic.setdefault(str(f.epic_id), []).append(
            {
                "id": str(f.id),
                "number": f.number,
                "title": f.title,
                "status": f.status,
                # STEP 3: expose the technical description (L3 detail) + the plain-language L2 one-liner.
                "description": f.description,
                "plain_description": f.plain_description,
                "tasks": tasks_by_feat.get(str(f.id), []),
                "spend": metrics.node_spend(pricing, by_feat.get(str(f.id))),
            }
        )

    plan = [
        {
            "id": str(e.id),
            "number": e.number,
            "title": e.title,
            "status": e.status,
            # STEP 3: the Epic's ONLY prose (no technical description column) — the L2 one-liner.
            "plain_description": e.plain_description,
            "feats": feats_by_epic.get(str(e.id), []),
            "spend": metrics.node_spend(
                pricing, metrics.merged([by_feat.get(str(f.id)) for f in feats if f.epic_id == e.id])
            ),
        }
        for e in epics
    ]

    return _TaskPlanResponse(
        plan=plan,
        epic_count=len(epics),
        feat_count=len(feats),
        task_count=len(tasks_all),
        billing_default=billing_default,
        forecast=_forecast(db, version_id, by_task),
    )


def _forecast(db: Session, version_id: UUID, by_task: dict) -> Optional[_TaskPlanForecast]:
    forecast = build_forecast.forecast(db, version_id, by_task=by_task)
    if forecast is None:
        return None
    return _TaskPlanForecast(text=forecast.text, remaining_text=forecast.remaining_text)


class _ZadanieWrite(BaseModel):
    """Request body for ``PUT /versions/{version_id}/zadanie``."""

    #: ICCINT-71: writing over a DIFFERENT Zadanie that is already on disk is a decision, never a side
    #: effect of saving a form. The cockpit sets this only after showing the Manažér what is there.
    replace_existing: bool = False

    #: DEV-40: the text the editor started from. Equal to what is on disk → an edit, saved; different → 409.
    #: ``None`` — the editor never saw the disk — keeps the ICCINT-71 refusal of any different text.
    based_on: Optional[str] = None

    content: str


class _ZadanieWriteResponse(BaseModel):
    """Response for ``PUT /versions/{version_id}/zadanie``."""

    relative_path: str
    status: str


@router.put(
    "/versions/{version_id}/zadanie",
    response_model=_ZadanieWriteResponse,
)
def write_zadanie(
    version_id: UUID,
    payload: _ZadanieWrite,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_shu_or_above),
) -> _ZadanieWriteResponse:
    """Save a version's free-text Zadanie to ``customer-requirements.md`` (CR-V2-024, design §4.3).

    The New-Version flow saves the brief here on "Uložiť Zadanie"; the Príprava phase (CR-V2-010)
    reads exactly this file when the build starts. Create-or-overwrite — the version's spec
    directory is created if it does not yet exist. v4.0.35: owner-or-admin — a Junior may
    write only their OWN project's Zadanie; ri/ha may write any.

    * **404** — the version (or its project) does not exist.
    * **409** — a DIFFERENT Zadanie is already on disk (ICCINT-71); the answer carries it so the cockpit
      can show it. Re-send with ``replace_existing`` once the Manažér has decided.
    """
    authz.assert_version_access(db, current_user, version_id)
    try:
        rel = version_service.write_zadanie(
            db,
            version_id,
            payload.content,
            replace_existing=payload.replace_existing,
            based_on=payload.based_on,
        )
        db.commit()
    except version_service.ZadanieWouldBeOverwritten as clash:
        # ICCINT-71: 409 with the existing text IN the answer, not a description of it. The Manažér saw an
        # empty field over a file with 71 lines and lost a whole zákaznícka špecifikácia; the cure is that
        # he sees what is there before he decides, so the cockpit can offer it instead of guessing.
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=_clash_detail(clash)) from clash
    except ValueError as exc:
        db.rollback()
        raise http_error(exc) from exc
    return _ZadanieWriteResponse(relative_path=rel, status="saved")


class _ZadanieReadResponse(BaseModel):
    """Response for ``GET /versions/{version_id}/zadanie``."""

    content: str


@router.get("/versions/{version_id}/zadanie", response_model=_ZadanieReadResponse)
def read_zadanie(
    version_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> _ZadanieReadResponse:
    """Return a version's saved Zadanie — the ``customer-requirements.md`` content (``""`` if not yet created).

    The version-page editor loads FROM HERE: the saved file is the source of truth, NOT ``Version.description``
    (2026-06-30 fix — loading from ``description`` showed an empty editor on re-open even though the Zadanie was
    saved, and never reflected a Zadanie edited directly on disk). **404** — the version/project does not exist.

    v4.0.35: owner-or-admin — a Junior may read only their OWN project's Zadanie.
    """
    authz.assert_version_access(db, current_user, version_id)
    try:
        content = version_service.read_zadanie(db, version_id)
    except ValueError as exc:
        raise http_error(exc) from exc
    return _ZadanieReadResponse(content=content)


class _VersionSettingsResponse(BaseModel):
    """Odpoveď na ``GET /versions/{version_id}/nastavenia`` (ICCINT-100)."""

    #: Veta, prečo sa číslo verzie už nedá meniť — alebo ``None``, keď sa ešte smie.
    version_number_lock_reason: Optional[str] = None


@router.get("/versions/{version_id}/nastavenia", response_model=_VersionSettingsResponse)
def version_settings(
    version_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> _VersionSettingsResponse:
    """Čo sa na verzii ešte dá meniť (ICCINT-100).

    Číslo verzie nesie priečinok s dokumentmi, takže sa smie meniť len dovtedy, kým podľa neho nič
    nevzniklo. Obrazovka sa spýta sem, aby vedela pole buď povoliť, alebo ho **zamknúť s dôvodom** —
    zamknuté pole bez vysvetlenia je to isté ako pole, ktoré ticho nefunguje.

    Zámok sám vynucuje engine v ``PATCH`` (:func:`version_service.update`); toto je len to, čo o ňom
    obrazovka potrebuje vedieť dopredu, nie obrana.
    """
    authz.assert_version_access(db, current_user, version_id)
    try:
        return _VersionSettingsResponse(
            version_number_lock_reason=version_service.version_number_lock_reason(db, version_id)
        )
    except ValueError as exc:
        raise http_error(exc) from exc


class _ZadaniePeekResponse(BaseModel):
    """Odpoveď na ``GET /projects/{project_id}/zadanie-na-disku``."""

    content: str
    relative_path: str


class _NextVersionNumberResponse(BaseModel):
    version_number: str


@router.get("/projects/{project_id}/versions/next-number", response_model=_NextVersionNumberResponse)
def next_version_number(
    project_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> _NextVersionNumberResponse:
    """The number a new version of the project would get — the cockpit's one rule, asked, not copied (DEV-149).

    The new-version screen computed it itself, the same rule written a second time; on 19.10.2026 both rolled
    1.9.0 to 2.0.0. **404** — the project does not exist.
    """
    authz.assert_project_id_access(db, current_user, project_id)
    return _NextVersionNumberResponse(version_number=version_service.suggest_next_version_number(db, project_id))


@router.get("/projects/{project_id}/zadanie-na-disku", response_model=_ZadaniePeekResponse)
def peek_zadanie(
    project_id: UUID,
    version_number: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> _ZadaniePeekResponse:
    """Čo pre toto číslo verzie na disku už leží — ešte PRED jej založením (ICCINT-90).

    ``GET /versions/{id}/zadanie`` odpovie až vtedy, keď verzia existuje. Kým ju Manažér len zakladá,
    nemá ako tušiť, že v priečinku pripravené Zadanie je — dozvie sa to až pri zrážke, po tom, čo
    napíše vlastný text. Táto cesta mu to povie hneď.

    ``content`` je ``""``, keď súbor neexistuje — to nie je chyba, je to bežný prípad.

    **422** — číslo verzie nemá tvar ``1.2.3``. **404** — projekt neexistuje.
    """
    authz.assert_project_id_access(db, current_user, project_id)
    if not re.fullmatch(VERSION_NUMBER_PATTERN, version_number):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=VERSION_NUMBER_RULE)
    try:
        content, rel = version_service.peek_zadanie(db, project_id, version_number)
    except ValueError as exc:
        raise http_error(exc) from exc
    return _ZadaniePeekResponse(content=content, relative_path=rel)
