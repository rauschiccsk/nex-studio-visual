"""DEV-1331 — the order of the deploys to PROD: what an accepted version needs in PROD before it, and what waits for it.

Director 01.01.2027, on the Sprievodca as the only way to PROD: „Po akceptácii Sprievodca vedie cez poradie nasadení
(čo musí byť v PROD skôr, napr. prepojená aplikácia), nasadenie do PROD a skúšky pri nasadení“. 30.12.2026 NEX Finance
1.0.0 at MÁGERSTAV s.r.o. was accepted and needed NEX DualBook in PROD, which ran nowhere there; NEX Inbox ran in PROD
without its link to NEX DualBook, which NEX Studio Visual fills only when it deploys — so after NEX DualBook, NEX Inbox
goes again, and NEX Finance after them.

What an app needs of another app at the same customer is read from what the cockpit knows of the links between the
apps, never from their names:

* a link of its contract, ``# @app-url: <project>`` / ``# @app-secret: <project> <VARIABLE>`` (DEV-585), as the commit
  the version delivered has it — ``required``: no deploy without that app running there (the deploy refuses it,
  :func:`deploy_readiness.missing_apps`); without ``required`` the app runs and the link stays empty until its first
  deploy after that app came;
* a card of its guide, „Predpoklad: NEX DualBook 0.5.0“ (DEV-690): the change works only with that app in that version
  at least — in PROD as in UAT.

:func:`plan` is the rule, pure; :func:`orders_of` reads its facts — what each app of the same company runs in PROD (the
deploy records, as the matrix shows them), since when, and its newest accepted version waiting for PROD.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Mapping, Optional
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.db.models.customers import Customer
from backend.db.models.deploy import RUNNING_STATUSES, DeployEvent
from backend.db.models.projects import Project
from backend.db.models.versions import Version

#: An app the version needs in PROD, deployed before it.
FIRST = "first"
#: The version itself.
THIS = "this"
#: An app running in PROD deployed again after the version's app came, so that NEX Studio Visual fills its link.
AGAIN = "again"
#: An accepted version of another app that waits for this one.
AFTER = "after"
#: An app a version needs that has no accepted version at the customer — it is tried and accepted in UAT first.
MISSING = "missing"

REASON_THIS = "Verzia akceptovaná v UAT, o ktorú ide."
REASON_REQUIRED = "{who} ju potrebuje v PROD skôr — bez nej sa nenasadí."
REASON_LINK = "{who} sa na ňu prepája — prepojenie doplní NEX Studio Visual len pri nasadení, keď ona už v PROD beží."
REASON_CARD = "{who} ju potrebuje aspoň vo verzii {least} — tak to chce jej návod na skúšku."
REASON_AGAIN = "V PROD beží bez prepojenia na {app} — NEX Studio Visual ho doplní, keď ju nasadíš znova po {app}."
REASON_AFTER = "Čaká na {app} v PROD."
REASON_MISSING = (
    "{who} potrebuje {app}{least} v PROD, ale u zákazníka {customer} nie je taká verzia akceptovaná — vyskúšaj ju a "
    "akceptuj v UAT."
)


@dataclass(frozen=True)
class Need:
    """Another app a version needs at the same customer in PROD."""

    #: The app's project (slug).
    app: str
    #: The least version (a card's „Predpoklad:“); ``None`` — any version.
    least: Optional[str] = None
    #: ``False`` — a link without ``required``: the version runs without the app, the link stays empty until then.
    required: bool = True
    #: The need is a card's „Predpoklad:“ (DEV-690), not a link of the contract.
    card: bool = False


@dataclass(frozen=True)
class Installation:
    """One app of the cockpit at the customer's company, as its PROD records have it."""

    #: The project's slug and name.
    app: str
    name: str
    #: The version it runs in PROD, ``None`` — it runs nowhere there.
    running: Optional[str] = None
    #: The apps the running version links to in its contract.
    running_links: frozenset[str] = frozenset()
    #: The last deploy to PROD (``deploy_events.seq``) — when its links were written last.
    deployed_seq: Optional[int] = None
    #: The first deploy to PROD — from then on an app deployed after it gets its link.
    since_seq: Optional[int] = None
    #: The newest version accepted at the customer and newer than the running one — it waits for PROD.
    waiting: Optional[str] = None
    waiting_needs: tuple[Need, ...] = ()


