"""Service layer for the per-project Customers registry (v2.0.0, CR-V2-025).

Implements design §3.2 ("Zákazníci") — the project-scoped registry of customers
that run the app on their own UAT + PROD instance / DB / data. Every method
takes ``db: Session`` first and only ``flush()``es; commit/rollback is the
router's job (mirrors :mod:`backend.services.version`). Errors surface as
:class:`ValueError` for the router to map to HTTP status codes.

**Secret governance (CLAUDE.md §4/§5, OQ-5).** Per-customer secrets are NEVER
stored on a ``customers`` column. When a caller supplies ``secret``, the
service routes it to the existing credentials store
(:mod:`backend.services.credentials`) and records only the resulting
``credential_id`` POINTER on the customer row. The secret value is never
returned, never logged, and never written back into source. ``CustomerRead``
exposes only a ``has_secret`` boolean.

**No internal/external branch (design §3.2).** Internal apps register
**ICC s.r.o.** through the identical :func:`create` path as any external
customer — there is exactly one code path.

**One value, or one for UAT and one for PROD (DEV-873).** A setting holds in UAT and PROD alike unless the Manažér gave
it a PROD value of its own — or an empty one, which switches it off in PROD. Which value holds where is decided in one
place, :func:`environment_values`; the deploy, its readiness, the matrix, Sprievodca and Poradca all read it.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Mapping, Optional, Union
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.core.errors import ConflictError, NotFoundError
from backend.db.models.customers import Customer, CustomerSecretReveal
from backend.db.models.deploy import DeployEvent
from backend.db.models.foundation import User
from backend.db.models.projects import Project
from backend.schemas.credentials import CredentialCreate
from backend.schemas.customer import CustomerCreate, CustomerUpdate
from backend.services import credentials as credentials_service
from backend.services import env_contract, prod_machines


def _credential_filename(project_id: UUID, slug: str) -> str:
    """Deterministic, flat credentials-store filename for a customer's secret.

    Flat name (no slashes) per the credentials store's flat-directory invariant.
    Project-id + customer-slug keeps it unique across projects that reuse a slug.
    """
    return f"customer-{project_id}-{slug}.md"


def _store_secret(db: Session, project_id: UUID, slug: str, secret: str) -> UUID:
    """Persist ``secret`` to the credentials store, returning its credential_id.

    The secret VALUE goes only to the ``ri``-gated credentials store
    (on-disk file, mode 0600); only the returned pointer is kept by the caller.
    Never logs or returns the secret itself.
    """
    cred = credentials_service.create(
        db,
        CredentialCreate(
            title=f"Customer secret: {slug}",
            filename=_credential_filename(project_id, slug),
            content=secret,
        ),
    )
    return cred.id


def _settings_filename(project_id: UUID, slug: str, *, prod: bool = False) -> str:
    """DEV-72: where a customer's ``@customer-secret`` values live in the credentials store (one JSON object). DEV-873:
    the PROD values of their own in a file of their own."""
    return f"customer-{project_id}-{slug}-settings{'-prod' if prod else ''}.md"


def project_contract(db: Session, project_id: UUID) -> env_contract.Contract:
    """What the project's ``.env.example`` asks of each customer — read from the same working tree the deploy
    renders from."""
    from backend.services import claude_agent

    project = db.get(Project, project_id)
    if project is None:
        raise NotFoundError(f"Projekt {project_id} neexistuje.")
    return env_contract.for_project(claude_agent.PROJECTS_ROOT / project.slug)


def _written(prod: Optional[Mapping[str, Optional[str]]]) -> list[str]:
    """DEV-873 — the variables a PROD map gives a value (an empty one too); ``None`` only takes a PROD value away, which
    is allowed also for a variable the app no longer declares."""
    return [k for k, v in (prod or {}).items() if v is not None]


def _check_settings(db: Session, project_id: UUID, data: Union[CustomerCreate, CustomerUpdate]) -> None:
    """Only what the app declares, and of the kind it declares, may be stored — nothing else ever reaches its
    ``.env``, and a secret never lands readable on the customer row. DEV-873: the same rule for the PROD values."""
    settings = [*(data.settings or {}), *_written(data.settings_prod)]
    secrets = [*(data.secret_settings or {}), *_written(data.secret_settings_prod)]
    if not settings and not secrets:
        return
    bad = env_contract.undeclared(project_contract(db, project_id), settings, secrets)
    if bad:
        raise ValueError(
            "Aplikácia tieto nastavenia zákazníka nedeklaruje (alebo ich deklaruje ako iný druh): " + ", ".join(bad)
        )


def _read_secret_map(db: Session, credential_id: Optional[UUID]) -> dict[str, str]:
    """One JSON object of secret settings in the credentials store, every value as it is stored (an empty one too)."""
    if credential_id is None:
        return {}
    try:
        content = credentials_service.read_content(db, credential_id).content
        data = json.loads(content)
    except (ValueError, OSError):
        return {}
    return {str(k): str(v) if v else "" for k, v in data.items()} if isinstance(data, dict) else {}


def read_secret_settings(db: Session, customer: Customer) -> dict[str, str]:
    """The customer's ``@customer-secret`` values — for the deploy only; never returned over the API."""
    return {k: v for k, v in _read_secret_map(db, customer.settings_credential_id).items() if v}


