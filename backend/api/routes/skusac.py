"""Tester UAT on the UAT page: start a run of a version at a customer, follow it, stop it, see its evidence (DEV-980).

The run belongs to the customer's project: whoever may operate the project starts, follows and stops it (the same check
as the acceptance). A UAT tester does not get these routes — which routes a tester may use is the Director's decision
(DEV-769).

DEV-1112 — the queue of the whole cockpit for the indicator in the top bar: every signed-in person sees how many runs go
and wait (a run of a project the person has no access to only as „beh iného projektu“); only the admin changes the order
of the waiting runs.
"""

from __future__ import annotations

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.core import authz
from backend.core.offload import run_blocking
from backend.core.security import get_current_user, require_shu_or_above
from backend.db.models.cockpit_fault import CockpitFault
from backend.db.models.customers import Customer
from backend.db.models.foundation import User
from backend.db.models.skusac import FOR_COCKPIT, HUMAN, QUEUED, SkusacResult, SkusacRun
from backend.db.models.versions import Version
from backend.db.session import get_db
from backend.schemas.skusac import (
    SkusacCockpitFix,
    SkusacComeBackRead,
    SkusacQueueOrder,
    SkusacQueueRead,
    SkusacQueueRunRead,
    SkusacResultRead,
    SkusacRunRead,
    SkusacStart,
    SkusacStepRead,
)
from backend.services import system_setting, uat_checks, vendor_report
from backend.services.people import person_name
from backend.services.skusac import runner, tools

router = APIRouter()

#: The steps a run read carries — enough to follow, not the whole history.
STEPS_SHOWN = 20
_PREPARE_CAP_S = 120.0


def _version(db: Session, customer: Customer, version_number: str) -> Version:
    version = db.scalar(
        select(Version).where(Version.project_id == customer.project_id, Version.version_number == version_number)
    )
    if version is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Verzia {version_number} sa nenašla.")
    return version


def _result_read(row, fixes: Optional[dict[str, CockpitFault]] = None) -> SkusacResultRead:
    """A card's result; DEV-1129 — the kind of reason of a card for a person in the Manažér's words; DEV-1385 — and
    whether it waits for a new version of NEX Studio Visual rather than a person; DEV-1395 — which version fixes it
    and whether it came (*fixes* — :func:`vendor_report.fixes_of_cards` of the run)."""
    fields = dict(row)
    reason = fields.pop("reason", None)
    for_cockpit = fields.get("outcome") == HUMAN and reason in FOR_COCKPIT
    fix = (fixes or {}).get(fields.get("item", "")) if for_cockpit else None
    return SkusacResultRead(
        **fields,
        reason_said=tools.REASON_SAID.get(reason) if reason else None,
        for_cockpit=for_cockpit,
        cockpit_fix=SkusacCockpitFix(version=fix.fix_version, released=fix.fix_released_at is not None)
        if fix is not None
        else None,
    )


def run_read(db: Session, run: SkusacRun, viewer: Optional[User] = None) -> SkusacRunRead:
    """The run as the UAT page reads it; *viewer* — who reads it: a run it waits for of a project the viewer has no
    access to is not named (DEV-1112)."""
    version = db.get(Version, run.version_id)
    place, waits_for = None, None
    if run.status == QUEUED:
        found = runner.queue(db)
        waiting = found.place_of(run.id)
        # A run the queue lets in now no longer waits — the page says it prepares its cards.
        if waiting is not None and waiting[1] is not None:
            place, wait = waiting
            waits_for = runner.wait_said(db, run, wait, viewer, found)
    results = db.execute(
        select(
            SkusacResult.id,
            SkusacResult.item,
            SkusacResult.outcome,
            SkusacResult.said,
            SkusacResult.quote,
            SkusacResult.url,
            SkusacResult.screenshot.isnot(None).label("has_screenshot"),
            SkusacResult.steps,
            SkusacResult.seconds,
            SkusacResult.ticket,
            SkusacResult.ticket_error,
            SkusacResult.reason,
            SkusacResult.created_at,
        )
        .where(SkusacResult.run_id == run.id)
        .order_by(SkusacResult.created_at)
    ).all()
    # DEV-1395 — the version of NEX Studio Visual that fixes a card Tester cannot do yet, read once for the run.
    left = [row.item for row in results if row.outcome == HUMAN and row.reason in FOR_COCKPIT]
    fixes = vendor_report.fixes_of_cards(db, run.version_id, left) if left else {}
    return SkusacRunRead(
        id=run.id,
        customer_id=run.customer_id,
        version_number=version.version_number,
        status=run.status,
        cards=list(run.cards or []),
        current=run.current,
        started_by=person_name(db.get(User, run.started_by)) if run.started_by else None,
        error=run.error,
        created_at=run.created_at,
        started_at=run.started_at,
        finished_at=run.finished_at,
        runs_at_once=system_setting.get_int(db, runner.MAX_RUNS_KEY) if run.status == QUEUED else None,  # DEV-999
        queue_place=place,
        waits_for=waits_for,
        steps=[SkusacStepRead(**step) for step in (run.steps or [])[-STEPS_SHOWN:]],
        results=[_result_read(row._mapping, fixes) for row in results],
        come_backs=sorted(
            (
                SkusacComeBackRead(card=c["card"], at=c["at"], check=c["check"], times=c.get("times", 1))
                for c in run.come_backs or []
            ),
            key=lambda c: c.at,
        ),
        left=uat_checks.still_to_try(list(run.cards or []), {row.item for row in results}, run.status),
    )


