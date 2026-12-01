"""DEV-160 — the frontends of a project, in the one place every phase of the cockpit reads them from.

Everywhere in the cockpit a project was one backend and one frontend, while the project type „web“ (CR-V2-005, design
§4.2: backend + administration + a public site) was only a plan written into ``.nex-archetype.json`` that nothing read.
Director 20.10.2026: „Do web FE bude sa prihlasovať pomocou emailu a hesla, a do admin FE len meno a heslo. Ideme
kokpit naučiť stavať projekt s dvoma frontendmi.“

A project's type is a preset of its frontends, so they are derived, never stored twice — the type, the project's login
and its ports decide them:

* **Štandardný** — one frontend: ``frontend/``, service ``frontend``, the project's address and the project's login.
* **Web** — the administration in ``frontend/`` (service ``frontend``, address ``…-admin``, name + password) and the
  public web in ``web/`` (service ``web``, the project's main address, e-mail + password), both on the one backend.

Until every phase knew the second frontend (DEV-160 … DEV-164) the Manažér could neither found a Web project nor switch
one to Web — :data:`WEB_PROJECTS_AVAILABLE`, which DEV-164 opened. Director 20.10.2026 (kroky po jednom): „Súhlasím“.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from sqlalchemy.orm import Session

from backend.core import authz
from backend.db.models.foundation import User
from backend.db.models.project_type_change import ProjectTypeChange
from backend.db.models.projects import Project
from backend.services import port_registry

STANDARD = "standard"
WEB = "web"

#: How a person logs into a frontend.
USERNAME = "username"
EMAIL = "email"
TOKEN = "token"

#: DEV-164 opened Web projects to the Manažér: founding, Vizuál, Verifikácia and deploy know the second frontend. The
#: switch stays so a phase found wanting can close Web again with its reason, without a release of every gate.
WEB_PROJECTS_AVAILABLE = True
WEB_NOT_YET = (
    "Projekt s webom a administráciou NEX Studio Visual ešte nevie postaviť ani nasadiť — učí sa to po krokoch a voľba "
    "Web sa sprístupní, keď bude hotový posledný z nich."
)

#: DEV-522 — what the Manažér sets when founding a project binds it: the type, the sign-in and the frontends do not
#: change while it is made. The one exception is adding the web frontend — by the admin account, before the project's
#: first PROD deploy, with a written reason kept with the change. Director 26.11.2026: „Je neprípustné, aby typ projektu
#: a ďaľšie jeho parametre, ktoré určíme pri zakladaní projektu boli zmenené počas tvorby projektu.“ … „Áno toto
#: považujem za dobré riešenie. Spravme to tak, aby kopit aj do budúcna mal takú funkciu - pridať webový frontend.“
ONLY_ADMIN = "Webový frontend pridáva len účet admin — čo sa nastaví pri založení projektu, sa počas tvorby nemení."
AFTER_PROD = "Projekt už bol nasadený do PROD — jeho typ a frontendy sa po založení nemenia."
NO_REASON = "Napíš, prečo projekt dostáva webový frontend — dôvod sa zapíše."

#: The web's port is this slot of the project's port block (backend = +0, frontend = +1, db = +2). The project
#: template reserves +3 … +5 and uses none of them; +5 is the slot it names for a second web surface.
WEB_PORT_OFFSET = 5


def web_port_for(project_type: str, backend_port: Optional[int]) -> Optional[int]:
    """The web's port of a project of *project_type* on *backend_port*'s block — ``None`` for a project with no web.
    DEV-523: founding a Web project gives it this port, as adding the web frontend does."""
    if project_type != WEB or backend_port is None:
        return None
    return backend_port + WEB_PORT_OFFSET


#: The public web's directory in a Web project (DEV-161: built from the template's ``web-skeleton/``).
WEB_DIRECTORY = "web"


@dataclass(frozen=True)
class Surface:
    """One frontend of a project."""

    #: ``app`` (Štandardný), ``admin`` or ``web`` (Web).
    name: str
    #: What the Manažér reads.
    label: str
    #: Relative to the project's root.
    directory: str
    #: The service in the project's ``docker-compose.yml``.
    service: str
    port: Optional[int]
    #: :data:`USERNAME`, :data:`EMAIL` or :data:`TOKEN`.
    login: str
    #: Appended to the installation's name for this frontend's address; ``""`` = the installation's main address.
    address_suffix: str


def surfaces_of(project: Project) -> tuple[Surface, ...]:
    """The frontends of *project*, derived from its type, login and ports."""
    return _surfaces(project.type, project.auth_mode, project.frontend_port, project.web_port)


#: DEV-171 — a project's type and sign-ins as a person (or Poradca) reads them.
TYPE_WORDS = {STANDARD: "Štandardný", WEB: "Web (administrácia a verejný web)"}
LOGIN_WORDS = {
    USERNAME: "prihlásenie menom a heslom",
    EMAIL: "prihlásenie e-mailom a heslom, registrácia",
    TOKEN: "spúšťa ho NEX Manager tokenom",
}


#: DEV-171 — Poradca read the ports as the installations' addresses and advised telling people a wrong address: the
#: ports serve a run of the project's own compose on ANDROS; UAT and PROD publish none and are reached by address.
PORTS_ARE_LOCAL = (
    "Porty platia pri spustení projektu priamo na ANDROSe (jeho docker-compose.yml); nasadené inštalácie (UAT, PROD) "
    "porty nepublikujú — NEX Studio Visual ich sprístupní na adresách nižšie."
)


def describe(project: Project) -> str:
    """The project's type, its frontends and its ports in one sentence — as the cockpit holds them (DEV-171: Poradca
    judged a Web project's Specification without knowing it was one, nor the port the cockpit gave its web)."""

    def port(number: Optional[int]) -> str:
        return str(number) if number is not None else "nepridelený"

    frontends = "; ".join(
        f"{s.label}: priečinok {s.directory}/, služba {s.service}, {LOGIN_WORDS[s.login]}, port {port(s.port)}"
        for s in surfaces_of(project)
    )
    return (
        f"Typ projektu: {TYPE_WORDS.get(project.type, project.type)}. Frontendy — {frontends}. "
        f"Backend port {port(project.backend_port)}, databáza {port(project.db_port)}. {PORTS_ARE_LOCAL}"
    )


