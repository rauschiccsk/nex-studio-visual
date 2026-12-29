"""REST router for :class:`~backend.db.models.foundation.User`.

Exposes the standard CRUD surface for users:

* ``GET    /``            → paginated list (filter by ``role`` and
  ``is_active``).
* ``GET    /{user_id}``   → single user by primary key.
* ``POST   /``            → create a new user.
* ``PATCH  /{user_id}``   → partial update of the mutable fields.
* ``DELETE /{user_id}``   → soft-delete (deactivate) a user (HTTP 204).
* ``POST   /{user_id}/change-password`` → change a user's password
  (ri may change any; ha/shu only own).

All endpoints are synchronous ``def`` — pg8000 is a synchronous driver and
FastAPI dispatches sync endpoints to a thread pool automatically. The
router delegates every persistence operation to
:mod:`backend.services.user` and handles commit/rollback itself so the
service layer remains transaction-agnostic.

The router is prefix-less; the mount prefix (``/api/v1/users``) is
applied in ``backend/main.py`` via ``app.include_router``.
"""

from __future__ import annotations

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core import authz, uat_tester
from backend.core.errors import http_error
from backend.core.security import get_current_user, require_ri_role
from backend.db.models.foundation import User
from backend.db.models.projects import Project
from backend.db.session import get_db
from backend.schemas.agreement import AgreementAccount, AgreementSet
from backend.schemas.pagination import PaginatedResponse
from backend.schemas.uat_tester import UatTesterAccount, UatTesterSet
from backend.schemas.user import (
    ChangePasswordRequest,
    PlaneResponsibleAccount,
    PlaneResponsibleRead,
    PlaneResponsibleSet,
    UserCreate,
    UserRead,
    UserRole,
    UserUpdate,
)
from backend.services import plane_responsible, plane_tickets
from backend.services import user as user_service
from backend.services.plane_gateway import PlaneError, name_key

router = APIRouter(tags=["Users"])


@router.get("", response_model=PaginatedResponse[UserRead])
def list_users(
    role: Optional[UserRole] = Query(
        default=None,
        description="Filter by role (ri | ha | shu).",
    ),
    is_active: Optional[bool] = Query(
        default=None,
        description="Filter by the soft-disable flag.",
    ),
    skip: int = Query(default=0, ge=0, description="Number of rows to skip."),
    limit: int = Query(default=50, ge=1, le=100, description="Maximum rows to return."),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_ri_role),
) -> PaginatedResponse[UserRead]:
    """Return a paginated list of users."""
    try:
        rows = user_service.list_users(
            db,
            role=role,
            is_active=is_active,
            limit=limit,
            offset=skip,
        )
        total = user_service.count_users(
            db,
            role=role,
            is_active=is_active,
        )
    except ValueError as exc:
        raise http_error(exc) from exc

    return PaginatedResponse[UserRead](
        items=[UserRead.model_validate(row) for row in rows],
        total=total,
        skip=skip,
        limit=limit,
    )


def _plane_people() -> list[str]:
    try:
        return plane_responsible.responsible_people(plane_tickets.gateway())
    except PlaneError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


def _plane_account(user: User, people: list[str]) -> PlaneResponsibleAccount:
    by_key = {name_key(name): name for name in people}
    return PlaneResponsibleAccount(
        id=user.id,
        username=user.username,
        name=" ".join(part for part in (user.first_name, user.last_name) if part) or None,
        chosen=user.plane_responsible,
        by_name=plane_responsible.responsible_by_name(user, by_key),
    )


def _agreement_account(user: User) -> AgreementAccount:
    return AgreementAccount(
        id=user.id,
        username=user.username,
        name=" ".join(part for part in (user.first_name, user.last_name) if part) or None,
        on=bool(user.agreement),
    )


@router.get("/agreement", response_model=list[AgreementAccount])
def list_agreement(
    db: Session = Depends(get_db), current_user: User = Depends(require_ri_role)
) -> list[AgreementAccount]:
    """DEV-540 — each active account and whether its builds settle the Staviteľ's questions, the Špecifikácia and the
    plan by the agreement of the Staviteľ and Poradca."""
    accounts = user_service.list_users(db, is_active=True, limit=1000, offset=0)
    return [_agreement_account(user) for user in sorted(accounts, key=lambda u: u.username)]