@dataclass(frozen=True)
class Step:
    """One step of the order: which app and version, at which customer, why, and whether it can be done now."""

    app: str
    name: str
    version: Optional[str]
    customer: str
    #: :data:`FIRST`, :data:`THIS`, :data:`AGAIN`, :data:`AFTER` or :data:`MISSING`.
    kind: str
    reason: str
    #: Nothing the step waits for is still ahead of it.
    ready: bool
    #: :data:`AGAIN`, :data:`AFTER` — the app (slug) whose coming to PROD the step follows.
    cause: Optional[str] = None


@dataclass(frozen=True)
class Order:
    """The order of the deploys to PROD at one customer for one version (:func:`plan`)."""

    customer: str
    app: str
    version: str
    steps: tuple[Step, ...]

    @property
    def ready(self) -> bool:
        """The version may go to PROD now — nothing it waits for is ahead of it — or it is there already."""
        return all(step.ready for step in self.steps if step.kind == THIS)

    @property
    def next_step(self) -> Step:
        """The first step that can be done now; the first step when none can (it says what is missing)."""
        return next((step for step in self.steps if step.ready), self.steps[0])

    @property
    def sentence(self) -> str:
        """The order in a person's words: „Najprv NEX DualBook 0.9.3 do PROD u MÁGERSTAV s.r.o., potom NEX Inbox 2.5.3
        znova, potom NEX Finance 1.0.0.“ — empty when nothing is left to do."""
        parts: list[str] = []
        where_said = prod_said = False
        for step in self.steps:
            if step.kind == MISSING:
                part = f"akceptuj v UAT {step.name}" + (f" {step.version} alebo novšiu" if step.version else "")
            else:
                part = f"{step.name} {step.version}" + (" znova" if step.kind == AGAIN else "")
                if not prod_said:
                    part, prod_said = f"{part} do PROD", True
            if not where_said:
                part, where_said = f"{part} u {self.customer}", True
            parts.append(part)
        if not parts:
            return ""
        if len(parts) == 1:
            only = parts[0]
            said = only[0].upper() + only[1:] if self.steps[0].kind == MISSING else f"Nasaď {only}"
        else:
            said = "Najprv " + ", potom ".join(parts)
        return said if said.endswith(".") else f"{said}."  # „… u MÁGERSTAV s.r.o.“ ends the sentence itself


def _key(number: str) -> tuple[int, ...]:
    from backend.services.version import number_order_key  # the version service imports far — asked only here

    return number_order_key(number)


def _meets(version: Optional[str], need: Need) -> bool:
    return version is not None and (need.least is None or _key(version) >= _key(need.least))


