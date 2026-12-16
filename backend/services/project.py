"""Service layer for :class:`~backend.db.models.projects.Project`.

Provides the synchronous CRUD surface used by API routers. All methods accept
``db: Session`` as the first argument and only ever call ``session.flush()`` —
transaction commit is the router's responsibility. Errors are signalled via
``ValueError`` so the router can translate them to the appropriate HTTP
status code.

Design notes (per DESIGN.md §1.3 / §2.2 and :mod:`backend.db.models.projects`):
    * ``id``, ``created_at`` and ``updated_at`` are server-managed and
      therefore immutable from the service layer.
    * ``name`` and ``slug`` are both ``UNIQUE`` — :func:`create` and
      :func:`update` validate these constraints before :meth:`Session.flush`
      so the router receives a clean :class:`ValueError` rather than a raw
      :class:`~sqlalchemy.exc.IntegrityError`.
    * ``type`` is constrained by a CHECK (``standard`` | ``web``) and is
      immutable after creation — the archetype/surface composition cannot
      be swapped later. The Pydantic ``ProjectType`` literal mirrors the
      DB constraint.
    * ``auth_mode`` is constrained by a CHECK (``password`` | ``token``),
      mandatory at creation and immutable thereafter — it fixes the login
      flavour wired onto every surface. The Pydantic ``ProjectAuthMode``
      literal mirrors the DB constraint.
    * ``status`` is constrained by a CHECK (``active`` | ``archived`` |
      ``paused``). The Pydantic ``ProjectStatus`` literal mirrors the DB
      constraint, so the service does not need to revalidate it — if an
      invalid value ever reaches the service (e.g. a bypassed schema) the
      DB CHECK will reject it on flush.
    * ``slug`` is immutable via :class:`ProjectUpdate` because DESIGN.md
      §2.2 specifies slugs are auto-generated from ``name`` at creation
      and stable thereafter (URLs, filesystem paths, KB locations all
      depend on slug).
    * ``type`` and ``auth_mode`` are archetype/login presets — immutable
      after creation (excluded from :class:`ProjectUpdate`).
    * ``created_by`` is an audit column — immutable after creation.
    * Every inbound FK to ``projects.id`` uses ``ON DELETE CASCADE``
      (``raw_specifications``,
      ``professional_specifications``, ``design_documents``, ``kb_documents``,
      ``architect_sessions``, ``epics``, ``bugs``, ``delegations``,
      ``report_configs``). No RESTRICT
      dependency checks are required — deleting a project cleanly
      removes every dependent row via DB-level cascade.
    * List filters (``status``, ``type``, ``created_by``) support the
      dashboard / settings-page project list UI — "show all active web
      projects", "show all projects owned by a user", etc.
"""

from __future__ import annotations

from typing import NamedTuple, Optional
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.core.errors import ConflictError, NotFoundError
from backend.db.models.deploy import RUNNING_STATUSES, DeployEvent
from backend.db.models.foundation import User
from backend.db.models.project_assignments import ProjectAssignment
from backend.db.models.projects import Project
from backend.schemas.project import (
    ProjectCreate,
    ProjectStatus,
    ProjectType,
    ProjectUpdate,
)
from backend.services import project_brand, project_surfaces
from backend.services import system_setting as system_setting_service

#: The project's ports — held in the port ledger (the projects table).
PORT_FIELDS = ("backend_port", "frontend_port", "db_port")

#: Why an assigned port cannot be emptied (shown to the person on the settings screen, DEV-324).
ASSIGNED_PORT_STAYS = (
    "Pridelený port sa nedá vymazať — NEX Studio Visual ho drží v evidencii portov, aby ho nedostal iný projekt, "
    "kým na ňom beží inštalácia. Zmeniť ho na iné číslo môžeš."
)