def surfaces_of_type(project_type: str) -> tuple[Surface, ...]:
    """The frontends a project of *project_type* has, without its ports — what a step that knows only the type
    (the scaffold, the smoke check of a build) walks."""
    return _surfaces(project_type, USERNAME, None, None)


def type_of_slug(slug: str) -> Optional[str]:
    """The project's type as the cockpit keeps it (``projects.type``), or None when there is no such project — for
    the steps that know a project only by its slug (a build turn, the smoke check, an installation)."""
    from sqlalchemy import select

    from backend.db.session import SessionLocal

    with SessionLocal() as db:
        return db.execute(select(Project.type).where(Project.slug == slug)).scalar_one_or_none()


def surfaces_of_slug(slug: str) -> tuple[Surface, ...]:
    """The frontends of the project *slug* by its type; a project the cockpit does not know is Štandardný (only the
    cockpit makes a Web project)."""
    return surfaces_of_type(type_of_slug(slug) or STANDARD)


def frontend_directories(project_type: str) -> tuple[str, ...]:
    """The directories of the frontends a project of *project_type* has — what the scaffold builds and every
    per-frontend step (CI, the pre-commit check, nex-shared) walks. Ports and login do not change them."""
    return tuple(surface.directory for surface in surfaces_of_type(project_type))


def _surfaces(
    project_type: str, auth_mode: str, frontend_port: Optional[int], web_port: Optional[int]
) -> tuple[Surface, ...]:
    if project_type == WEB:
        return (
            Surface(
                name="admin",
                label="Administrácia",
                directory="frontend",
                service="frontend",
                port=frontend_port,
                login=USERNAME,
                address_suffix="-admin",
            ),
            Surface(
                name="web",
                label="Web",
                directory=WEB_DIRECTORY,
                service="web",
                port=web_port,
                login=EMAIL,
                address_suffix="",
            ),
        )
    return (
        Surface(
            name="app",
            label="Aplikácia",
            directory="frontend",
            service="frontend",
            port=frontend_port,
            login=TOKEN if auth_mode == TOKEN else USERNAME,
            address_suffix="",
        ),
    )


@dataclass(frozen=True)
class WebSwitch:
    """The frontends a project has, and what adding the web frontend would give it — or why it cannot."""

    refusal: Optional[str]
    web_port: Optional[int]
    #: DEV-522: the frontends the project HAS — a fact, never what it could have.
    surfaces: tuple[Surface, ...]
    #: DEV-522: the frontends it would have after adding the web; empty when it cannot.
    after: tuple[Surface, ...] = ()
    #: DEV-524: what is unsaved when that is the refusal — the answer of ``/git-status`` — so the panel offers
    #: Uložiť / Zahodiť where the admin is; ``None`` for any other refusal.
    unsaved_work: Optional[dict] = None

    @property
    def allowed(self) -> bool:
        return self.refusal is None