@router.put("/{user_id}/agreement", response_model=AgreementAccount)
def set_agreement(
    user_id: UUID,
    payload: AgreementSet,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_ri_role),
) -> AgreementAccount:
    """DEV-540 — the admin switches the agreement for an account (the learners keep deciding one by one)."""
    try:
        user = user_service.get_by_id(db, user_id)
    except ValueError as exc:
        raise http_error(exc) from exc
    user.agreement = payload.on
    db.commit()
    db.refresh(user)
    return _agreement_account(user)


#: DEV-769 — the accounts that cannot be UAT testers, and why.
TESTER_NOT_ADMIN = "Konto admin smie všetko — prístup len do UAT mať nemôže."
TESTER_NOT_YOURSELF = "Sebe prístup len do UAT nezapneš — stratil by si správu používateľov."
TESTER_NOT_AN_OWNER = "Konto vlastní projekty — s prístupom len do UAT by ich nemal kto viesť."


def _why_not_tester(user: User, admin: User, owners: set) -> Optional[str]:
    if authz.is_admin(user):
        return TESTER_NOT_ADMIN
    if user.id == admin.id:
        return TESTER_NOT_YOURSELF
    if user.id in owners:
        return TESTER_NOT_AN_OWNER
    return None


def _project_owners(db: Session) -> set:
    return set(db.execute(select(Project.created_by)).scalars())


def _uat_tester_account(user: User, admin: User, owners: set) -> UatTesterAccount:
    return UatTesterAccount(
        id=user.id,
        username=user.username,
        name=" ".join(part for part in (user.first_name, user.last_name) if part) or None,
        on=bool(user.uat_tester),
        why_not=_why_not_tester(user, admin, owners),
    )


@router.get("/uat-tester", response_model=list[UatTesterAccount])
def list_uat_testers(
    db: Session = Depends(get_db), current_user: User = Depends(require_ri_role)
) -> list[UatTesterAccount]:
    """DEV-769 — each active account and whether it is a UAT tester (tries UAT, records what it found, nothing else)."""
    owners = _project_owners(db)
    accounts = user_service.list_users(db, is_active=True, limit=1000, offset=0)
    return [_uat_tester_account(user, current_user, owners) for user in sorted(accounts, key=lambda u: u.username)]


@router.put("/{user_id}/uat-tester", response_model=UatTesterAccount)
def set_uat_tester(
    user_id: UUID,
    payload: UatTesterSet,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_ri_role),
) -> UatTesterAccount:
    """DEV-769 — the admin makes an account a UAT tester, or takes the role back (always possible)."""
    try:
        user = user_service.get_by_id(db, user_id)
    except ValueError as exc:
        raise http_error(exc) from exc
    owners = _project_owners(db)
    why = _why_not_tester(user, current_user, owners)
    if payload.on and why is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=why)
    user.uat_tester = payload.on
    db.commit()
    db.refresh(user)
    return _uat_tester_account(user, current_user, owners)


@router.get("/plane-responsible", response_model=PlaneResponsibleRead)
def list_plane_responsible(
    db: Session = Depends(get_db), current_user: User = Depends(require_ri_role)
) -> PlaneResponsibleRead:
    """DEV-360 — each active account with the person of the „Zodpovedný“ group who answers for its tickets."""
    people = _plane_people()
    accounts = user_service.list_users(db, is_active=True, limit=1000, offset=0)
    return PlaneResponsibleRead(
        people=people, accounts=[_plane_account(user, people) for user in sorted(accounts, key=lambda u: u.username)]
    )


