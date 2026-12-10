"""DEV-716 — the projects as a board of cards in columns of their real state: Nové, Vo vývoji, Na testovaní,
V prevádzke, Archív.

10.12.2026 the Director (a picture of Projekty and of the DEVELOP board in Plane): „…nevyzerá to prehľadne a
profesionálne, chýbajú tam dôležité údaje projektu a všetko je vysypané do jedného zoznamu. … Mohli by sme mať projekty
zobrazané ako karty v PLANE a mohli by sme mať stĺpce. … Karty projektu chcem mať farebné prehľadné a aby dôležité
informácie bolo vidno na karte…“ — on the proposal (columns by the real state, a card with the data): „Súhlasím“.

* **The column is computed, never kept** — nobody moves a project by hand except into the archive and out of it:
  an open build → Vo vývoji; a version on UAT the customer has not accepted (or accepted and not on PROD yet) →
  Na testovaní; a PROD running and nothing open → V prevádzke; nothing deployed and nothing open → Nové; archived →
  Archív. A project with several things at once stands in the column of the open work in that order.
* **One answer for the whole board.** What a card shows the cockpit already knows (the open versions of /standing,
  the installations, the CI watch, the template's release); what only GitHub or Plane knows (the newest template, the
  tickets) is remembered for :data:`REMOTE_SECONDS`, so opening the page never asks them once per project.
"""

from __future__ import annotations

import logging
import threading
import time
from datetime import datetime
from typing import Callable, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.core import authz
from backend.core.test_seam import for_tests
from backend.db.models.customers import Customer
from backend.db.models.deploy import DeployEvent
from backend.db.models.foundation import User
from backend.db.models.pipeline import PipelineState
from backend.db.models.project_ci_watch import ProjectCiWatch
from backend.db.models.projects import Project
from backend.db.models.versions import Version
from backend.schemas.project_board import BoardCard, BoardInstallation, BoardTickets
from backend.services import app_languages, ci_watch, deploy, project_archive, standing

logger = logging.getLogger(__name__)

NEW, DEVELOPMENT, TESTING, PRODUCTION, ARCHIVED = "new", "development", "testing", "production", "archived"
COLUMNS = (NEW, DEVELOPMENT, TESTING, PRODUCTION, ARCHIVED)
#: How long the newest template release (GitHub) and the tickets (Plane) are remembered.
REMOTE_SECONDS = 300.0
#: The ticket columns that count as open on a card, by Plane's group.
OPEN_GROUPS = ("backlog", "unstarted", "started")

_remembered: dict[str, tuple[float, object]] = {}
_lock = threading.Lock()


def _remember(key: str, ask: Callable[[], object]) -> object:
    """*ask*'s answer of at most :data:`REMOTE_SECONDS` ago; a failure is remembered as ``None`` for the same time."""
    with _lock:
        hit = _remembered.get(key)
        if hit is not None and time.monotonic() - hit[0] < REMOTE_SECONDS:
            return hit[1]
    try:
        value = ask()
    except Exception as exc:  # noqa: BLE001 — a card without GitHub's or Plane's part is still a card
        logger.info("project board: %s not answered (%s)", key, exc)
        value = None
    with _lock:
        _remembered[key] = (time.monotonic(), value)
    return value


@for_tests
def forget() -> None:
    """Drop what GitHub and Plane answered — for tests."""
    with _lock:
        _remembered.clear()


def _latest_kit() -> Optional[str]:
    from backend.services import app_template

    return _remember("latest-kit", app_template.latest_kit_version)  # type: ignore[return-value]


def _ticket_counts() -> dict[str, BoardTickets]:
    """The open tickets of every module of the DEV register, by module id: Todo-like and In Review-like."""

    def ask() -> dict[str, BoardTickets]:
        from backend.services import plane_tickets

        gateway = plane_tickets.gateway()
        states = gateway.state_names()
        counts: dict[str, BoardTickets] = {}
        for module in gateway.modules():
            todo = review = other = 0
            for issue in gateway.module_tickets(module["id"]):
                name, group = states.get(issue.get("state"), ("", ""))
                if group not in OPEN_GROUPS:
                    continue
                if "review" in name.lower():
                    review += 1
                elif group == "unstarted":
                    todo += 1
                else:
                    other += 1
            counts[module["id"]] = BoardTickets(todo=todo, in_review=review, other=other)
        return counts

    return _remember("tickets", ask) or {}  # type: ignore[return-value]