def read_secret_settings_prod(db: Session, customer: Customer) -> dict[str, str]:
    """DEV-873 — the customer's own PROD values of ``@customer-secret`` settings, an empty one = switched off in PROD.
    For the deploy only; never returned over the API."""
    return _read_secret_map(db, customer.settings_prod_credential_id)


def _in_environment(
    base: Mapping[str, str], prod: Mapping[str, str], environment: str
) -> tuple[dict[str, str], frozenset[str]]:
    """DEV-873 — THE rule of which value holds where. UAT always gets the base value. PROD gets its own value where it
    has one and the base value elsewhere; an empty PROD value is the setting switched off in PROD. Returns the values
    (only the non-empty ones) and the variables switched off."""
    own = prod if environment == "prod" else {}
    values = {k: v for k, v in {**base, **own}.items() if v}
    return values, frozenset(k for k, v in own.items() if not v)


@dataclass(frozen=True)
class EnvironmentValues:
    """DEV-873 — what a customer's installation in one environment gets of the settings the app declares."""

    #: ``{VARIABLE: value}`` handed to the installation — limited to what the app declares
    #: (:func:`env_contract.customer_values`).
    values: dict[str, str]
    #: The declared settings switched off in this environment (an empty PROD value): the installation must not have
    #: them, whatever it has from before.
    switched_off: frozenset[str]


def environment_values(
    db: Session, contract: env_contract.Contract, customer: Customer, environment: str
) -> EnvironmentValues:
    """DEV-873 — the customer's settings as its installation in ``environment`` (``uat`` / ``prod``) gets them. The one
    reading of them for the deploy, its readiness (the matrix, Sprievodca) and Poradca."""
    plain, plain_off = _in_environment(customer.settings or {}, customer.settings_prod or {}, environment)
    secrets, secrets_off = _in_environment(
        read_secret_settings(db, customer),
        read_secret_settings_prod(db, customer) if environment == "prod" else {},
        environment,
    )
    undeclared = env_contract.undeclared(contract, sorted(plain_off), sorted(secrets_off))
    return EnvironmentValues(
        values=env_contract.customer_values(contract, plain, secrets),
        switched_off=(plain_off | secrets_off) - set(undeclared),
    )


def plain_settings_in(customer: Customer, environment: str) -> dict[str, str]:
    """DEV-873 — the customer's plain (``@customer``) settings in ``environment``, by the same rule as
    :func:`environment_values`, for a reader that needs no secret."""
    return _in_environment(customer.settings or {}, customer.settings_prod or {}, environment)[0]


def reveal_secret(db: Session, customer: Customer, key: str, user: User) -> str:
    """DEV-437 — one stored secret of the customer, for the Administrator's eye on the customer card: a setting the app
    marks ``@customer-secret``, or the initial admin password (``ADMIN_INITIAL_PASSWORD``). The showing is recorded —
    who, which, when — never the value. The caller checks it is the Administrator.

    Raises:
        NotFoundError: the customer has no such stored secret.
    """
    if key == env_contract.LEGACY_ADMIN_PASSWORD:
        value = credentials_service.read_content(db, customer.credential_id).content if customer.credential_id else None
    else:
        value = read_secret_settings(db, customer).get(key)
    if not value:
        raise NotFoundError(f"Zákazník nemá uložené tajomstvo {key}.")
    db.add(CustomerSecretReveal(customer_id=customer.id, key=key, user_id=user.id))
    return value