def list_projects(
    db: Session,
    *,
    status: Optional[ProjectStatus] = None,
    type: Optional[ProjectType] = None,
    created_by: Optional[UUID] = None,
    slug: Optional[str] = None,
    on_uat: bool = False,
    limit: int = 100,
    offset: int = 0,
) -> list[Project]:
    """Return projects filtered by the supplied criteria.

    Results are ordered by ``created_at DESC`` so the most recently created
    projects appear first, matching the dashboard project-list convention.

    Args:
        db: Active SQLAlchemy session.
        status: Optional lifecycle-status filter (``active`` | ``archived``
            | ``paused``).
        type: Optional archetype filter (``standard`` | ``web``).
        created_by: Optional filter restricting results to projects
            created by a specific user.
        slug: Optional filter to the one project of that slug (DEV-262 — the
            cockpit asks whether a pinned project is still the person's).
        on_uat: Only projects with an installation running in UAT, not
            archived — what a UAT tester sees (DEV-769).
        limit: Maximum number of rows to return.
        offset: Number of rows to skip.

    Returns:
        List of :class:`Project` instances.
    """
    stmt = select(Project)
    if status is not None:
        stmt = stmt.where(Project.status == status)
    if type is not None:
        stmt = stmt.where(Project.type == type)
    if created_by is not None:
        stmt = stmt.where(Project.created_by == created_by)
    if slug is not None:
        stmt = stmt.where(Project.slug == slug)
    if on_uat:
        stmt = stmt.where(_running_on_uat())
    stmt = stmt.order_by(Project.created_at.desc()).limit(limit).offset(offset)
    return list(db.execute(stmt).scalars().all())


def count_projects(
    db: Session,
    *,
    status: Optional[ProjectStatus] = None,
    type: Optional[ProjectType] = None,
    created_by: Optional[UUID] = None,
    slug: Optional[str] = None,
    on_uat: bool = False,
) -> int:
    """Return the total number of projects matching the given filters.

    Mirrors the ``status`` / ``type`` / ``created_by`` filters of
    :func:`list_projects` so a paginated response can report the unfiltered
    total alongside the current page of items.

    Args:
        db: Active SQLAlchemy session.
        status: Optional lifecycle-status filter (``active`` | ``archived``
            | ``paused``).
        type: Optional archetype filter (``standard`` | ``web``).
        created_by: Optional filter restricting results to projects
            created by a specific user.

    Returns:
        Total number of rows matching the filters.
    """
    stmt = select(func.count()).select_from(Project)
    if status is not None:
        stmt = stmt.where(Project.status == status)
    if type is not None:
        stmt = stmt.where(Project.type == type)
    if created_by is not None:
        stmt = stmt.where(Project.created_by == created_by)
    if slug is not None:
        stmt = stmt.where(Project.slug == slug)
    if on_uat:
        stmt = stmt.where(_running_on_uat())
    return int(db.execute(stmt).scalar_one())


def _running_on_uat():
    """DEV-769 — a project with an installation running in UAT (a deploy that started it) and not archived."""
    started = select(DeployEvent.project_id).where(
        DeployEvent.environment == "uat",
        DeployEvent.event_type == "deploy",
        DeployEvent.status.in_(RUNNING_STATUSES),
    )
    return (Project.status != "archived") & Project.id.in_(started)


def get_by_id(db: Session, project_id: UUID) -> Project:
    """Return a single project by primary key.

    Raises:
        ValueError: If no project with the supplied ``project_id`` exists.
            The router converts this to an HTTP 404 response.
    """
    project = db.get(Project, project_id)
    if project is None:
        raise NotFoundError(f"Projekt {project_id} neexistuje.")
    return project


def _get_by_name(db: Session, name: str) -> Optional[Project]:
    """Internal helper — look up a project by unique name."""
    stmt = select(Project).where(Project.name == name)
    return db.execute(stmt).scalar_one_or_none()


def _get_by_slug(db: Session, slug: str) -> Optional[Project]:
    """Internal helper — look up a project by unique slug."""
    stmt = select(Project).where(Project.slug == slug)
    return db.execute(stmt).scalar_one_or_none()


