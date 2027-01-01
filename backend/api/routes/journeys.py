"""DEV-538 — ``/api/v1/journeys``: Sprievodca's journeys in the cockpit — a new application or a change of one, from
Nápady to PROD. The journey keeps its links; where it stands is read from the cockpit's records on every call."""

from __future__ import annotations

import logging
from dataclasses import asdict
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.core.security import get_current_user, require_shu_or_above
from backend.db.models.foundation import User
from backend.db.models.idea import Idea
from backend.db.models.journeys import KIND_CHANGE_APP, Journey
from backend.db.models.projects import Project
from backend.db.models.versions import Version
from backend.db.session import get_db
from backend.schemas.journeys import (
    JourneyCreate,
    JourneyIdeaLink,
    JourneyRead,
    JourneyStepRead,
    JourneyTargetRead,
    JourneyVersionLink,
)
from backend.services import journeys, plane_tickets, version_tickets
from backend.services.plane_gateway import PlaneError

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Journeys"])


def _read(db: Session, journey: Journey, warnings: list[str] | None = None) -> JourneyRead:
    view = journeys.view_of(db, journey)
    return JourneyRead(
        id=journey.id,
        kind=journey.kind,
        title=view.title,
        steps=[JourneyStepRead(**asdict(step)) for step in view.steps],
        current=view.current,
        sentence=view.sentence,
        waits=view.waits,
        target=JourneyTargetRead(**asdict(view.target)) if view.target else None,
        finished=view.finished,
        idea_id=journey.idea_id,
        project_id=journey.project_id,
        version_id=journey.version_id,
        warnings=warnings or [],
    )


def _journey(db: Session, user: User, journey_id: UUID) -> Journey:
    try:
        return journeys.get_for(db, user, journey_id)
    except journeys.JourneyRefused as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/journeys", response_model=list[JourneyRead])
def list_journeys(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)) -> list[JourneyRead]:
    """The person's journeys still under way — the newest first; one that reached PROD drops out."""
    found = [_read(db, journey) for journey in journeys.open_of(db, current_user)]
    db.commit()
    return [one for one in found if not one.finished]


@router.post("/journeys", response_model=JourneyRead, status_code=status.HTTP_201_CREATED)
def start_journey(
    payload: JourneyCreate, db: Session = Depends(get_db), current_user: User = Depends(require_shu_or_above)
) -> JourneyRead:
    try:
        journey = journeys.start(db, current_user, payload.kind, payload.project_id)
    except journeys.JourneyRefused as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    result = _read(db, journey)
    db.commit()
    return result


@router.get("/journeys/{journey_id}", response_model=JourneyRead)
def read_journey(
    journey_id: UUID, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)
) -> JourneyRead:
    journey = _journey(db, current_user, journey_id)
    result = _read(db, journey)
    db.commit()
    return result


@router.post("/journeys/{journey_id}/idea", response_model=JourneyRead)
def link_idea(
    journey_id: UUID,
    payload: JourneyIdeaLink,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> JourneyRead:
    """The idea started on the journey — its outcome then moves the journey on."""
    journey = _journey(db, current_user, journey_id)
    try:
        journeys.link_idea(db, current_user, journey, payload.idea_id)
    except journeys.JourneyRefused as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    result = _read(db, journey)
    db.commit()
    return result


@router.post("/journeys/{journey_id}/version", response_model=JourneyRead)
def link_version(
    journey_id: UUID,
    payload: JourneyVersionLink,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> JourneyRead:
    """The version founded on the journey; a change's version gets the idea's ticket put into it, as the Manažér would
    on the Plane tikety tab — what could not be done is said, the version stays."""
    journey = _journey(db, current_user, journey_id)
    version = db.get(Version, payload.version_id)
    if version is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Verzia sa nenašla.")
    try:
        journeys.link_version(db, journey, version)
    except journeys.JourneyRefused as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    warnings: list[str] = []
    idea = db.get(Idea, journey.idea_id) if journey.idea_id else None
    if journey.kind == KIND_CHANGE_APP and idea is not None and idea.plane_issue_id:
        project = db.get(Project, version.project_id)
        try:
            _link, warning = version_tickets.assign(
                db, plane_tickets.gateway(), project, version, idea.plane_issue_id, current_user
            )
            if warning:
                warnings.append(warning)
        except (version_tickets.TicketRefused, ValueError, PlaneError) as exc:
            logger.info("journey %s: the idea's ticket not put into v%s: %s", journey.id, version.version_number, exc)
            warnings.append(
                f"Tiket z rozhovoru s Projektantom ({idea.plane_identifier}) sa do verzie nedostal: {exc} "
                "Zaraď ho na záložke Plane tikety."
            )
    result = _read(db, journey, warnings)
    db.commit()
    return result


@router.post("/journeys/{journey_id}/cancel", status_code=status.HTTP_204_NO_CONTENT)
def cancel_journey(journey_id: UUID, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    # DEV-1331: the journey of a version ends only with the version — 409 with why (a comment, not the route's
    # description: the OpenAPI schema the frontend's types come from stays as it is).
    journey = _journey(db, current_user, journey_id)
    try:
        journeys.cancel(db, journey)
    except journeys.JourneyRefused as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    db.commit()