def plan(apps: Mapping[str, Installation], subject: str, customer: str) -> Order:
    """Pure: the order at *customer* for the version of *subject* — its ``waiting`` version, or the running one once it
    is in PROD (then only what its coming still asks of the others).

    Before the version, every app it needs that does not run in PROD in the version it needs, when an accepted version
    of that app would meet the need — in turn before what that one needs; a required need nothing accepted can meet is
    a step of its own, to accept that app in UAT first. After the version, for each app of the order in turn: the apps
    running in PROD whose link to it is empty (deployed before it ran there) — deployed again; then the accepted
    versions of other apps that wait for it. A step is ready when no need it waits for is still ahead of it."""
    steps: list[Step] = []
    placed: set[str] = set()
    missing: set[str] = set()

    def met(need: Need) -> bool:
        other = apps.get(need.app)
        return other is not None and _meets(other.running, need)

    def supplied(need: Need) -> bool:
        other = apps.get(need.app)
        return other is not None and _meets(other.waiting, need)

    def place(app: str, kind: str, reason: str, chain: frozenset[str], cause: Optional[str] = None) -> None:
        mine = apps[app]
        who = f"{mine.name} {mine.waiting}"
        waits = False
        for need in mine.waiting_needs:
            if need.app == app or met(need):
                continue
            other = apps.get(need.app)
            name = other.name if other is not None else need.app
            if supplied(need):
                waits = True
                if need.app not in placed and need.app not in chain:
                    why = REASON_CARD if need.card else REASON_REQUIRED if need.required else REASON_LINK
                    place(need.app, FIRST, why.format(who=who, least=need.least), chain | {app})
            elif need.required:
                waits = True
                if need.app not in missing:
                    missing.add(need.app)
                    least = f" aspoň vo verzii {need.least}" if need.least else ""
                    steps.append(
                        Step(
                            app=need.app,
                            name=name,
                            version=need.least,
                            customer=customer,
                            kind=MISSING,
                            reason=REASON_MISSING.format(who=who, app=name, least=least, customer=customer),
                            ready=False,
                        )
                    )
        placed.add(app)
        steps.append(Step(app, mine.name, mine.waiting, customer, kind, reason, ready=not waits, cause=cause))

    me = apps[subject]
    if me.waiting is not None:
        place(subject, THIS, REASON_THIS, frozenset())
    else:
        placed.add(subject)
    arriving = [subject] + [step.app for step in steps if step.kind == FIRST]
    again: set[str] = set()
    for app in arriving:
        coming = apps[app]
        version = coming.waiting or coming.running
        others = sorted((o for o in apps.values() if o.app not in placed and o.app != app), key=lambda o: o.name)
        for other in others:
            since, deployed = coming.since_seq, other.deployed_seq
            unlinked = since is None or deployed is None or deployed < since
            if other.running and other.waiting is None and app in other.running_links and unlinked:
                if other.app not in again:
                    again.add(other.app)
                    steps.append(
                        Step(
                            app=other.app,
                            name=other.name,
                            version=other.running,
                            customer=customer,
                            kind=AGAIN,
                            reason=REASON_AGAIN.format(app=coming.name),
                            ready=coming.since_seq is not None,
                            cause=app,
                        )
                    )
        for other in others:
            waits = other.waiting is not None and any(
                need.app == app and not met(need) and _meets(version, need) for need in other.waiting_needs
            )
            if waits and other.app not in placed:
                before = len(steps)
                place(other.app, AFTER, REASON_AFTER.format(app=coming.name), frozenset(), cause=app)
                arriving.extend(step.app for step in steps[before:] if step.kind in (FIRST, AFTER))
    number = me.waiting or me.running or ""
    return Order(customer=customer, app=subject, version=number, steps=tuple(steps))


# ── the facts ────────────────────────────────────────────────────────────────────────────────────────────────────────


def orders_of(db: Session, project: Project, version: Version) -> tuple[Order, ...]:
    """The order at every customer of *project* that accepted *version* — the oldest customer first."""
    from backend.services import deploy

    customers = db.execute(
        select(Customer).where(Customer.project_id == project.id).order_by(Customer.created_at)
    ).scalars()
    return tuple(
        order_at(db, project, version, customer)
        for customer in customers
        if version.version_number in deploy.accepted_versions(db, customer.id)
    )


def order_at(db: Session, project: Project, version: Version, customer: Customer) -> Order:
    """The order at *customer* for *version* of *project* (:func:`plan`), from the records of every app of the
    customer's company."""
    apps = installations(db, customer)
    mine = apps[project.slug]
    if mine.running == version.version_number:
        apps[project.slug] = replace(mine, waiting=None, waiting_needs=())
    else:
        apps[project.slug] = replace(
            mine, waiting=version.version_number, waiting_needs=needs_of(db, project, version, _names(db))
        )
    return plan(apps, project.slug, customer.name)


def _names(db: Session) -> dict[str, str]:
    """The slug of each project by its name as a person writes it (a card's „Predpoklad: NEX DualBook 0.5.0“)."""
    return {project.name.casefold(): project.slug for project in db.execute(select(Project)).scalars()}