def secret_setting_keys(db: Session, customer: Customer) -> list[str]:
    """Which ``@customer-secret`` settings have a value — names only, for the form's „uložené“."""
    return sorted(read_secret_settings(db, customer))


def prod_secret_setting_keys(db: Session, customer: Customer) -> tuple[list[str], list[str]]:
    """DEV-873 — which ``@customer-secret`` settings have a PROD value of their own stored, and which are switched off
    in PROD — names only."""
    prod = read_secret_settings_prod(db, customer)
    return sorted(k for k, v in prod.items() if v), sorted(k for k, v in prod.items() if not v)


def _write_secret_settings(
    db: Session,
    project_id: UUID,
    slug: str,
    credential_id: Optional[UUID],
    values: Mapping[str, str],
    *,
    prod: bool = False,
) -> UUID:
    content = json.dumps(dict(values), ensure_ascii=False, sort_keys=True)
    if credential_id is not None:
        credentials_service.write_content(db, credential_id, content)
        return credential_id
    cred = credentials_service.create(
        db,
        CredentialCreate(
            title=f"Customer settings{' for PROD' if prod else ''}: {slug}",
            filename=_settings_filename(project_id, slug, prod=prod),
            content=content,
        ),
    )
    return cred.id


def _merged_prod(stored: Optional[Mapping[str, str]], given: Mapping[str, Optional[str]]) -> Optional[dict[str, str]]:
    """DEV-873 — the PROD values after an edit: a given value replaces the stored one (blank = ``""``, switched off in
    PROD), ``None`` takes the PROD value away (the same as UAT again), the rest stays. No PROD value left = ``None``."""
    merged = dict(stored or {})
    for key, value in given.items():
        if value is None:
            merged.pop(key, None)
        else:
            merged[key] = value if value.strip() else ""
    return merged or None


def _plain_settings(values: Optional[Mapping[str, str]]) -> Optional[dict[str, str]]:
    """An empty value removes the setting; an empty map is no settings at all."""
    if values is None:
        return None
    kept = {k: v for k, v in values.items() if v and v.strip()}
    return kept or None


def list_customers(db: Session, project_id: UUID) -> list[Customer]:
    """Return every customer of ``project_id``, newest first."""
    stmt = select(Customer).where(Customer.project_id == project_id).order_by(Customer.created_at.desc())
    return list(db.execute(stmt).scalars().all())


def get_by_id(db: Session, customer_id: UUID) -> Customer:
    """Return one customer by primary key.

    Raises:
        ValueError: If no customer with ``customer_id`` exists (router → 404).
    """
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise NotFoundError(f"Zákazník {customer_id} neexistuje.")
    return customer


def _get_by_project_and_slug(db: Session, project_id: UUID, slug: str) -> Optional[Customer]:
    """Internal helper — look up a customer by the unique (project_id, slug) pair."""
    stmt = select(Customer).where(Customer.project_id == project_id, Customer.slug == slug)
    return db.execute(stmt).scalar_one_or_none()


_INSTANCE_DIR_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")


def _assert_deploy_safe_instance_dir(dir_slug: str) -> None:
    """Refuse an instance directory the deploy path cannot use.

    Mirrors ``uat_provisioner.validate_uat_slug`` (``^[a-z0-9][a-z0-9-]*$``) — no more and no less,
    so the form never rejects something that would in fact deploy.
    """
    if not _INSTANCE_DIR_RE.match(dir_slug):
        raise ValueError(
            f"Z údajov zákazníka vychádza názov priečinka {dir_slug!r}, ktorý sa pri nasadzovaní "
            "nedá použiť. Povolené sú len malé písmená bez diakritiky, číslice a spojovník, "
            "pričom prvý znak musí byť písmeno alebo číslica."
        )


def _instance_dir_slug(subdomain: Optional[str], slug: str) -> str:
    """The instance DIRECTORY a customer resolves to — mirrors ``deploy._customer_dir_slug``.

    Kept as a local one-liner rather than importing :mod:`backend.services.deploy`
    (which pulls in the provisioner / runner) — the formula is one expression and
    the mirroring is asserted by a test.
    """
    return (subdomain or slug).strip().lower()