def create(db: Session, data: ProjectCreate) -> Project:
    """Create a new project.

    Validates both unique constraints (``name``, ``slug``) before
    insertion so the caller receives a clean :class:`ValueError` (HTTP 409
    at the router layer) instead of a raw
    :class:`~sqlalchemy.exc.IntegrityError` coming out of ``flush``.

    Args:
        db: Active SQLAlchemy session.
        data: Validated creation payload.

    Returns:
        The newly created and flushed :class:`Project` with its server-
        generated ``id``, ``created_at`` and ``updated_at`` populated.

    Raises:
        ValueError: If another project already uses the same ``name`` or
            ``slug``.
    """
    if _get_by_name(db, data.name) is not None:
        raise ConflictError(f"Projekt s menom {data.name!r} už existuje.")
    if _get_by_slug(db, data.slug) is not None:
        raise ConflictError(f"Projekt so slugom {data.slug!r} už existuje.")

    # Convention-based defaults for filesystem paths — only applied when the
    # caller did not supply an explicit value. The templates live in
    # ``system_settings`` (keys ``default_source_path_template`` +
    # ``default_kb_path_template``) so operators running NEX Studio in
    # a different layout can adjust the defaults via the Settings UI
    # without a code change. ``{slug}`` is substituted with the project
    # slug; any other placeholders are left intact.
    source_tmpl = system_setting_service.get_str(db, "default_source_path_template")
    kb_tmpl = system_setting_service.get_str(db, "default_kb_path_template")
    source_path = data.source_path or source_tmpl.format(slug=data.slug)
    kb_path = data.kb_path or kb_tmpl.format(slug=data.slug)

    # Notification-owner invariant (CR-NS-074): a project ALWAYS gets an owner. The HTTP route
    # already defaults this to the creator, but defaulting at the service boundary too guarantees
    # it regardless of caller — so the presence-aware Telegram nudge always has a recipient.
    owner_id = data.owner_id or data.created_by

    project = Project(
        name=data.name,
        slug=data.slug,
        type=data.type,
        auth_mode=data.auth_mode,
        template=data.template,
        description=data.description,
        status=data.status,
        backend_port=data.backend_port,
        frontend_port=data.frontend_port,
        db_port=data.db_port,
        # DEV-523: a Web project gets its web's port from its block — the database requires one (ck_projects_web_port),
        # and founding gave none: a Web project could not be founded at all, only switched to.
        web_port=project_surfaces.web_port_for(data.type, data.backend_port),
        repo_url=data.repo_url,
        source_path=source_path,
        kb_path=kb_path,
        guardian_enabled=data.guardian_enabled,
        custom_development_enabled=data.custom_development_enabled,
        languages=list(data.languages),
        created_by=data.created_by,
        owner_id=owner_id,
        # DEV-718: founding suggests an abbreviation from the name's words and gives the colour fewest projects have.
        abbreviation=project_brand.suggested(db, data.name),
        color=project_brand.free_colour(db),
    )
    db.add(project)
    db.flush()
    return project


def update(db: Session, project_id: UUID, data: ProjectUpdate) -> Project:
    """Partially update a project.

    Only the fields listed in DESIGN.md §2.2 (``name``, ``description``,
    ``status``, ``backend_port``, ``frontend_port``, ``db_port``,
    ``repo_url``, ``source_path``, ``kb_path``, ``guardian_enabled``, ``languages``) may
    be changed. ``id``, ``slug``, ``type``, ``auth_mode``, ``created_by``
    and ``created_at`` are immutable; ``updated_at`` is refreshed automatically
    by the ORM ``onupdate=func.now()`` trigger. Fields that are ``None``
    in the payload are treated as "leave unchanged" to support PATCH
    semantics.

    Uniqueness of ``name`` is re-validated when the field is changed so
    the caller receives a clean :class:`ValueError` rather than a DB-level
    integrity error.

    Raises:
        ValueError: If the project does not exist, or if a new ``name``
            collides with another project.
    """
    project = get_by_id(db, project_id)

    update_data = data.model_dump(exclude_unset=True)
    # Defensive guard — the schema already excludes immutable fields, but
    # silently dropping any that slip through keeps the service honest.
    allowed_fields = {
        "name",
        "description",
        "status",
        "backend_port",
        "frontend_port",
        "db_port",
        "repo_url",
        "source_path",
        "kb_path",
        "guardian_enabled",
        # DEV-395: the app's languages — applies from the next build turn (the agents' rules, Verifikácia).
        "languages",
        # DEV-718: the abbreviation (unique) and the colour.
        "abbreviation",
        "color",
    }

    refused = project_brand.problem_of(db, update_data.get("abbreviation"), project_id=project.id)
    if refused:
        raise ConflictError(refused)

    # Uniqueness check only for an actually-changing ``name``.
    new_name = update_data.get("name")
    if new_name is not None and new_name != project.name:
        existing = _get_by_name(db, new_name)
        if existing is not None and existing.id != project.id:
            raise ConflictError(f"Projekt s menom {new_name!r} už existuje.")

    # DEV-324: an assigned port is never emptied — the projects table is the port ledger, and a freed port could go to
    # another project while an install still runs on it. Moving it to another number stays allowed.
    for field in PORT_FIELDS:
        if field in update_data and update_data[field] is None and getattr(project, field) is not None:
            raise ValueError(ASSIGNED_PORT_STAYS)

    new_languages = update_data.get("languages")
    if new_languages is not None and list(new_languages) != list(project.languages or []):
        reason = _languages_refusal(db, project, list(new_languages))
        if reason:
            raise ValueError(reason)

    for field, value in update_data.items():
        # keeps a value on null: an emptied assigned port is refused above, and the other optional fields (repo_url,
        # source_path, kb_path) are not on the settings screen — clearing them is not offered (DEV-323, DEV-324).
        if field in allowed_fields and value is not None:
            setattr(project, field, value)

    db.flush()
    return project