def installations(db: Session, customer: Customer) -> dict[str, Installation]:
    """Every app of the cockpit at the company of *customer*: what it runs in PROD, since when, and its newest accepted
    version waiting for PROD with what that one needs. An app the company does not have is known by its name only."""
    from backend.services import deploy

    company = deploy._customer_dir_slug(customer)
    names = _names(db)
    theirs: dict[UUID, Customer] = {}
    for row in db.execute(select(Customer).order_by(Customer.created_at)).scalars():
        if deploy._customer_dir_slug(row) == company:
            theirs.setdefault(row.project_id, row)
    theirs[customer.project_id] = customer
    apps: dict[str, Installation] = {}
    for project in db.execute(select(Project)).scalars():
        row = theirs.get(project.id)
        if row is None:
            apps[project.slug] = Installation(app=project.slug, name=project.name)
            continue
        running = deploy.current_version(db, row.id, "prod")
        since, last = db.execute(
            select(func.min(DeployEvent.seq), func.max(DeployEvent.seq)).where(
                DeployEvent.customer_id == row.id,
                DeployEvent.environment == "prod",
                DeployEvent.event_type == "deploy",
                DeployEvent.status.in_(RUNNING_STATUSES),
            )
        ).one()
        accepted = [n for n in deploy.accepted_versions(db, row.id) if running is None or _key(n) > _key(running)]
        waiting = max(accepted, key=_key) if accepted else None
        apps[project.slug] = Installation(
            app=project.slug,
            name=project.name,
            running=running,
            running_links=_links(db, project, running),
            deployed_seq=last,
            since_seq=since,
            waiting=waiting,
            waiting_needs=needs_of(db, project, _version(db, project, waiting), names) if waiting else (),
        )
    return apps


def _version(db: Session, project: Project, number: Optional[str]) -> Optional[Version]:
    if number is None:
        return None
    return db.execute(
        select(Version).where(Version.project_id == project.id, Version.version_number == number)
    ).scalar_one_or_none()


def _links(db: Session, project: Project, number: Optional[str]) -> frozenset[str]:
    """The apps the version *number* of *project* links to in its contract."""
    version = _version(db, project, number)
    if version is None:
        return frozenset()
    return frozenset(need.app for need in needs_of(db, project, version, None))


def needs_of(
    db: Session, project: Project, version: Optional[Version], names: Optional[Mapping[str, str]]
) -> tuple[Need, ...]:
    """What *version* needs of the other apps: the links of its contract and — with *names*, the slug of each project
    by its name — the „Predpoklad:“ of its guide's cards, as the commit it delivered has them; nothing when it has no
    commit (as :func:`skusac.runner.depends_on` reads the links)."""
    from backend.services import claude_agent, delivery_statement, env_contract, uat_guide

    if version is None:
        return ()
    repo = claude_agent.PROJECTS_ROOT / project.slug
    sha, _source = delivery_statement.delivered_commit(db, version, repo)
    if not sha:
        return ()
    text = uat_guide.read_at(repo, sha, env_contract.CONTRACT_FILE)
    required: dict[str, bool] = {}
    for link in env_contract.parse(text).app_links if text is not None else ():
        required[link.project] = required.get(link.project, False) or link.required
    needs = [Need(app=app, required=required[app]) for app in sorted(required) if app != project.slug]
    if names is None:
        return tuple(needs)
    found = uat_guide.for_commit(repo, version.version_number, sha)
    least: dict[str, str] = {}
    for section in found.guide.sections if found.source == uat_guide.GUIDE else ():
        wanted = section.prerequisite
        app = names.get(wanted[0].casefold()) if wanted else None
        if app is not None and app != project.slug and (app not in least or _key(wanted[1]) > _key(least[app])):
            least[app] = wanted[1]
    needs += [Need(app=app, least=least[app], card=True) for app in sorted(least)]
    return tuple(needs)