def _find_instance_dir_conflict(
    db: Session,
    project_id: UUID,
    dir_slug: str,
    *,
    exclude_id: Optional[UUID] = None,
) -> Optional[Customer]:
    """Return the customer in ``project_id`` already occupying ``dir_slug``, if any.

    The DB unique constraint covers ``(project_id, slug)`` only — but the deploy path
    keys the instance directory, Traefik host and instance slug on
    ``(subdomain or slug).lower()``. So two DIFFERENT slugs sharing one subdomain (or a
    subdomain equal to another customer's slug) collide on ONE directory: the second
    deploy silently lands on the first customer's instance. That is unrecoverable
    through the UI and near-undiagnosable — refuse it at registration instead.

    Scanned in Python rather than SQL: the comparison is over the DERIVED value
    (``coalesce`` + ``lower``) and a project's customer list is small (single digits).
    """
    for other in list_customers(db, project_id):
        if exclude_id is not None and other.id == exclude_id:
            continue
        if _instance_dir_slug(other.subdomain, other.slug) == dir_slug:
            return other
    return None


def create(db: Session, project_id: UUID, data: CustomerCreate) -> Customer:
    """Register a new customer for ``project_id`` (design §3.2).

    Validates the project exists, the ``(project_id, slug)`` pair is free, and the
    customer's derived instance directory ``(subdomain or slug)`` is not already
    taken by another customer of the project.
    If ``data.secret`` is supplied, it is written to the credentials store and
    only the resulting ``credential_id`` is recorded — the secret value never
    touches a ``customers`` column (CLAUDE.md §4/§5, OQ-5).

    Raises:
        ValueError: project not found, a customer with the same slug already
            exists in the project, or another customer already resolves to the
            same instance directory (router → 404 / 409).
    """
    if db.get(Project, project_id) is None:
        raise NotFoundError(f"Projekt {project_id} neexistuje.")

    if _get_by_project_and_slug(db, project_id, data.slug) is not None:
        raise ConflictError(f"Zákazník so slugom {data.slug!r} už v tomto projekte je.")

    dir_slug = _instance_dir_slug(data.subdomain, data.slug)
    conflict = _find_instance_dir_conflict(db, project_id, dir_slug)
    if conflict is not None:
        raise ConflictError(
            f"Zákazník {conflict.slug!r} už v tomto projekte je s priečinkom inštalácie {dir_slug!r} — dvaja "
            "zákazníci nemôžu zdieľať jeden priečinok inštalácie."
        )

    _check_settings(db, project_id, data)

    credential_id: UUID | None = None
    if data.secret:
        credential_id = _store_secret(db, project_id, data.slug, data.secret)
    settings_credential_id: UUID | None = None
    secret_values = {k: v for k, v in (data.secret_settings or {}).items() if v}
    if secret_values:
        settings_credential_id = _write_secret_settings(db, project_id, data.slug, None, secret_values)
    settings_prod_credential_id: UUID | None = None
    secret_prod = _merged_prod(None, data.secret_settings_prod or {})  # DEV-873
    if secret_prod:
        settings_prod_credential_id = _write_secret_settings(db, project_id, data.slug, None, secret_prod, prod=True)

    prod_host = prod_machines.check(data.prod_host)  # DEV-274 — before anything is written
    language = _checked_language(db, project_id, data.language)  # DEV-395
    customer = Customer(
        project_id=project_id,
        name=data.name,
        slug=data.slug,
        subdomain=data.subdomain,
        integrations=data.integrations,
        notes=data.notes,
        prod_host=prod_host or None,
        language=language or None,
        credential_id=credential_id,
        settings=_plain_settings(data.settings),
        settings_credential_id=settings_credential_id,
        settings_prod=_merged_prod(None, data.settings_prod or {}),  # DEV-873
        settings_prod_credential_id=settings_prod_credential_id,
    )
    db.add(customer)
    db.flush()
    return customer


def _checked_language(db: Session, project_id: UUID, language: Optional[str]) -> Optional[str]:
    """DEV-395 — the customer's starting language as it is stored: ``None`` unchanged, ``""`` the app's main language,
    else one of the languages the project's app speaks (refused with a sentence otherwise)."""
    from backend.services import app_languages

    if not language:
        return language
    speaks = list(db.execute(select(Project.languages).where(Project.id == project_id)).scalar_one_or_none() or [])
    if language not in speaks:
        raise ValueError(
            f"Aplikácia nehovorí jazykom „{app_languages.name_of(language)}“ — hovorí: "
            f"{app_languages.describe(speaks or list(app_languages.DEFAULT_LANGUAGES))}."
        )
    return language