def _languages_refusal(db: Session, project: Project, languages: list[str]) -> Optional[str]:
    """DEV-395 — why the project cannot speak *languages* now: anything but Slovak needs the app template on a kit that
    knows languages, and a language a customer's installations start in is not taken away from under them."""
    from backend.db.models.customers import Customer
    from backend.services import app_languages

    reason = app_languages.needs_template_refusal(languages, project.template) or app_languages.old_kit_refusal(
        languages, project.source_path
    )
    if reason:
        return reason
    left = db.execute(
        select(Customer.name, Customer.language).where(
            Customer.project_id == project.id, Customer.language.is_not(None)
        )
    ).all()
    using = [f"{name} ({app_languages.name_of(code)})" for name, code in left if code not in languages]
    if using:
        return (
            "Jazyk, ktorý aplikácia prestane hovoriť, majú nastavení títo zákazníci: "
            f"{', '.join(using)}. Najprv im na obrazovke Zákazníci zmeň jazyk inštalácie."
        )
    return None


def set_uat_slug(
    db: Session,
    project: Project,
    uat_slug: Optional[str] = None,
    *,
    force: bool = False,
) -> Project:
    """Set ``project.uat_slug`` — the autonomous UAT-slug write path (v0.9.0 Phase 2, CR-3).

    The ``uat_slug`` column was previously hand-edited only; Phase 3 calls this at first-release so
    the engine can provision ``/opt/uat/<uat_slug>``. Behaviour:

    * ``uat_slug=None`` → derive it from the project slug (``nex-ledger`` → ``ledger``) via
      :func:`backend.services.uat_provisioner.derive_uat_slug`.
    * **Idempotent + non-destructive:** a manually-set non-NULL ``uat_slug`` is NOT overwritten
      unless ``force=True`` — so an operator's deliberate mapping survives the engine's auto-set.
      Re-setting the same value is always a no-op.
    * The value is validated (lowercase kebab UAT slug) before assignment.

    Follows the service convention: ``session.flush()`` only — the router owns the commit.

    Raises:
        ValueError: If the derived/supplied ``uat_slug`` is not a valid UAT slug.
    """
    # Imported lazily so the project service has no import-time dependency on the UAT provisioner
    # (which pulls in yaml/jinja) — keeps the common project CRUD path light.
    from backend.services.uat_provisioner import derive_uat_slug, validate_uat_slug

    target = uat_slug if uat_slug is not None else derive_uat_slug(project)
    validate_uat_slug(target)

    if project.uat_slug and project.uat_slug != target and not force:
        # A deliberate manual mapping already exists — preserve it (non-destructive).
        return project

    if project.uat_slug != target:
        project.uat_slug = target
        db.flush()
    return project


def delete(db: Session, project_id: UUID) -> None:
    """Hard-delete a project.

    Every inbound foreign key to ``projects.id`` uses
    ``ON DELETE CASCADE``, so dependent rows (modules, specifications,
    design documents, KB docs, architect sessions, epics, bugs,
    delegations, migration tables, report configs) are removed
    automatically at the DB level. No RESTRICT dependency check is
    required. Archiving is the preferred soft-disable path — callers
    should prefer :func:`update` with ``status='archived'`` and reserve
    :func:`delete` for test fixtures / admin tooling.

    Raises:
        ValueError: If the project does not exist.
    """
    project = get_by_id(db, project_id)
    db.delete(project)
    db.flush()


