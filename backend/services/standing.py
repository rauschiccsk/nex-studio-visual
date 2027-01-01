"""„Kde stojíme“ — where every project's development stands, from the cockpit's own records (DEV-150).

Director 20.10.2026: „V NSV v záložke prehľad by som privítal informciu o tom, ako stojíme s daným projektom. Aby v
prípade, že vývoj projektu z nejakej príčiny nedokončíme (príde niečo dôležitejšie) mali by sme presnú informáciu o
tom, kde a ako pokračovať v projekte.“ Until then the Prehľad showed a project's name and nothing of its state —
NEX Manager 1.3.0 had waited on a question of the agent since 15.10. and only its own version page said so.

Only facts the cockpit records — the build's phase and state, since when it waits on the Manažér, the task plan, the
deploys. Nothing the agent wrote (its question stays in Riadiace centrum): no tokens, nothing invented. The screen
words the facts with the labels Riadiace centrum uses.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.core import authz
from backend.db.models.customers import Customer
from backend.db.models.deploy import DeployEvent
from backend.db.models.foundation import User
from backend.db.models.pipeline import PipelineState, waits_on_checks
from backend.db.models.projects import Project
from backend.db.models.skusac import LIVE, PAUSED, QUEUED, RUNNING, SkusacRun
from backend.db.models.tasks import Epic, Feat, Task
from backend.db.models.uat_check import BROKEN, TESTED, UatCheck
from backend.db.models.user_layout import UserLayout
from backend.db.models.versions import Version
from backend.schemas.standing import (
    STEP_BUILD,
    STEP_PROD_DEPLOY,
    STEP_UAT_DEPLOY,
    STEP_UAT_TEST,
    OpenVersionStanding,
    ProjectStanding,
    StripTab,
    UatTestStanding,
)
from backend.services import agreement, project_archive, project_wait

#: The states in which a build waits on the person — as ``WAITS_ON_PERSON`` in ``frontend/src/lib/buildLight.ts``.
_WAITS_ON_PERSON = frozenset({"awaiting_manazer", "blocked"})
#: DEV-1104 — the states in which the agreement of the Staviteľ and Poradca may be at work (``agreement.subject_of``).
_AGREEMENT_STATES = frozenset({"awaiting_manazer", "blocked"})
#: Waiting on a person first, then the agent at work, then a build the Manažér paused.
_ORDER = {**dict.fromkeys(_WAITS_ON_PERSON, 0), "agent_working": 1, "paused": 2}
_NEVER = datetime.max.replace(tzinfo=timezone.utc)


def _open_versions(db: Session, project_id) -> list[OpenVersionStanding]:
    rows = db.execute(
        select(Version, PipelineState)
        .join(PipelineState, PipelineState.version_id == Version.id)
        .where(Version.project_id == project_id, PipelineState.status != "done")
        .order_by(Version.created_at.desc())
    ).all()
    out = []
    for version, state in rows:
        done, total = db.execute(
            select(func.count(Task.id).filter(Task.status == "done"), func.count(Task.id))
            .join(Feat, Feat.id == Task.feat_id)
            .join(Epic, Epic.id == Feat.epic_id)
            .where(Epic.version_id == version.id)
        ).one()
        out.append(
            OpenVersionStanding(
                version_id=version.id,
                version_number=version.version_number,
                stage=state.current_stage,
                status=state.status,
                # The model clears both the moment the build stops waiting (``_stamp_awaiting_director_since``).
                block_reason=state.block_reason,
                waiting_since=state.awaiting_director_since,
                tasks_done=done,
                tasks_total=total,
                fast_fix=state.flow_type == "fast_fix",
                waits_on=project_wait.waits_on(db, version.id) if state.block_reason == "other_project" else None,
                waits_on_checks=waits_on_checks(state),
                created_at=version.created_at,
                agreement_running=_agreement_running(db, state),
            )
        )
    return out


def _agreement_running(db: Session, state: PipelineState) -> bool:
    """DEV-1104 — the Staviteľ and Poradca agree on where the build stopped: Poradca answers the round of the agreement
    the agreement bar of Riadiace centrum shows (``agreement.assessing``, as ``GET /pipeline/{id}/agreement``).

    Director 30.12.2026, NEX DualBook 0.8.3: „momentálne v projekte ide komunikácia agentov ale na hornej lište je
    červený krížik, čo je také vystrašujúce a zmätúce, prosím zmeniť ikonu počas takej komunikácie na niečo, čo hovorí
    o tom že agenti komunikujú“. Asked only where a round may stand — a working or paused build has none."""
    return state.status in _AGREEMENT_STATES and agreement.assessing(db, state) is not None


def _prod_version(db: Session, project_id) -> Optional[str]:
    return db.execute(
        select(DeployEvent.version_number)
        .where(
            DeployEvent.project_id == project_id,
            DeployEvent.environment == "prod",
            DeployEvent.event_type == "deploy",
            DeployEvent.status == "ok",
        )
        # By the order they were written — ``created_at`` is the start of their transaction, not the write.
        .order_by(DeployEvent.seq.desc())
        .limit(1)
    ).scalar_one_or_none()


def _waits_on_no_person(version: OpenVersionStanding) -> bool:
    """It stands, yet nothing is the person's to press: it waits on another project (DEV-571), on its checks on GitHub
    (DEV-663), or the Staviteľ and Poradca agree on where it stopped (DEV-1104)."""
    return bool(version.waits_on or version.waits_on_checks or version.agreement_running)


def _order(version: OpenVersionStanding) -> int:
    """DEV-571: a build waiting on another project waits on no person — it goes with the builds at work; DEV-663: so
    does a build waiting for its checks on GitHub; DEV-1104: and one the Staviteľ and Poradca settle between them."""
    return _ORDER["agent_working"] if _waits_on_no_person(version) else _ORDER.get(version.status, 3)


def _rank(project: ProjectStanding) -> tuple:
    """Waiting on a person first, the longest waiting at the top; then at work, paused, and what stands still."""
    if not project.open_versions:
        return (3, _NEVER, project.name.lower())
    first = min(project.open_versions, key=lambda v: (_order(v), v.waiting_since or _NEVER))
    return (_order(first), first.waiting_since or _NEVER, project.name.lower())


def _projects_of(db: Session, user: User) -> list[Project]:
    """Every active project the person works on — as the project list: the admin all, anyone else their own."""
    query = select(Project).where(project_archive.worked_on())
    if not authz.is_admin(user):
        query = query.where(Project.created_by == user.id)
    return list(db.execute(query).scalars())


@dataclass(frozen=True)
class _Tried:
    """What is tried of everything a customer's UAT carries: the version on it, the changes that work, the changes with
    a result (working or not), all of them."""

    version_number: str
    tested: int
    tried: int
    total: int


def _tried_at(db: Session, project: Project, customer: Customer) -> Optional[_Tried]:
    """DEV-694 — the test at one customer: ``None`` while its UAT carries nothing it has not accepted, or nobody has
    recorded anything yet. Read only where a record exists, so a project nobody tests reads no guide."""
    from backend.services import deploy, uat_checks  # deploy reads the standing's neighbours

    numbers = deploy.uat_versions_to_test(db, project, customer.id)
    # The version on UAT accepted — the test is over (DEV-633 reads it the same way).
    if not numbers or numbers[-1] in deploy.accepted_versions(db, customer.id):
        return None
    begun = db.execute(
        select(func.count(UatCheck.id))
        .join(Version, Version.id == UatCheck.version_id)
        .where(
            UatCheck.customer_id == customer.id,
            Version.project_id == project.id,
            Version.version_number.in_(numbers),
        )
    ).scalar_one()
    if not begun:
        return None
    # DEV-995: of an earlier version only the cards carried into the version on UAT count; DEV-1092: a card the live
    # run still tries is not tried yet — as the page shows it; DEV-1124: a replaced card or one tried at the deployment
    # to PROD is not counted. The same reading the acceptance asks (uat_checks.acceptance_progress).
    combined = uat_checks.acceptance_progress(db, customer, project, numbers[-1])
    if combined is None:
        return None
    tried = [i for i in combined.items if combined.checks.get(i) and combined.checks[i].status in (TESTED, BROKEN)]
    return _Tried(numbers[-1], combined.tested, len(tried), len(combined.items))


def uat_tests(db: Session, user: User) -> list[UatTestStanding]:
    """DEV-694 — the UAT tests the person has begun and not finished: a customer whose UAT carries versions it has not
    accepted, at least one change of them with a record, and a change not tried yet — not recorded, waiting for another
    app or postponed. The board of Projekty shows them at each installation."""
    out: list[UatTestStanding] = []
    for project in _projects_of(db, user):
        for customer in db.execute(select(Customer).where(Customer.project_id == project.id)).scalars():
            found = _tried_at(db, project, customer)
            if found is None or not found.total or found.tried == found.total:
                continue
            out.append(
                UatTestStanding(
                    project_id=project.id,
                    project_name=project.name,
                    project_slug=project.slug,
                    customer_id=customer.id,
                    customer_name=customer.name,
                    version_number=found.version_number,
                    tested=found.tested,
                    total=found.total,
                )
            )
    return out


def _newest_version(db: Session, project_id) -> Optional[tuple[Version, PipelineState]]:
    """The version founded last that has a build — a version imported without one (NEX Manager 0.1.0) is no work."""
    return db.execute(
        select(Version, PipelineState)
        .join(PipelineState, PipelineState.version_id == Version.id)
        .where(Version.project_id == project_id)
        .order_by(Version.created_at.desc())
        .limit(1)
    ).first()


def _tab(db: Session, project: Project) -> Optional[StripTab]:
    """DEV-976 — the one tab of a project in the strip „Rozpracované“: its newest version at the one step it stands at
    on its way to PROD; ``None`` once it runs on PROD at a customer, or when the project has no version.

    The one exception to „the newest“: another open build that waits on the person stands in its place, so nothing
    waiting on the person hides behind a newer version."""
    from backend.services import deploy  # deploy reads the standing's neighbours

    builds = _open_versions(db, project.id)
    for build in sorted(builds, key=lambda b: b.waiting_since or _NEVER):
        if _waits_on_person(build):
            return _build_tab(project, build)
    newest = _newest_version(db, project.id)
    if newest is None:
        return None
    version, state = newest
    if state.status != "done":
        build = next(b for b in builds if b.version_id == version.id)
        return _build_tab(project, build)
    customers = list(db.execute(select(Customer).where(Customer.project_id == project.id)).scalars())
    number = version.version_number
    if any(deploy.current_version(db, c.id, "prod") == number for c in customers):
        return None
    on_uat = [c for c in customers if deploy.current_version(db, c.id, "uat") == number]
    tab = StripTab(
        project_id=project.id,
        project_name=project.name,
        project_slug=project.slug,
        version_id=version.id,
        version_number=number,
        created_at=version.created_at,
        step=STEP_UAT_DEPLOY,
    )
    if not on_uat:
        return tab
    accepted = [c for c in on_uat if number in deploy.accepted_versions(db, c.id)]
    tab.customers_on_uat = len(on_uat)
    tab.customers_accepted = len(accepted)
    tab.step = STEP_PROD_DEPLOY if len(accepted) == len(on_uat) else STEP_UAT_TEST
    if tab.step == STEP_PROD_DEPLOY:
        tab.prod_blocked = _prod_blocked(db, project, accepted)
    tab.skusac = _skusac(db, version, on_uat)
    if len(on_uat) == 1:
        [customer] = on_uat
        tab.customer_id, tab.customer_name = customer.id, customer.name
        found = None if accepted else _tried_at(db, project, customer)
        if found is not None:
            tab.tested, tab.total = found.tested, found.total
    return tab


def _prod_blocked(db: Session, project: Project, accepted: list[Customer]) -> Optional[str]:
    """DEV-1130 — why the deploy to PROD would be refused at every customer that accepted the version, in a few words
    (:func:`deploy_readiness.in_short` — the reading of the PROD page and of the deploy itself); ``None`` when it can go
    at one of them. 30.12.2026 NEX Finance 1.0.0 at MÁGERSTAV, needing NEX DualBook in PROD, which runs nowhere there:
    the strip said „Akceptované · čaká na nasadenie do PROD“. The Director: „Verzia bude pripravená na PROD ak je všetko
    zelené.“"""
    from backend.services import claude_agent, deploy_readiness, env_contract

    tree = claude_agent.PROJECTS_ROOT / project.slug
    contract = env_contract.for_project(tree)
    legacy = env_contract.declares_legacy_admin(tree)
    said: list[tuple[str, str]] = []
    for customer in accepted:
        readiness = deploy_readiness.of_customer(db, contract, customer, "prod", legacy_admin=legacy)
        why = deploy_readiness.in_short(readiness, environment="prod")
        if why is None:
            return None
        said.append((customer.name, why))
    if len(said) == 1:
        return said[0][1]
    return "; ".join(f"{name}: {why}" for name, why in said) or None


def _skusac(db: Session, version: Version, customers: list[Customer]) -> Optional[str]:
    """DEV-1038 — whether Tester UAT tries the version at one of *customers* now, or waits in line to: a run that works
    outweighs one that waits. DEV-1333 — a run an update of NEX Studio Visual paused at a card's boundary does not work
    now, it goes on by itself after the update: ``paused``, between the two."""
    statuses = set(
        db.execute(
            select(SkusacRun.status).where(
                SkusacRun.version_id == version.id,
                SkusacRun.customer_id.in_([c.id for c in customers]),
                SkusacRun.status.in_(LIVE),
            )
        ).scalars()
    )
    return next((status for status in (RUNNING, PAUSED, QUEUED) if status in statuses), None)


def _waits_on_person(build: OpenVersionStanding) -> bool:
    """A build waiting on another project or on its checks on GitHub waits on no person (DEV-571, DEV-663), nor does
    one the Staviteľ and Poradca settle between them (DEV-1104)."""
    return build.status in _WAITS_ON_PERSON and not _waits_on_no_person(build)


def _build_tab(project: Project, build: OpenVersionStanding) -> StripTab:
    return StripTab(
        project_id=project.id,
        project_name=project.name,
        project_slug=project.slug,
        version_id=build.version_id,
        version_number=build.version_number,
        created_at=build.created_at,
        step=STEP_BUILD,
        build=build,
    )


def strip(db: Session, user: User) -> list[StripTab]:
    """DEV-976 — the strip „Rozpracované“: every project the person works on once, until its newest version runs on
    PROD, in the order those versions were founded (DEV-699). 28.12.2026 the Director, NEX Manager 1.12.1 twice in the
    strip — a test at MÁGERSTAV and one at ICC: „projekt nemôže mať súčasne niekoľko stavov, treba to prerobiť tak aby
    bola absolútne jasné, že projekt v akom stave je, záložka projektu vždy bude zobrazený len raz a z horného pásiku
    zmizne po nasadení do PROD.“"""
    tabs = [tab for project in _projects_of(db, user) if (tab := _tab(db, project)) is not None]
    # A stable sort keeps the projects' order where the founding time is not known.
    founded = sorted(tabs, key=lambda t: t.created_at or datetime.min.replace(tzinfo=timezone.utc))
    # DEV-1090: the order the person put them in, once they moved one; a project never placed joins at the end, in the
    # order of founding (the sort is stable).
    order = _strip_order(db, user)
    if not order:
        return founded
    place = {project_id: i for i, project_id in enumerate(order)}
    return sorted(founded, key=lambda t: place.get(str(t.project_id), len(order)))


def _strip_order(db: Session, user: User) -> list[str]:
    layout = db.get(UserLayout, user.id)
    return list(layout.strip_order or []) if layout else []


def placed(stored: list[str], shown: list[str]) -> list[str]:
    """DEV-1090 — the person's order after a move in the strip: the projects of the strip in *shown*'s order, in the
    places the strip's projects held; a project away from the strip now keeps its place among them, so it comes back
    to it, and a project never placed joins at the end."""
    together = list(stored) + [project_id for project_id in shown if project_id not in stored]
    in_strip = set(shown)
    next_shown = iter(shown)
    return [next(next_shown) if project_id in in_strip else project_id for project_id in together]


DOUBLE_IN_ORDER = "Poradie projektov sa nedá uložiť — projekt je v ňom dvakrát."


def set_strip_order(db: Session, user: User, shown: list[uuid.UUID]) -> list[StripTab]:
    """DEV-1090 — keep the order the person moved the strip's projects to (*shown*, the strip as it stands after the
    move) and give the strip in it. Only the person's own projects are kept — an id of another is left out. Raises
    :class:`ValueError` for a project named twice — nothing is stored then."""
    if len(set(shown)) != len(shown):
        raise ValueError(DOUBLE_IN_ORDER)
    own = {project.id for project in _projects_of(db, user)}
    layout = db.get(UserLayout, user.id)
    if layout is None:
        layout = UserLayout(user_id=user.id, sidebar_collapsed=False)
        db.add(layout)
    stored = [project_id for project_id in (layout.strip_order or []) if uuid.UUID(project_id) in own]
    layout.strip_order = placed(stored, [str(project_id) for project_id in shown if project_id in own])
    db.flush()
    return strip(db, user)


def project_standing(db: Session, user: User) -> list[ProjectStanding]:
    """Every active project the person works on — as the project list: the admin all, anyone else their own."""
    standing = [
        ProjectStanding(
            project_id=p.id,
            name=p.name,
            slug=p.slug,
            open_versions=_open_versions(db, p.id),
            prod_version=_prod_version(db, p.id),
        )
        for p in _projects_of(db, user)
    ]
    for project in standing:
        project.open_versions.sort(key=lambda v: (_ORDER.get(v.status, 3), v.waiting_since or _NEVER))
    return sorted(standing, key=_rank)