def update(db: Session, customer_id: UUID, data: CustomerUpdate) -> Customer:
    """Partially update a customer's mutable fields.

    Allowed: ``name``, ``slug``, ``subdomain``, ``integrations``, ``notes`` and
    a write-only ``secret`` rotation. ``id`` / ``project_id`` / timestamps are
    immutable. Supplying ``secret`` overwrites the stored credentials-store
    content (or creates it if the customer had none); the value is never
    persisted on the row or echoed back.

    Raises:
        ValueError: customer not found, the new slug collides with another
            customer in the same project, or the edit would make this customer
            resolve to another customer's instance directory (router → 404 / 409).
    """
    customer = get_by_id(db, customer_id)
    _check_settings(db, customer.project_id, data)
    # DEV-274 — the machine is checked with every other conflict, before any mutation.
    new_prod_host = prod_machines.check(data.prod_host) if data.prod_host is not None else None
    new_language = _checked_language(db, customer.project_id, data.language)  # DEV-395

    # Every conflict check runs BEFORE any mutation — a rejected edit must leave the
    # in-session row untouched, not half-applied waiting on the router's rollback.
    if data.slug is not None and data.slug != customer.slug:
        existing = _get_by_project_and_slug(db, customer.project_id, data.slug)
        if existing is not None and existing.id != customer.id:
            raise ConflictError(f"Zákazník so slugom {data.slug!r} už v tomto projekte je.")

    # ``None`` = field omitted from the PATCH → the stored value stays in force.
    new_slug = data.slug if data.slug is not None else customer.slug
    new_subdomain = data.subdomain if data.subdomain is not None else customer.subdomain
    dir_slug = _instance_dir_slug(new_subdomain, new_slug)
    # Only an edit that MOVES the customer to a different instance directory is checked. A row that
    # already collides (registered before this guard existed) must stay editable — otherwise every save
    # would be refused, including the subdomain change that would resolve the collision, and the person
    # would be locked out of their own record with no way forward.
    if dir_slug != _instance_dir_slug(customer.subdomain, customer.slug):
        # The EFFECTIVE label is what deploy validates, so it is checked here rather than per field
        # on the schema: a legacy row with slug ``icc.sk`` and subdomain ``icc`` resolves to ``icc``
        # and deploys fine, and refusing its slug on the schema would block every unrelated edit.
        # An edit that MOVES the customer must still land somewhere deploy can use — otherwise the
        # mistake surfaces days later as a failed deploy, far from the form where it was made.
        _assert_deploy_safe_instance_dir(dir_slug)
        conflict = _find_instance_dir_conflict(db, customer.project_id, dir_slug, exclude_id=customer.id)
        if conflict is not None:
            raise ConflictError(
                f"Zákazník {conflict.slug!r} už v tomto projekte je s priečinkom inštalácie {dir_slug!r} — dvaja "
                "zákazníci nemôžu zdieľať jeden priečinok inštalácie."
            )

    if data.slug is not None:
        customer.slug = data.slug

    if data.name is not None:
        customer.name = data.name
    if data.subdomain is not None:
        customer.subdomain = data.subdomain
    if data.integrations is not None:
        customer.integrations = data.integrations
    if data.notes is not None:
        customer.notes = data.notes
    if new_prod_host is not None:
        customer.prod_host = new_prod_host or None
    if new_language is not None:
        customer.language = new_language or None

    if data.secret is not None:
        if customer.credential_id is not None:
            credentials_service.write_content(db, customer.credential_id, data.secret)
        else:
            customer.credential_id = _store_secret(db, customer.project_id, customer.slug, data.secret)

    if data.settings is not None:
        customer.settings = _plain_settings(data.settings)
    new_secrets = {k: v for k, v in (data.secret_settings or {}).items() if v}
    if new_secrets:
        # Write-only: what was not given again stays — the form never has the old values to send back.
        merged = {**read_secret_settings(db, customer), **new_secrets}
        customer.settings_credential_id = _write_secret_settings(
            db, customer.project_id, customer.slug, customer.settings_credential_id, merged
        )
    # DEV-873 — the PROD values are merged: what was not named stays, ``None`` takes one away.
    if data.settings_prod:
        customer.settings_prod = _merged_prod(customer.settings_prod, data.settings_prod)
    if data.secret_settings_prod:
        merged_prod = _merged_prod(read_secret_settings_prod(db, customer), data.secret_settings_prod) or {}
        if merged_prod or customer.settings_prod_credential_id is not None:
            customer.settings_prod_credential_id = _write_secret_settings(
                db, customer.project_id, customer.slug, customer.settings_prod_credential_id, merged_prod, prod=True
            )

    db.flush()
    return customer


