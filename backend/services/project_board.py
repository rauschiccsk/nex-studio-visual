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
* **The board never waits for another service** (DEV-724 — 10.12.2026 the board waited 9.8 s for Plane: „…veľmi dlho
  trvá načítanie projektov“). What a card shows the cockpit already knows (the open versions of /standing, the
  installations, the CI watch, the template's release) and :func:`board` answers from its database alone. What only
  GitHub or Plane knows (the newest template, the tickets) comes with :func:`extras`, which the page asks after it shows
  the cards: Plane only about the modules of the projects on the board, at once, each remembered for
  :data:`REMOTE_SECONDS`.
"""

from __future__ import annotations

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Callable, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.config.settings import settings
from backend.core import authz
from backend.core.test_seam import for_tests
from backend.db.models.customers import Customer
from backend.db.models.deploy import DeployEvent
from backend.db.models.foundation import User
from backend.db.models.pipeline import PipelineState
from backend.db.models.project_ci_watch import ProjectCiWatch
from backend.db.models.projects import Project
from backend.db.models.versions import Version
from backend.schemas.project_board import BoardCard, BoardExtras, BoardInstallation, BoardTickets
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


def _plane_states() -> Optional[dict[str, tuple[str, str]]]:
    from backend.services import plane_tickets

    return _remember("plane-states", lambda: plane_tickets.gateway().state_names())  # type: ignore[return-value]


def _module_tickets(module_id: str, states: dict[str, tuple[str, str]]) -> Optional[BoardTickets]:
    """The open tickets of one module of the DEV register: Todo-like, In Review-like and the rest."""

    def ask() -> BoardTickets:
        from backend.services import plane_tickets

        todo = review = other = 0
        for issue in plane_tickets.gateway().module_tickets(module_id):
            name, group = states.get(issue.get("state"), ("", ""))
            if group not in OPEN_GROUPS:
                continue
            if "review" in name.lower():
                review += 1
            elif group == "unstarted":
                todo += 1
            else:
                other += 1
        return BoardTickets(todo=todo, in_review=review, other=other)

    return _remember(f"tickets:{module_id}", ask)  # type: ignore[return-value]


def _ticket_counts(module_ids: list[str]) -> dict[str, Optional[BoardTickets]]:
    """The tickets of these modules only, asked at once (each from its own Plane connection)."""
    if not module_ids:
        return {}
    states = _plane_states()
    if states is None:
        return {}
    with ThreadPoolExecutor(max_workers=max(1, settings.project_board_plane_parallel)) as pool:
        return dict(zip(module_ids, pool.map(lambda m: _module_tickets(m, states), module_ids)))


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


def _visible(db: Session, user: User) -> list[Project]:
    """Every project the person sees: the admin all, anyone else their own — archived ones too."""
    query = select(Project).order_by(Project.created_at)
    if not authz.is_admin(user):
        query = query.where(Project.created_by == user.id)
    return list(db.execute(query).scalars())


def _kit_of(project: Project) -> Optional[str]:
    return app_languages.kit_version(project.source_path) if project.template and project.source_path else None


def board(db: Session, user: User) -> list[BoardCard]:
    """Every project the person sees as a card — from the cockpit's own database, never waiting for GitHub or Plane."""
    projects = _visible(db, user)
    tests = {(t.project_id, t.customer_id): (t.tested, t.total) for t in standing.uat_tests(db, user)}
    cards: list[BoardCard] = []
    for project in projects:
        open_versions = standing._open_versions(db, project.id)
        installations = _installations(
            db, project, {customer: done for (p, customer), done in tests.items() if p == project.id}
        )
        kit = _kit_of(project)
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
                last_change=_last_change(db, project),
            )
        )
    return cards


def extras(db: Session, user: User) -> list[BoardExtras]:
    """What only GitHub and Plane know about the cards the person sees — asked after the board is on the screen."""
    projects = _visible(db, user)
    latest = _latest_kit()
    tickets = _ticket_counts(sorted({p.plane_module_id for p in projects if p.plane_module_id}))
    out: list[BoardExtras] = []
    for project in projects:
        kit = _kit_of(project)
        out.append(
            BoardExtras(
                project_id=project.id,
                kit_latest=latest if kit and latest and kit != latest else None,
                tickets=tickets.get(project.plane_module_id) if project.plane_module_id else None,
            )
        )
    return out