def _initials(user: Optional[User]) -> str:
    if user is None:
        return "?"
    words = [w for w in (user.first_name, user.last_name) if w] or [user.username]
    return "".join(w[0] for w in words).upper()[:2]


def _owner(db: Session, project: Project) -> Optional[User]:
    return db.get(User, authz.project_owner_id(project))


def column_of(project: Project, open_versions: list, installations: list[BoardInstallation]) -> str:
    """The column the project stands in — the open work first (see the module's docstring)."""
    if project_archive.is_archived(project):
        return ARCHIVED
    if open_versions:
        return DEVELOPMENT
    if any(i.environment == "uat" and (i.awaits_acceptance or i.awaits_prod) for i in installations):
        return TESTING
    if any(i.environment == "prod" for i in installations):
        return PRODUCTION
    return NEW


def _installations(db: Session, project: Project, tests: dict) -> list[BoardInstallation]:
    out: list[BoardInstallation] = []
    for customer in db.execute(select(Customer).where(Customer.project_id == project.id)).scalars():
        prod = deploy.current_version(db, customer.id, "prod")
        uat = deploy.current_version(db, customer.id, "uat")
        if uat:
            accepted = set(deploy.accepted_versions(db, customer.id))
            to_test = deploy.uat_versions_to_test(db, project, customer.id)
            tested = tests.get(customer.id)
            out.append(
                BoardInstallation(
                    environment="uat",
                    customer_id=customer.id,
                    customer_name=customer.name,
                    version=uat,
                    awaits_acceptance=bool(to_test) and to_test[-1] not in accepted,
                    awaits_prod=uat in accepted and uat != prod,
                    tested=tested[0] if tested else None,
                    total=tested[1] if tested else None,
                )
            )
        if prod:
            out.append(
                BoardInstallation(
                    environment="prod", customer_id=customer.id, customer_name=customer.name, version=prod
                )
            )
    return out


def _last_change(db: Session, project: Project) -> datetime:
    build = db.execute(
        select(func.max(PipelineState.updated_at))
        .join(Version, Version.id == PipelineState.version_id)
        .where(Version.project_id == project.id)
    ).scalar_one_or_none()
    deployed = db.execute(
        select(func.max(DeployEvent.created_at))
        .join(Customer, Customer.id == DeployEvent.customer_id)
        .where(Customer.project_id == project.id)
    ).scalar_one_or_none()
    return max(t for t in (build, deployed, project.updated_at, project.created_at) if t is not None)


def board(db: Session, user: User) -> list[BoardCard]:
    """Every project the person sees (the admin all, anyone else their own — archived ones too), as a card."""
    query = select(Project).order_by(Project.created_at)
    if not authz.is_admin(user):
        query = query.where(Project.created_by == user.id)
    projects = list(db.execute(query).scalars())
    tests = {(t.project_id, t.customer_id): (t.tested, t.total) for t in standing.uat_tests(db, user)}
    latest = _latest_kit()
    tickets = _ticket_counts()
    cards: list[BoardCard] = []
    for project in projects:
        open_versions = standing._open_versions(db, project.id)
        installations = _installations(
            db, project, {customer: done for (p, customer), done in tests.items() if p == project.id}
        )
        kit = app_languages.kit_version(project.source_path) if project.template and project.source_path else None
        owner = _owner(db, project)
        cards.append(
            BoardCard(
                project_id=project.id,
                slug=project.slug,
                name=project.name,
                type=project.type,
                abbreviation=project.abbreviation,
                color=project.color,
                owner_initials=_initials(owner),
                owner_name=" ".join(w for w in (owner.first_name, owner.last_name) if w) or owner.username
                if owner
                else None,
                column=column_of(project, open_versions, installations),
                open_versions=open_versions,
                installations=installations,
                ci_red=[f["workflow"] for f in ci_watch.failing(db.get(ProjectCiWatch, project.id))],
                kit_version=kit,
                kit_latest=latest if kit and latest and kit != latest else None,
                tickets=tickets.get(project.plane_module_id) if project.plane_module_id else None,
                last_change=_last_change(db, project),
            )
        )
    return cards