def web_switch(db: Session, project: Project, user: User) -> WebSwitch:
    """The frontends *project* has and what adding the web frontend would give it (DEV-522: for the admin account,
    before the first PROD deploy), or the one reason it cannot.

    Asks the port registry about the web's port (the cockpit's table, the reservations and the host) — a port that
    cannot be vouched for is a refusal, not a guess — and the workspace about the files the switch writes."""

    def refused(reason: str) -> WebSwitch:
        return WebSwitch(refusal=reason, web_port=None, surfaces=surfaces_of(project))

    if not WEB_PROJECTS_AVAILABLE:
        return refused(WEB_NOT_YET)
    if project.type == WEB:
        return refused("Projekt už je Web — má administráciu aj web.")
    if not authz.is_admin(user):
        return refused(ONLY_ADMIN)
    from backend.services import deploy  # deploy reads the frontends from here — imported when asked

    if deploy.project_had_prod_deploy(db, project.id):
        return refused(AFTER_PROD)
    if project.auth_mode == TOKEN:
        return refused(
            "Projekt sa prihlasuje tokenom. Web projekt sa prihlasuje heslom — administrácia menom, web e-mailom."
        )
    if project.backend_port is None:
        return refused("Projekt nemá pridelený blok portov, z ktorého by web dostal port.")
    if _agent_at_work(db, project):
        # DEV-161: the switch writes into the workspace the agent is working in.
        return refused("Na projekte práve pracuje agent — prepnúť ho na Web sa dá, až keď stavba zastaví.")
    # DEV-164: the switch refuses unsaved changes in the files it writes — the preview says so before the click.
    from backend.services import web_workspace

    unsaved = web_workspace.unsaved_work(project)
    if unsaved:
        from backend.services import unsaved_work

        try:
            found = unsaved_work.status(project.source_path)
        except (ValueError, OSError):
            found = None
        return WebSwitch(refusal=unsaved, web_port=None, surfaces=surfaces_of(project), unsaved_work=found)

    port = web_port_for(WEB, project.backend_port)
    try:
        verdict = port_registry.describe_port_availability(
            db, port, str(project.id), for_project=(project.slug, project.name)
        )
    except ValueError:
        return refused(f"Port {port} pre web je mimo rozsahu portov projektov.")
    if verdict.state == port_registry.UNKNOWN:
        return refused(f"Či je port {port} pre web voľný, sa teraz nedá overiť — skús to o chvíľu.")
    if not verdict.available:
        return refused(f"Port {port} pre web je obsadený ({verdict.owner or verdict.holder}).")

    return WebSwitch(
        refusal=None,
        web_port=port,
        surfaces=surfaces_of(project),
        after=_surfaces(WEB, project.auth_mode, project.frontend_port, port),
    )


def _agent_at_work(db: Session, project: Project) -> bool:
    """Is an agent working on any version of *project* right now?"""
    from sqlalchemy import select

    from backend.db.models.pipeline import PipelineState
    from backend.db.models.versions import Version

    working = db.execute(
        select(PipelineState.id)
        .join(Version, Version.id == PipelineState.version_id)
        .where(Version.project_id == project.id, PipelineState.status == "agent_working")
        .limit(1)
    ).first()
    return working is not None


def switch_to_web(db: Session, project: Project, *, user: User, reason: Optional[str]) -> WebSwitch:
    """Add the web frontend to *project* and keep the change with who and why. Raises ``ValueError`` with the reason
    when it cannot — DEV-522: the admin account only, before the first PROD deploy, with a written reason."""
    preview = web_switch(db, project, user)
    if not preview.allowed:
        raise ValueError(preview.refusal)
    why = (reason or "").strip()
    if not why:
        raise ValueError(NO_REASON)
    db.add(
        ProjectTypeChange(
            project_id=project.id,
            previous_type=project.type,
            type=WEB,
            web_port=preview.web_port,
            changed_by=user.id,
            reason=why,
        )
    )
    project.type = WEB
    project.web_port = preview.web_port
    db.flush()
    return WebSwitch(refusal=None, web_port=preview.web_port, surfaces=surfaces_of(project))