def update_uat_settings(db: Session, customer_id: UUID, settings: Mapping[str, str]) -> tuple[Customer, list[str]]:
    """DEV-929 — a UAT tester changes what the customer's UAT installation gets of the plain (``@customer``) settings;
    PROD keeps exactly what it had.

    Only the variables named change (an empty value takes one away); the others stay. A setting without a PROD value
    of its own gets in PROD the base value (DEV-873), so before the base value of such a setting changes, its value so
    far becomes its PROD value — an empty one (the setting switched off in PROD) where it had none. The Manažér then
    reads it on the customer's card as a PROD value of its own. Director 25.12.2026: „Súhlasím, chcem aby v UAT si
    mal právo všetko robiť. UAT je len testovcie prostredie.“

    Returns the customer and the variables whose UAT value changed.

    Raises:
        ValueError: customer not found, or a variable the app does not declare as a plain setting.
    """
    customer = get_by_id(db, customer_id)
    bad = env_contract.undeclared(project_contract(db, customer.project_id), list(settings), [])
    if bad:
        raise ValueError(
            "Aplikácia tieto nastavenia zákazníka nedeklaruje (alebo ich deklaruje ako iný druh): " + ", ".join(bad)
        )
    old = dict(customer.settings or {})
    new = dict(old)
    for key, value in settings.items():
        if value and value.strip():
            new[key] = value
        else:
            new.pop(key, None)
    changed = sorted(key for key in settings if old.get(key) != new.get(key))
    prod = dict(customer.settings_prod or {})
    for key in changed:
        prod.setdefault(key, old.get(key, ""))
    customer.settings = new or None
    customer.settings_prod = prod or None
    db.flush()
    return customer, changed


def delete(db: Session, customer_id: UUID) -> None:
    """Delete a customer registry row and its stored secrets (if any).

    The customer's credentials-store entries (DB row + on-disk file) — the admin password, the settings' secrets and
    (DEV-873) the PROD settings' secrets — are removed so no orphan secret survives. ``ON DELETE SET NULL`` on the
    pointers is the defensive fallback; here we delete the credentials explicitly.

    Refuses a customer that has a DEPLOY HISTORY. ``deploy_events.customer_id`` is ``ON DELETE
    CASCADE`` (migration 076), so deleting the row silently erases every deploy and accept event
    recorded for that customer — and those rows are not merely history: the project hard-delete guard
    reads them to decide whether a project still has a live PROD deployment. Deleting a customer
    therefore destroyed the evidence a DIFFERENT safety check depends on, and the next hard delete
    would find a clean slate and proceed. Nothing warned; the cascade is silent by design.

    A customer with deployments is a customer with something running. If the intent really is to
    remove them, the deployments come down first — which is a deliberate act, not a side effect.

    Raises:
        ValueError: customer not found (router → 404), or the customer still has deploy events
            (router → 409).
    """
    customer = get_by_id(db, customer_id)
    # Every secret of the customer goes with it — the admin password, the settings' and (DEV-873) the PROD settings'.
    credential_ids = [
        c
        for c in (customer.credential_id, customer.settings_credential_id, customer.settings_prod_credential_id)
        if c is not None
    ]

    event_count = db.scalar(select(func.count()).select_from(DeployEvent).where(DeployEvent.customer_id == customer_id))
    if event_count:
        raise ConflictError(
            f"Zákazník má v evidencii {event_count} záznamov o nasadení, ktoré by sa spolu s ním "
            "nenávratne zmazali — a práve tie rozhodujú, či sa projekt smie zmazať. Najprv zruš nasadenia "
            "tohto zákazníka, potom ho odstráň."
        )

    db.delete(customer)
    db.flush()

    for credential_id in credential_ids:
        try:
            credentials_service.delete(db, credential_id)
        except ValueError:
            # The credential was already gone — nothing to clean up.
            pass
