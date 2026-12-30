"""``GET /standing`` — „Kde stojíme“ on the Prehľad: where every project's development stands (DEV-150).

The projects the person works on, as in the project list (the admin all, anyone else their own), those waiting on a
person first and the longest waiting at the top. Read only — except the order the person moves the strip's projects
to (``PUT /standing/strip-order``, DEV-1090), always one's own.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.core.security import get_current_user
from backend.db.models.foundation import User
from backend.db.session import get_db
from backend.schemas.standing import StandingRead, StripOrderWrite, StripTab
from backend.services import standing

router = APIRouter(tags=["Prehľad"])


@router.get("/standing", response_model=StandingRead)
def where_we_stand(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)) -> StandingRead:
    """Where each project stands: its open versions with phase, state, waiting time and tasks; the version on PROD —
    and the strip „Rozpracované“, each project once (DEV-976)."""
    return StandingRead(projects=standing.project_standing(db, current_user), strip=standing.strip(db, current_user))


@router.put("/standing/strip-order", response_model=list[StripTab])
def move_in_the_strip(
    payload: StripOrderWrite, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)
) -> list[StripTab]:
    """DEV-1090 — keep the order the person moved the strip's projects to, for the account: the same in every window and
    on every computer. Answers the strip in that order."""
    try:
        tabs = standing.set_strip_order(db, current_user, payload.project_ids)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    db.commit()
    return tabs