class Handover(NamedTuple):
    """Čo sa pri zverení naozaj stalo.

    Zodpovednosť a upozornenia sú v systéme DVA rôzne údaje: ``created_by`` (za projekt zodpovedá)
    a ``owner_id`` (chodia mu hlásenia). Zverenie musí presunúť oboje — inak nový manažér projekt
    vlastní, ale cinká to starému (ICCINT-80). Presunúť sa však dá len tomu, kto má kam: bez
    zapísaného Telegramu by sa z „chodia nesprávnemu človeku“ stalo „nechodia nikomu“, čo je horšie,
    lebo je to tichšie. Preto sa vracia aj to, či sa upozornenia pohli — kokpit to musí povedať
    nahlas pri samotnom zverení, nie mlčať.
    """

    project: Project
    notifications_follow_manager: bool
    notifications_blocked_reason: str | None


def reassign(
    db: Session,
    project_id: UUID,
    *,
    to_user_id: UUID,
    assigned_by: UUID,
    note: str | None = None,
) -> Handover:
    """Zver projekt inému pracovníkovi a zapíš, kto komu čo zveril (ICCINT-78).

    Vlastníctvo je ``Project.created_by`` (``backend/core/authz.py``) — mení sa práve ono. Volajúci MUSÍ
    byť admin; kontrolu robí trasa, nie táto funkcia (rovnaký vzor ako zvyšok služby).

    Prečo to vôbec existuje: Director s Tiborom si dovtedy vymieňali prihlasovacie údaje, aby sa vedeli
    zastúpiť. 08.09.2026 to zrušil — zdieľané heslo zmaže stopu, kto čo urobil, a pravidlo „nič nezvratné
    bez Directora“ sa opiera práve o podpis konta. Presun projektu je náhrada, ktorá stopu zachová (D-028).

    Presun na toho istého vlastníka **nepridá riadok do histórie** — plnila by sa záznamami, v ktorých
    sa nič nestalo, a stráž, ktorá otravuje pri neškodnom kroku, sa naučí obchádzať. Adresáta upozornení
    však dorovná aj vtedy: presne to je cesta, ktorou sa opraví projekt zverený človeku, ktorý Telegram
    ešte zapísaný nemal. Bez toho by rada „doplň mu Telegram a zver projekt znova“ nefungovala — druhé
    zverenie by sa zastavilo hneď na prvom riadku (ICCINT-80).
    """
    project = db.execute(select(Project).where(Project.id == project_id)).scalar_one_or_none()
    if project is None:
        raise NotFoundError(f"Projekt {project_id} neexistuje.")

    new_owner = db.execute(select(User).where(User.id == to_user_id)).scalar_one_or_none()
    if new_owner is None:
        raise NotFoundError(f"Používateľ {to_user_id} neexistuje.")
    if not new_owner.is_active:
        # Projekt bez činného gazdu je projekt, ktorý nikto nevidí a za ktorý nikto nezodpovedá.
        raise ValueError(f"Používateľ {new_owner.username} je vypnutý.")

    previous_owner_id = project.created_by
    if previous_owner_id != to_user_id:
        db.add(
            ProjectAssignment(
                project_id=project.id,
                from_user_id=previous_owner_id,
                to_user_id=to_user_id,
                assigned_by=assigned_by,
                note=(note or None),
            )
        )
        project.created_by = to_user_id

    # Upozornenia idú s manažérom — ale len ak má kam (ICCINT-80). ``owner_id`` je adresát hlásení
    # z Telegramu (CR-NS-012); nastavuje sa pri zakladaní na tvorcu a inou cestou sa meniť nedá, takže
    # tu niet čo prepísať, čo by bol niekým zámerne nastavený iný cieľ.
    blocked: str | None = None
    if (new_owner.telegram_chat_id or "").strip():
        project.owner_id = to_user_id
        follow = True
    else:
        follow = False
        blocked = f"{new_owner.username} nemá zapísaný Telegram"

    db.flush()
    return Handover(
        project=project,
        notifications_follow_manager=follow,
        notifications_blocked_reason=blocked,
    )


def assignment_history(db: Session, project_id: UUID) -> list[ProjectAssignment]:
    """Presuny projektu, od najnovšieho. Bez toho sa nedá povedať, či bol presun natrvalo, alebo len
    na týždeň, kým bol niekto preč."""
    return list(
        db.execute(
            select(ProjectAssignment)
            .where(ProjectAssignment.project_id == project_id)
            .order_by(ProjectAssignment.created_at.desc())
        )
        .scalars()
        .all()
    )