@router.put("/{user_id}/plane-responsible", response_model=PlaneResponsibleAccount)
def set_plane_responsible(
    user_id: UUID,
    payload: PlaneResponsibleSet,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_ri_role),
) -> PlaneResponsibleAccount:
    """DEV-360 — the person who answers for the account's tickets, by the group's own spelling; ``None`` clears it."""
    people = _plane_people()
    try:
        user = user_service.get_by_id(db, user_id)
    except ValueError as exc:
        raise http_error(exc) from exc
    name = (payload.name or "").strip()
    if name:
        chosen = {name_key(person): person for person in people}.get(name_key(name))
        if chosen is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"„{name}“ v skupine „{plane_responsible.RESPONSIBLE_GROUP}“ evidencie DEV nie je.",
            )
        user.plane_responsible = chosen
    else:
        user.plane_responsible = None
    db.commit()
    db.refresh(user)
    return _plane_account(user, people)


@router.post(
    "",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
)
def create_user(
    payload: UserCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_ri_role),
) -> UserRead:
    """Create a new user (ri role only).

    The service layer hashes the plaintext password with bcrypt and creates
    a :class:`UserSession` with ``token_version=0`` for the new user.
    """
    try:
        user = user_service.create(db, payload)
        db.commit()
    except ValueError as exc:
        db.rollback()
        raise http_error(exc) from exc
    db.refresh(user)
    return UserRead.model_validate(user)


@router.patch("/{user_id}", response_model=UserRead)
def update_user(
    user_id: UUID,
    payload: UserUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_ri_role),
) -> UserRead:
    """Partially update a user's mutable fields (ri only).

    An ``ri`` user cannot set ``is_active=False`` on their own account —
    this prevents accidental self-lockout.
    """
    if payload.is_active is False and user_id == current_user.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Vlastný účet vypnúť nemôžeš.",
        )
    try:
        user = user_service.update(db, user_id, payload)
        db.commit()
    except ValueError as exc:
        db.rollback()
        raise http_error(exc) from exc
    db.refresh(user)
    return UserRead.model_validate(user)


@router.delete(
    "/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def delete_user(
    user_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_ri_role),
) -> Response:
    """Hard-delete a user (ri only).

    The ``user_service.delete`` helper proactively checks every inbound
    ``ondelete='RESTRICT'`` foreign key (projects, architect_sessions,
    raw_specifications, professional_specifications, design_documents)
    before issuing the DELETE — if any row still references the user,
    a clean :class:`ValueError` propagates up to a 409 Conflict here
    instead of a raw integrity error.

    ``ri`` users cannot delete their own account — prevents accidental
    self-lockout. For routine soft-disable, the operator should use
    ``PATCH /users/{id}`` with ``is_active=false`` (rendered in the UI
    as the separate "Deaktivovať" button).

    History: until 2026-05-13 this endpoint was a soft-delete
    (``update(is_active=False)``). The semantic mismatch — UI "trash" icon
    suggesting a real delete while the row stayed in the DB blocking new
    users with the same email/username — was the bug Director hit when
    recreating "tibi". The endpoint now does what the verb says.
    """
    if user_id == current_user.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Vlastný účet zmazať nemôžeš.",
        )
    try:
        user_service.delete(db, user_id)
        db.commit()
    except ValueError as exc:
        db.rollback()
        raise http_error(exc) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{user_id}/change-password", response_model=UserRead)
@uat_tester.tester_may
def change_password(
    user_id: UUID,
    payload: ChangePasswordRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> UserRead:
    """Change a user's password.

    Self-service (a user changing their OWN password) requires ``current_password``; an ``ri`` admin may
    reset ANY user's password without it. The service hashes the new password with bcrypt, bumps
    ``token_version`` to invalidate all existing JWTs, and manages the ``must_change_password`` flag.
    DEV-769: a UAT tester changes only its own password, whatever its role.
    """
    if uat_tester.is_tester(current_user) and user_id != current_user.id:
        raise uat_tester.refuse("Tester si mení len vlastné heslo.")
    try:
        user = user_service.change_password(
            db,
            user_id=user_id,
            new_password=payload.new_password,
            current_user=current_user,
            current_password=payload.current_password,
        )
        db.commit()
    except ValueError as exc:
        db.rollback()
        # DEV-386: by the error's type — a wrong current password is 400, a foreign one (ForbiddenError) 403.
        if isinstance(exc, user_service.WrongCurrentPassword):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        raise http_error(exc) from exc
    db.refresh(user)
    return UserRead.model_validate(user)
