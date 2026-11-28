"""DEV-493 — ``/api/v1/projects/{project_id}/own-checks`` and ``…/setup-warnings/acknowledge``: what a project the
cockpit took over has of its own, and the Manažér's „Beriem na vedomie“ for what the takeover skipped on purpose."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.core import authz
from backend.core.security import get_current_user
from backend.db.models.foundation import User
from backend.db.session import get_db
from backend.services import project_adoption

router = APIRouter(tags=["Project Adoption"])


class OwnChecksRead(BaseModel):
    """The project's own GitHub workflows — what checks its code since the cockpit did not wire CI."""

    workflows: list[str]


class SetupWarningsRead(BaseModel):
    setup_warnings: list[str]


@router.get("/projects/{project_id}/own-checks", response_model=OwnChecksRead)
def read_own_checks(
    project_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> OwnChecksRead:
    project = authz.assert_project_id_access(db, current_user, project_id)
    return OwnChecksRead(workflows=project_adoption.own_workflows(project.source_path))


@router.post("/projects/{project_id}/setup-warnings/acknowledge", response_model=SetupWarningsRead)
def acknowledge_setup_warnings(
    project_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> SetupWarningsRead:
    project = authz.assert_project_id_access(db, current_user, project_id)
    try:
        project_adoption.acknowledge(db, project)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    db.commit()
    return SetupWarningsRead(setup_warnings=project.setup_warnings)
