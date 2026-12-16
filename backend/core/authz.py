"""Project-ownership authorization.

Role gates (:mod:`backend.core.security`) answer *what role* a user has; this module answers *may this
user touch THIS project*. Since the ownership simplification (Director, 2026-07-28) the two questions
are fully separated: **the Shuhari roles no longer decide anything about projects.** They govern the
Knowledge Base (:mod:`backend.utils.kb_access`), user administration and the credentials store — and
nothing here.

THE WHOLE MODEL, in one sentence: a project belongs to the one user who created it, that user may do
everything on it, nobody else sees it at all, and the single account named ``admin`` sees and may do
everything everywhere.

What that replaced: a matrix of three roles × an owner flag × a "sensitive vs ordinary operation" split
(``ri_only``). Three interacting variables produced rules nobody could hold in their head, and holes kept
turning up in them. One question — *is it his project?* — cannot rot the same way.

OWNERSHIP IS ``Project.created_by``, NOT ``Project.owner_id``. The column literally named "owner" is the
TELEGRAM NOTIFICATION target (CR-NS-012): nullable, ``ON DELETE SET NULL``, and it may legitimately point
at somebody other than the creator. ``created_by`` is ``NOT NULL`` with ``ON DELETE RESTRICT`` — the
creator cannot be deleted out from under the project. Binding rights to ``owner_id`` would make the
permission follow whoever receives the notifications, and would make a project *unowned* the moment that
user was removed. Read :func:`project_owner_id` before touching any of this.

Called inside a route body that already has (or resolves) the object: ``authorize_created_by`` /
``assert_*_access``.

ONE MORE ACCOUNT, NOT A ROLE: the „UAT tester“ (DEV-769, Director 16.12.2026). It owns nothing and operates nothing —
:mod:`backend.core.uat_tester` refuses it every route but the few that try UAT, before any body runs. On those few the
project check lets it through (it tests every project running in UAT), and :func:`is_owner_or_admin` stays ``False``
for it, so no deploy, acceptance or PROD flag ever opens to it.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core import uat_tester
from backend.db.models.customers import Customer
from backend.db.models.foundation import User
from backend.db.models.projects import Project
from backend.db.models.versions import Version

#: The one account that sees and may do everything, in every project. An ACCOUNT, not a role: giving
#: somebody the ``ri`` role makes them a Manager of the Knowledge Base, not of everyone else's projects.
#: Deliberately a username rather than a flag column — there is exactly one such account, it is created by
#: the bootstrap, and a column would be one more thing that can drift.
ADMIN_USERNAME = "admin"


def is_admin(user: User) -> bool:
    """True for the single ``admin`` account — the only user who may touch a project they do not own."""
    return user.username == ADMIN_USERNAME


def is_owner_or_admin(user: User, created_by: UUID) -> bool:
    """True if ``user`` may touch a project created by ``created_by``.

    The entire rule. There is no tier, no role clause and no ``ri_only`` variant: the owner may do
    EVERYTHING on his own project, and ``admin`` may do everything anywhere. Anyone else gets nothing —
    and gets it uniformly, so a read cannot succeed where a write fails.

    ``ri_only`` was removed rather than defaulted, on purpose: every one of its ~30 call sites had to be
    revisited, and deleting the parameter turns each into a loud ``TypeError`` at import/call time. Had it
    stayed accepted-and-ignored, thirty sensitive-write sites would have kept passing ``ri_only=True``
    while it silently meant nothing — a half-migration that looks finished and is not.
    """
    return created_by == user.id or is_admin(user)


def project_owner_id(project: Project) -> UUID:
    """The user a project BELONGS to — ``created_by``, always.

    A named accessor exists so nobody reaches for ``project.owner_id``, which is a different thing: the
    Telegram NOTIFICATION target (nullable, ``SET NULL`` on user delete, may point elsewhere by design).
    Two columns, one of them named "owner", and only the other one confers rights — this is the single
    likeliest way to wire the permission to the wrong field.
    """
    return project.created_by


def _forbidden() -> HTTPException:
    return HTTPException(status.HTTP_403_FORBIDDEN, detail="Nemáš prístup k tomuto projektu.")


def _not_found(what: str) -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, detail=f"{what} sa nenašiel.")


def authorize_created_by(user: User, created_by: UUID) -> None:
    """Raise 403 unless ``user`` may access a project owned by ``created_by`` (see :func:`is_owner_or_admin`).

    DEV-769: a UAT tester passes too — it reaches only the routes marked for it (``backend.core.uat_tester``; every
    other route refused it before its body ran), and those only read UAT and record what was tried there.
    :func:`is_owner_or_admin` stays false for it, so nothing the screen derives from it opens.
    """
    if is_owner_or_admin(user, created_by) or uat_tester.is_tester(user):
        return
    raise _forbidden()


def authorize_project(user: User, project: Project) -> None:
    """Raise 403 unless ``user`` may access ``project``."""
    authorize_created_by(user, project_owner_id(project))


# ── Resolvers (imperative) — walk a sub-resource up to its owning project, then check ────────────────


def _get_project(db: Session, project_id: UUID) -> Project:
    project = db.get(Project, project_id)
    if project is None:
        raise _not_found("Projekt")
    return project


def _get_project_by_slug(db: Session, slug: str) -> Project:
    project = db.execute(select(Project).where(Project.slug == slug)).scalar_one_or_none()
    if project is None:
        raise _not_found("Projekt")
    return project


def assert_project_id_access(db: Session, user: User, project_id: UUID) -> Project:
    project = _get_project(db, project_id)
    authorize_project(user, project)
    return project


def assert_project_slug_access(db: Session, user: User, slug: str) -> Project:
    project = _get_project_by_slug(db, slug)
    authorize_project(user, project)
    return project


def assert_version_access(db: Session, user: User, version_id: UUID) -> Version:
    version = db.get(Version, version_id)
    if version is None:
        raise _not_found("Verzia")
    authorize_project(user, _get_project(db, version.project_id))
    return version


def assert_customer_access(db: Session, user: User, customer_id: UUID) -> Customer:
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise _not_found("Zákazník")
    authorize_project(user, _get_project(db, customer.project_id))
    return customer
