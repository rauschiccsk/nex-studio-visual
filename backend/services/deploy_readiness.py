"""DEV-584, DEV-585 — what a customer still lacks before an app may be deployed for them in an environment.

Read the same way by the deploy matrix (before the click, so the customer's row asks for it right there), by the deploy
itself (before any teardown) and by Sprievodca (its sentence). 01.12.2026 the Director met NEX Finance's missing
settings only after „Nasadiť“, in a sentence that sent him out of Sprievodca to Zákazníci; two of them were the address
and the key of NEX DualBook, which ran nowhere yet. Director: „Ak nejaké nastavenia chýbajú Sprievodca musí ich
vypítať, aby nebolo potrebné opustiť Sprievodcu“ — on the proposal: „Súhlasím“.

Three things can be missing:

* a required ``@customer`` / ``@customer-secret`` setting the Manažér has not entered (the row asks for it) — DEV-873:
  in that environment, so a required setting switched off in PROD is missing for PROD;
* the „Inicializačné heslo administrátora“ of an app that founds its admin from it (the legacy contract);
* a required link (``@app-url`` / ``@app-secret``) to another app of the cockpit that does not run for the customer in
  that environment — NEX Studio Visual fills the link itself, once that app is deployed there.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db.models.customers import Customer
from backend.db.models.projects import Project
from backend.services import env_contract

ENVIRONMENT_NAMES = {"uat": "UAT", "prod": "PROD"}

#: DEV-590 — the app is named: a company is a customer of each app apart (MÁGERSTAV of four), and a setting entered
#: in the row is that app's, for UAT and PROD alike (DEV-873: unless it has a PROD value of its own). 01.12.2026 the
#: Director: „…nie je mi jasné pre ktorú aplikáciu treba vytvoriť Claude token“.
SETTINGS_MISSING = "Aplikácii {app} u zákazníka {customer} chýba {what} — doplň to priamo v jeho riadku."
APPS_FIRST = (
    "{app} potrebuje u zákazníka {customer} najprv {apps} v {environment} — nasaď ich tam; prepojenie potom "
    "NEX Studio Visual doplní samo."
)
#: DEV-1130 — a few words why the deploy cannot go yet, where the strip „Rozpracované“ would say „čaká na nasadenie do
#: PROD“ of an accepted version. 30.12.2026 NEX Finance 1.0.0 at MÁGERSTAV — accepted, needing NEX DualBook in PROD,
#: which runs nowhere there.
WAITS_FOR_APPS = "čaká na {apps} v {environment}"
WAITS_FOR_SETTINGS = "v {environment} chýba {what}"


@dataclass(frozen=True)
class MissingApp:
    """An app of the cockpit the deployed one needs at the same customer, in the same environment."""

    slug: str
    #: The project's name — or its slug, when the cockpit has no project of that slug.
    name: str


@dataclass(frozen=True)
class Readiness:
    #: Required settings the Manažér enters and has not.
    settings: list[env_contract.Setting] = field(default_factory=list)
    #: DEV-873 — the settings switched off in this environment (an empty PROD value); among ``settings`` they are
    #: missing for that reason, and a value entered for them in the row is this environment's own.
    switched_off: frozenset[str] = frozenset()
    #: The app founds its admin from the customer's „Inicializačné heslo administrátora“ and there is none.
    admin_password: bool = False
    apps: list[MissingApp] = field(default_factory=list)

    @property
    def ready(self) -> bool:
        return not (self.settings or self.admin_password or self.apps)


def same_customer(db: Session, project: Project, customer: Customer) -> Optional[Customer]:
    """The customer of ``project`` whose installations live in the same folder as ``customer``'s — the same company
    (installations are ``<root>/<customer>/<project>``, :func:`uat_provisioner.instance_dir_for`)."""
    from backend.services import deploy  # deploy reads readiness — asked only here

    wanted = deploy._customer_dir_slug(customer)
    for other in db.execute(select(Customer).where(Customer.project_id == project.id)).scalars():
        if deploy._customer_dir_slug(other) == wanted:
            return other
    return None


def missing_apps(
    db: Session, contract: env_contract.Contract, customer: Customer, environment: str
) -> list[MissingApp]:
    """The apps a required link points to that do not run for the customer in ``environment`` — by the cockpit's own
    record of their deploys, as the matrix shows them."""
    from backend.services import deploy  # deploy reads readiness — asked only here

    missing: list[MissingApp] = []
    seen: set[str] = set()
    for link in contract.app_links:
        if not link.required or link.project in seen:
            continue
        seen.add(link.project)
        other = db.execute(select(Project).where(Project.slug == link.project)).scalar_one_or_none()
        theirs = same_customer(db, other, customer) if other is not None else None
        if theirs is None or deploy.current_version(db, theirs.id, environment) is None:
            missing.append(MissingApp(slug=link.project, name=other.name if other is not None else link.project))
    return missing


def of_customer(
    db: Session,
    contract: env_contract.Contract,
    customer: Customer,
    environment: str,
    *,
    legacy_admin: bool,
) -> Readiness:
    """What ``customer`` lacks before the app may be deployed for them in ``environment``; ``legacy_admin`` — the app
    founds its admin from ``ADMIN_INITIAL_PASSWORD`` (:func:`env_contract.declares_legacy_admin`). DEV-873: by the
    values of that environment."""
    from backend.services import customer as customer_service

    here = customer_service.environment_values(db, contract, customer, environment)
    return Readiness(
        settings=[
            s
            for s in contract.of_kind(env_contract.CUSTOMER, env_contract.CUSTOMER_SECRET)
            if s.required and not here.values.get(s.key)
        ],
        switched_off=here.switched_off,
        admin_password=legacy_admin and customer.credential_id is None,
        apps=missing_apps(db, contract, customer, environment),
    )


def sentences(readiness: Readiness, *, app: str, customer: str, environment: str) -> list[str]:
    """What the Manažér reads of it — in Sprievodca and under the customer's row."""
    said: list[str] = []
    what = [env_contract.label_in(s, readiness.switched_off) for s in readiness.settings]
    if readiness.admin_password:
        what.insert(0, env_contract.ADMIN_PASSWORD_LABEL)
    if what:
        said.append(SETTINGS_MISSING.format(app=app, customer=customer, what="; ".join(what)))
    if readiness.apps:
        said.append(
            APPS_FIRST.format(
                app=app,
                customer=customer,
                apps=", ".join(one.name for one in readiness.apps),
                environment=ENVIRONMENT_NAMES.get(environment, environment),
            )
        )
    return said


def in_short(readiness: Readiness, *, environment: str) -> Optional[str]:
    """DEV-1130 — :func:`sentences` in a few words for the strip: the apps that must run first (nothing on this
    project's page can do that), else what the Manažér enters; ``None`` when nothing is missing."""
    name = ENVIRONMENT_NAMES.get(environment, environment)
    if readiness.apps:
        return WAITS_FOR_APPS.format(apps=", ".join(one.name for one in readiness.apps), environment=name)
    what = [env_contract.label_in(s, readiness.switched_off) for s in readiness.settings]
    if readiness.admin_password:
        what.insert(0, env_contract.ADMIN_PASSWORD_LABEL)
    return WAITS_FOR_SETTINGS.format(environment=name, what="; ".join(what)) if what else None