@router.post("/customers/{customer_id}/skusac", response_model=SkusacRunRead, status_code=status.HTTP_201_CREATED)
async def start_skusac(
    customer_id: UUID,
    payload: SkusacStart,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_shu_or_above),
) -> SkusacRunRead:
    """Start Tester UAT over the cards of ``version_number`` in this customer's UAT."""
    customer = authz.assert_customer_access(db, current_user, customer_id)
    version = _version(db, customer, payload.version_number)
    try:
        run = await run_blocking(runner.prepare, db, customer, version, current_user, cap=_PREPARE_CAP_S)
    except runner.SkusacRefused as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    runner.launch(run.id)
    return run_read(db, run, current_user)


@router.get("/customers/{customer_id}/skusac", response_model=Optional[SkusacRunRead])
def latest_skusac(
    customer_id: UUID,
    version: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Optional[SkusacRunRead]:
    """The latest run of Tester UAT over ``version`` at this customer — ``null`` before the first."""
    customer = authz.assert_customer_access(db, current_user, customer_id)
    row = _version(db, customer, version)
    run = db.scalar(
        select(SkusacRun)
        .where(SkusacRun.customer_id == customer.id, SkusacRun.version_id == row.id)
        .order_by(SkusacRun.created_at.desc())
        .limit(1)
    )
    return run_read(db, run, current_user) if run is not None else None


def _run_of_customer(db: Session, user: User, run_id: UUID) -> SkusacRun:
    run = db.get(SkusacRun, run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Beh Testera sa nenašiel.")
    authz.assert_customer_access(db, user, run.customer_id)
    return run


@router.post("/skusac/runs/{run_id}/stop", response_model=SkusacRunRead)
async def stop_skusac(
    run_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_shu_or_above),
) -> SkusacRunRead:
    """Stop a run — the card being tried ends unfinished; the results of the cards before it stay."""
    run = _run_of_customer(db, current_user, run_id)
    if not await runner.stop(run.id):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Beh Testera už nebeží.")
    db.refresh(run)
    return run_read(db, run, current_user)


@router.get("/skusac/results/{result_id}/screenshot")
def skusac_screenshot(
    result_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    """The screenshot that is the evidence of a card's result."""
    result = db.get(SkusacResult, result_id)
    if result is None or result.screenshot is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Snímka sa nenašla.")
    _run_of_customer(db, current_user, result.run_id)
    return Response(
        content=result.screenshot, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"}
    )


# --- DEV-1112: the queue of the whole cockpit ------------------------------------------------------------------------

#: DEV-1112 — the Director 30.12.2026: „Nie, poradie môže meniť len admin“.
ONLY_ADMIN_REORDERS = "Poradie čakajúcich behov Testera mení len admin."


def queue_read(db: Session, viewer: User) -> SkusacQueueRead:
    found = runner.queue(db)
    done = dict(
        db.execute(
            select(SkusacResult.run_id, func.count())
            .where(SkusacResult.run_id.in_([run.id for run in found.going]))
            .group_by(SkusacResult.run_id)
        ).all()
    )

    def shown(run: SkusacRun, **extra) -> SkusacQueueRunRead:
        project = runner.project_of(db, run)
        if not runner.sees(viewer, project):
            return SkusacQueueRunRead(visible=False, place=extra.get("place"))
        return SkusacQueueRunRead(
            visible=True,
            id=run.id,
            project_name=project.name,
            customer_name=db.get(Customer, run.customer_id).name,
            version_number=db.get(Version, run.version_id).version_number,
            started_by=person_name(db.get(User, run.started_by)) if run.started_by else None,
            **extra,
        )

    def card(run: SkusacRun) -> Optional[int]:
        total = len(run.cards or [])
        return min(done.get(run.id, 0) + 1, total) if run.current else None

    return SkusacQueueRead(
        going=[
            shown(run, since=run.started_at or run.created_at, card=card(run), cards=len(run.cards or []))
            for run in found.going
        ],
        waiting=[
            shown(run, since=run.created_at, place=place, waits_for=runner.wait_said(db, run, wait, viewer, found))
            for place, (run, wait) in enumerate(found.waiting, 1)
        ],
        runs_at_once=found.limit,
        can_reorder=authz.is_admin(viewer),
    )


@router.get("/skusac/queue", response_model=SkusacQueueRead)
def skusac_queue(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)) -> SkusacQueueRead:
    """DEV-1112 — the runs of Tester UAT going and waiting in the whole NEX Studio Visual, the waiting in their order,
    each with why it waits."""
    return queue_read(db, current_user)


@router.put("/skusac/queue", response_model=SkusacQueueRead)
async def reorder_skusac_queue(
    payload: SkusacQueueOrder,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> SkusacQueueRead:
    """DEV-1112 — the admin's order of the waiting runs; the queue starts them in it.

    **403** — not the admin. **409** — the order does not name exactly the runs waiting now; nothing is changed."""
    if not authz.is_admin(current_user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=ONLY_ADMIN_REORDERS)
    try:
        runner.reorder(db, payload.order)
    except runner.SkusacRefused as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    await runner.reordered()
    return queue_read(db, current_user)
