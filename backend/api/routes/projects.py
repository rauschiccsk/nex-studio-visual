"""REST router for :class:`~backend.db.models.projects.Project`.

Exposes the standard CRUD surface for projects:

* ``GET    /``              → paginated list (filter by ``status``,
  ``type`` and ``created_by``).
* ``GET    /{project_id}``  → single project by primary key.
* ``POST   /``              → create a new project (with port and GitHub
  repo validation).
* ``PATCH  /{project_id}``  → partial update of the mutable fields.
* ``DELETE /{project_id}``  → hard-delete a project (HTTP 204).

All endpoints are synchronous ``def`` — pg8000 is a synchronous driver and
FastAPI dispatches sync endpoints to a thread pool automatically. The
router delegates every persistence operation to
:mod:`backend.services.project` and handles commit/rollback itself so the
service layer remains transaction-agnostic.

The router is prefix-less; the mount prefix (``/api/v1/projects``) is
applied in ``backend/main.py`` via ``app.include_router``.
"""

from __future__ import annotations

import logging
import shutil
from datetime import datetime
from pathlib import Path
from typing import Optional
from uuid import UUID, uuid4

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.api.dependencies import get_knowledge_base_writer, get_rag_indexer
from backend.core import authz, uat_tester
from backend.core.errors import NotFoundError, http_error
from backend.core.offload import BlockingWorkTimedOut, run_blocking
from backend.core.security import get_current_user, require_shu_or_above
from backend.db.models.foundation import User
from backend.db.models.pipeline import PipelineState
from backend.db.models.projects import Project
from backend.db.models.versions import Version
from backend.db.session import get_db
from backend.rag.indexer import RAGIndexer
from backend.schemas.dedo import (
    DedoProjectProposalRead,
    DedoProjectProposalRejectRequest,
    DedoProjectProposalSendRequest,
    DedoProjectProposalSendResponse,
)
from backend.schemas.pagination import PaginatedResponse
from backend.schemas.project import (
    NEW_PROJECT_PRESETS,
    AppKitStatus,
    AppKitUpgradeRequest,
    AppKitUpgradeResult,
    AppTemplateConversionOffer,
    AppTemplateConversionRequest,
    AppTemplateConversionResult,
    GitHubRepoNotFoundError,
    LanguageOption,
    NexsharedStatus,
    PortBlockSuggestResponse,
    PortConflictError,
    ProjectBrand,
    ProjectCreate,
    ProjectCreatePresets,
    ProjectDeleted,
    ProjectRead,
    ProjectStatus,
    ProjectType,
    ProjectUpdate,
    ReferenceDocRead,
    ReferenceDocsRead,
    TemplateOption,
    UpgradeBrief,
)
from backend.schemas.project_board import BoardCard, BoardExtras
from backend.schemas.version import VersionCreate
from backend.services import app_kit as app_kit_service
from backend.services import (
    app_languages,
    conversation_images,
    delivery_statement,
    library_upgrades,
    orchestrator,
    plane_tickets,
    project_adoption,
    project_archive,
    project_memory,
    reference_docs,
    uat_provisioner,
    unsaved_work,
    vizual_sandbox,
    workspace_owner,
)
from backend.services import app_template as app_template_service
from backend.services import dedo_message as dedo_message_service
from backend.services import dedo_project_proposal as dedo_proposal_service
from backend.services import deploy as deploy_service
from backend.services import github_validation as github_validation_service
from backend.services import nexshared as nexshared_service
from backend.services import port_registry as port_registry_service
from backend.services import project as project_service
from backend.services import project_board as project_board_service
from backend.services import project_surfaces as project_surfaces_service
from backend.services import system_setting as system_setting_service
from backend.services import version as version_service
from backend.services.knowledge_base_writer import KnowledgeBaseWriter
from backend.services.poradca import ideas as ideas_service
from backend.services.template_bootstrap import (
    GitPushVerificationError,
    TemplateBootstrapError,
    invoke_init_script,
    push_and_verify,
    resolve_github_org,
    rollback_partial_state,
    sync_notify_chat_id,
)
from backend.services.user import person_label

logger = logging.getLogger(__name__)

router = APIRouter(
    tags=["Projects"],
    # v4.0.35: any authenticated user may reach the projects surface; per-route ownership checks
    # (backend.core.authz) then scope a Junior (shu) to their OWN projects (created_by == self).
    dependencies=[Depends(require_shu_or_above)],
)


#: Manager-facing names for the three port fields. The wire names (``backend_port``) are ours, not his:
#: an error he is expected to act on must name the field the way the screen labels it.
_FIELD_SK = {"backend_port": "Backend", "frontend_port": "Frontend", "db_port": "Databáza", "web_port": "Web"}


def _validate_ports(db: Session, payload: ProjectCreate | ProjectUpdate, *, project_id: UUID | None = None) -> None:
    """Validate that all supplied ports are in range and not already allocated.

    Raises :class:`~fastapi.HTTPException` directly — 422 for out-of-range,
    409 for conflicts.

    ``project_id`` is passed on an UPDATE so the project's OWN current ports are not
    reported as a conflict with itself. Until v4.0.90 this ran on create only: ``PATCH``
    set the columns with no checking at all, so the one path that could repair a bad
    allocation was also the one path that could write a port the create route refuses —
    a reserved block, or one another project already holds.
    """
    ports = [
        ("backend_port", payload.backend_port),
        ("frontend_port", payload.frontend_port),
        ("db_port", payload.db_port),
        # DEV-523: the web's port a Web project gets at founding — checked as the other ports are.
        ("web_port", project_surfaces_service.web_port_for(getattr(payload, "type", None) or "", payload.backend_port)),
    ]

    # Same-row uniqueness — no two non-NULL port columns may share a value.
    # Enforced at the DB level by ck_projects_ports_distinct (migration 030);
    # we pre-check here to return a cleaner 422 before flush.
    seen: dict[int, str] = {}
    for field_name, port_value in ports:
        if port_value is None:
            continue
        if port_value in seen:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    f"Port {port_value} je zadaný dvakrát — pri „{seen[port_value]}“ aj pri „{field_name}“. "
                    "Každý port musí byť iný."
                ),
            )
        seen[port_value] = field_name

    for field_name, port_value in ports:
        if port_value is None:
            continue

        # Range check — bounds are runtime-configurable via Settings UI
        # (keys ``port_range_min`` / ``port_range_max``).
        range_min = system_setting_service.get_int(db, "port_range_min")
        range_max = system_setting_service.get_int(db, "port_range_max")
        if port_value < range_min or port_value > range_max:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(f"Port {port_value} ({field_name}) je mimo povoleného rozsahu {range_min}–{range_max}."),
            )

        # Availability — resolved against the projects table, the declared
        # reservations AND the host's own published-port map. The table alone
        # used to decide this, which is why a port a neighbouring container had
        # been publishing for twelve days could be handed out again.
        # ICCINT-86: povedz evidencii, KTO sa pýta. Vyhradený blok smie použiť ten, komu je vyhradený —
        # dovtedy to bolo naopak a nex-manager nesmel do bloku, ktorý má v evidencii napísaný na seba.
        # Berie sa názov aj skratka: vlastníci sú v evidencii voľný text a nie sú jednotní.
        identities = tuple(one for one in (getattr(payload, "slug", None), getattr(payload, "name", None)) if one)
        verdict = port_registry_service.describe_port_availability(db, port_value, project_id, for_project=identities)

        # Fail CLOSED. "Could not verify" is not "free": creating a project on
        # an unverified port is how a live customer deployment loses its port.
        # 503 (not 4xx) because nothing is wrong with the request — the host
        # check is unavailable and the operator should retry once it is back.
        if verdict.state == port_registry_service.UNKNOWN:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=(
                    f"Port {port_value} ({_FIELD_SK.get(field_name, field_name)}) sa na tomto stroji "
                    f"nedal overiť, takže sa nepridelí. {verdict.reason}"
                ),
            )

        if verdict.state == port_registry_service.TAKEN:
            if verdict.source == "reserved":
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=(
                        f"Port {port_value} ({_FIELD_SK.get(field_name, field_name)}) patrí do "
                        f"bloku {verdict.holder}, ktorý je pridelený inému systému"
                        + (f" — {verdict.owner}." if verdict.owner else ".")
                        + " Vyber port z bloku tohto projektu."
                    ),
                )
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=PortConflictError(
                    detail=(
                        f"Port {port_value} ({_FIELD_SK.get(field_name, field_name)}) je už pridelený. {verdict.reason}"
                    ),
                    port=port_value,
                    # Only a cockpit project has a project name; a port held by a
                    # neighbouring container reports its container in ``reason``.
                    conflict_project=(verdict.holder if verdict.source == "projects" else None),
                ).model_dump(),
            )

    # Block-alignment check — backend_port must be at the start of a
    # 10-port block (10100, 10110, 10120, ...) when in commercial range
    # (>= 10100). Legacy 9100-9199 entries are exempt (D-020 "no
    # migration" clause). Frontend / db must follow the D-020 layout
    # (+0 BE, +1 FE, +2 DB) so contiguous blocks remain coherent and
    # `suggest_next_port_block` can find the next free 10-port block
    # deterministically.
    # ICCINT-23: the EFFECTIVE backend port — the one being saved, or the one already stored when this update
    # does not touch it. Reading only ``payload.backend_port`` made the whole block below conditional on
    # WHICH FIELDS the request happened to carry: change the frontend port alone and every check here,
    # alignment and layout both, was skipped. That is how frontend 10193 saved next to backend 10190 during
    # the ICCINT-6 acceptance walk. A rule that applies only when you also send an unrelated field is not a
    # rule; it is a coincidence.
    bp = payload.backend_port
    if bp is None and project_id is not None:
        bp = db.execute(select(Project.backend_port).where(Project.id == project_id)).scalar_one_or_none()
    if bp is not None and bp >= 10100:
        # Read the CONFIGURED block size rather than a hardcoded 10. ``port_block_size`` is a live,
        # editable setting that ``port_registry.suggest_next_port_block`` honours — so with any value
        # other than 10, the cockpit SUGGESTED a correctly-aligned base and then rejected it here for
        # not being a multiple of ten. One source, not two.
        block_size = system_setting_service.get_int(db, "port_block_size")
        if block_size < 1:  # a nonsensical setting must not disable the check
            block_size = 10
        if payload.backend_port is not None and bp % block_size != 0:
            first = 10100 - (10100 % block_size)
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    f"Port backendu {bp} musí byť začiatkom bloku po {block_size} portoch "
                    f"({first}, {first + block_size}, {first + 2 * block_size}, …) — tak je rozdelený "
                    f"komerčný rozsah (D-020). Prvý port bloku otvára pridelený úsek projektu."
                ),
            )
        layout = [
            ("frontend_port", payload.frontend_port, 1),
            ("db_port", payload.db_port, 2),
        ]
        for field_name, value, offset in layout:
            if value is not None and value != bp + offset:
                # ICCINT-23: in Slovak, and naming the ports rather than the columns. Since ICCINT-22 the
                # cockpit shows the backend's OWN sentence to the Manažér, so an English message about a
                # "column" being "NULL" is now something he reads and cannot act on.
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=(
                        f"{_FIELD_SK.get(field_name, field_name)} má port {value}, ale v bloku tohto projektu "
                        f"mu patrí {bp + offset} (backend {bp} + {offset}). Tak sú bloky rozdelené (D-020): "
                        f"backend na začiatku, frontend +1, databáza +2 — aby sa dalo od portu spoľahlivo "
                        f"odvodiť, komu patrí."
                    ),
                )


def _host_probe_unavailable(exc: Exception) -> HTTPException:
    """Translate a failed host port probe into 503.

    Deliberately NOT a fallback to a table-only answer. Port availability is
    only meaningful when the host has been consulted; degrading to "free"
    because the probe broke is precisely the silent double-book this guard
    exists to prevent, so the endpoint refuses and says why.
    """
    logger.warning("Host port probe unavailable — refusing to suggest a port: %s", exc)
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail=(f"Voľnosť portov sa teraz na tomto stroji nedá overiť, preto NEX Studio Visual port nenavrhuje. {exc}"),
    )


def _workspace_safe_to_remove(source_path: str, root: Path) -> bool:
    """True iff ``source_path`` is an existing directory strictly UNDER ``root`` — never ``root`` itself,
    never a path outside it (CR-V2-027). The guard before ``shutil.rmtree`` of a deleted project's
    workspace: ``source_path`` is system-set, but an rmtree on the wrong path is catastrophic, so this is
    defence-in-depth."""
    if not source_path:
        return False
    ws = Path(source_path).resolve()
    r = root.resolve()
    return ws != r and ws.is_relative_to(r) and ws.is_dir()


def _uat_teardown_destroys_data(db: Session, project_id: UUID, uat_slug: str) -> bool:
    """True iff tearing this project's UAT down would really destroy data — the guard before a delete.

    :func:`uat_provisioner.teardown_uat` runs ``docker compose down -v``; the ``-v`` takes the UAT
    VOLUMES, i.e. the customer's UAT DATABASE and everything they have entered into it. Two independent
    signals say a UAT holds data — EITHER is enough, because neither sees the whole picture:

    * A rendered UAT stack on disk (``/opt/uat/<uat_slug>/docker-compose.yml``) — teardown shells out
      against exactly this file. A UAT brought up by ``scripts/uat-deploy.py`` leaves no ``deploy_events``
      row at all, so this is the ONLY signal that sees it (``/opt/uat/inbox`` is a live customer UAT).
    * A recorded successful UAT deploy — the deploy went through the cockpit, so there is a database
      behind it holding whatever the customer has entered since.

    No compose AND no successful UAT deploy = teardown is its own documented no-op ("nothing to tear
    down") and the delete destroys no data: the early/throwaway project the hard delete exists for.
    ``UAT_ROOT`` is read off the module at call time so a test can point it at a tmp dir.
    """
    if (uat_provisioner.UAT_ROOT / uat_slug / "docker-compose.yml").is_file():
        return True
    return any(
        event.environment == "uat" and event.event_type == "deploy" and event.status == "ok"
        for event in deploy_service.list_project_events(db, project_id)
    )


#: DEV-253: said to the Manažér when a project founded on a template turns out to be an adoption.
ADOPTED_WITHOUT_TEMPLATE = (
    "Šablóna aplikácie sa nepoužila — prevzatý projekt má vlastný rám, preto je vedený bez šablóny."
)


def _workspace_holds_foreign_files(source_path: str | None) -> bool:
    """True when ``source_path`` already holds files — i.e. it is NOT ours to delete.

    Sampled BEFORE Stage 3 scaffolds anything, which is the only moment the answer is knowable:
    afterwards init.sh's own output is indistinguishable from the Manager's. A missing or empty
    directory is not foreign — that is the greenfield shape init.sh creates and may therefore undo.
    Unreadable is treated as foreign: when we cannot tell, we do not delete.
    """
    if not source_path:
        return False
    path = Path(source_path)
    if not path.exists():
        # GREENFIELD — the ordinary case, and the one this used to get wrong. The directory does not
        # exist yet; init.sh creates it. Treating "missing" as foreign (which ``iterdir`` did, by
        # raising FileNotFoundError into the except below) meant the cleanup NEVER ran on a normal
        # create, so one failed founding left the scaffold behind and burned that project name for
        # good — the exact harm the cleanup exists to prevent.
        return False
    try:
        return any(path.iterdir())
    except OSError:
        # It exists but cannot be read. That is genuinely unknown, and unknown is not ours to delete.
        return True


def _discard_orphaned_workspace(source_path: str | None, slug: str, *, scaffolded_by_this_create: bool) -> None:
    """Remove a workspace left behind by a create that failed AFTER init.sh scaffolded it.

    Without this, one half-way failure kills that project name FOREVER. The DB row is rolled back,
    so DELETE /projects/{id} — the only route that removes a workspace — has nothing to delete; and
    a retry cannot succeed either, because init.sh refuses a target that already holds a CLAUDE.md
    unless --force, which we never pass. The Manager was left with a slug he could not create and a
    directory he could not reach from the cockpit, with no message saying so.

    ``scaffolded_by_this_create`` decides whether there is anything to clean up at all, and it is
    KEYWORD-ONLY WITH NO DEFAULT so that no future caller can reach the ``rmtree`` without having
    answered the question. It exists because location is not origin, and this function once trusted
    location alone: ``_workspace_safe_to_remove`` proves the path lies under ``PROJECTS_ROOT``, which
    is equally true of every project the Manager already has. Greenfield auto-founding is now refused
    (:mod:`backend.services.template_bootstrap`), so the ONLY remaining way to reach a create with a
    populated ``source_path`` is BROWNFIELD ADOPTION — pointing the cockpit at an existing checkout.
    A Stage-4 push failure there (bad token, no network, a rejected verify) would have deleted the
    Manager's entire source tree, and the very fix that stops a failed create from blocking a project
    name is what put that tree within reach. So: we discard only what we ourselves scaffolded, and an
    adopted workspace is left exactly as we found it.

    Also guarded by ``_workspace_safe_to_remove`` (strictly under PROJECTS_ROOT, never the root
    itself) and never raises: a cleanup failure must not replace the real error with its own.
    """
    from backend.services.claude_agent import PROJECTS_ROOT

    if not scaffolded_by_this_create:
        logger.info(
            "Kept the workspace after a failed create: slug=%s path=%s — it already held files before "
            "this request, so it is an adopted checkout, not ours to remove",
            slug,
            source_path,
        )
        return
    if not source_path or not _workspace_safe_to_remove(source_path, PROJECTS_ROOT):
        return
    try:
        shutil.rmtree(source_path)
        logger.info("Removed orphaned workspace after failed create: slug=%s path=%s", slug, source_path)
    except OSError as exc:  # pragma: no cover - defensive
        logger.warning(
            "Could not remove orphaned workspace after failed create (slug=%s, path=%s): %s — "
            "the next create for this slug will fail on the leftover directory",
            slug,
            source_path,
            exc,
        )


@router.get("", response_model=PaginatedResponse[ProjectRead])
@uat_tester.tester_may
def list_projects(
    status_filter: Optional[ProjectStatus] = Query(
        default=None,
        alias="status",
        description="Filter by lifecycle status (active | archived | paused).",
    ),
    type: Optional[ProjectType] = Query(
        default=None,
        description="Filter by archetype (standard | web).",
    ),
    created_by: Optional[UUID] = Query(
        default=None,
        description="Filter by the creating user's id.",
    ),
    slug: Optional[str] = Query(
        default=None,
        description="Filter to the one project of this slug — DEV-262: is a pinned project still mine?",
    ),
    skip: int = Query(default=0, ge=0, description="Number of rows to skip."),
    limit: int = Query(default=50, ge=1, le=100, description="Maximum rows to return."),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PaginatedResponse[ProjectRead]:
    """Return a paginated list of projects.

    A Junior (``shu``) sees ONLY their own projects (``created_by`` forced to self); ri/ha see all
    (optionally narrowed by the ``created_by`` filter). (v4.0.35.)
    """
    # DEV-769: a UAT tester owns nothing and sees the projects it can try — those with an installation in UAT.
    on_uat = uat_tester.is_tester(current_user)
    if on_uat:
        created_by = None
    elif not authz.is_admin(current_user):
        created_by = current_user.id
    try:
        rows = project_service.list_projects(
            db,
            status=status_filter,
            type=type,
            created_by=created_by,
            slug=slug,
            on_uat=on_uat,
            limit=limit,
            offset=skip,
        )
        total = project_service.count_projects(
            db,
            status=status_filter,
            type=type,
            created_by=created_by,
            slug=slug,
            on_uat=on_uat,
        )
    except ValueError as exc:
        raise http_error(exc) from exc

    return PaginatedResponse[ProjectRead](
        items=[ProjectRead.model_validate(row) for row in rows],
        total=total,
        skip=skip,
        limit=limit,
    )


@router.get("/board", response_model=list[BoardCard])
def project_board(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[BoardCard]:
    """DEV-716 — every project the person sees as a card in the column of its real state (the board of Projekty).

    DEV-724: from the cockpit's database alone — what GitHub and Plane know comes with ``/board/extras``."""
    return project_board_service.board(db, current_user)


@router.get("/board/extras", response_model=list[BoardExtras])
def project_board_extras(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[BoardExtras]:
    """DEV-724 — the newest template and the open tickets of the cards, asked after the board is shown."""
    return project_board_service.extras(db, current_user)


@router.get("/brands", response_model=list[ProjectBrand])
def project_brands(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ProjectBrand]:
    """DEV-718 — the abbreviation and colour of every project the person sees (the admin all, anyone else their own):
    one answer every screen that names a project reads, so the project looks the same everywhere."""
    query = select(Project).order_by(Project.name)
    if not authz.is_admin(current_user):
        query = query.where(Project.created_by == current_user.id)
    return [
        ProjectBrand(slug=p.slug, name=p.name, abbreviation=p.abbreviation, color=p.color)
        for p in db.execute(query).scalars()
    ]


@router.get("/ports/suggest-block", response_model=PortBlockSuggestResponse)
def suggest_port_block(
    db: Session = Depends(get_db),
) -> PortBlockSuggestResponse:
    """Return the base port of the first free 10-port block in the registry.

    Used by the new-project form to auto-fill the three port inputs
    (backend / frontend / db) from a contiguous block per
    DECISIONS.md D-020 (Port Registry v2, 10-port blocks).

    The block is free on all three sources — the cockpit's own table, the
    declared reservations, and the host's published-port map. If the host
    cannot be consulted no block is suggested (503).
    """
    try:
        base = port_registry_service.suggest_next_port_block(db)
    except port_registry_service.HostProbeError as exc:
        raise _host_probe_unavailable(exc) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    return PortBlockSuggestResponse(
        base=base,
        block_size=system_setting_service.get_int(db, "port_block_size"),
        warnings=port_registry_service.reserved_ranges_status(db).warnings,
    )


class _AdoptableCandidate(BaseModel):
    """Priečinok na disku, ktorý ešte nie je projektom v kokpite."""

    slug: str
    source_path: str
    name: Optional[str] = None


class _AdoptionPreview(BaseModel):
    """Čo sa o projekte dalo prečítať z disku — a na čo sa treba opýtať (ICCINT-85).

    ``unresolved`` nie je chybový zoznam; je to zoznam otázok, na ktoré disk odpoveď nemá. ``notes``
    hovorí, odkiaľ sa čo vzalo — prevzatie je zápis do evidencie, ktorý má sedieť s realitou, takže
    manažér to musí vidieť PRED potvrdením, nie sa to dozvedieť potom.
    """

    slug: str
    source_path: str
    name: Optional[str] = None
    description: Optional[str] = None
    repo_url: Optional[str] = None
    backend_port: Optional[int] = None
    frontend_port: Optional[int] = None
    db_port: Optional[int] = None
    #: ICCINT-89: posledná verzia, ktorú o sebe projekt hovorí. Kokpit ju ukáže PRED prevzatím, aby
    #: Manažér vedel, na čo nadväzuje — prevzatému projektu sa totiž žiadna verzia nezakladá.
    latest_version: Optional[str] = None
    #: ICCINT-120: čo projekt POUŽÍVA dnes — informatívne. Do evidencie sa zapíše to, čo je vyššie
    #: v ``backend_port``/``frontend_port``/``db_port``: pridelený blok podľa štandardu D-020.
    #: Zahodený údaj sa nesmie zahodiť potichu, preto sa vracia aj pôvodný.
    found_backend_port: Optional[int] = None
    found_frontend_port: Optional[int] = None
    found_db_port: Optional[int] = None
    unresolved: list[str] = []
    notes: list[str] = []


#: DEV-37: why „Chrániť hlavnú vetvu" is greyed out — the first sentence also refuses a create that asks for it.
BRANCH_PROTECTION_REFUSED = "Ochranu hlavnej vetvy GitHub pri súkromnom repozitári na našom pláne nedovolí"
BRANCH_PROTECTION_NOTE = (
    f"{BRANCH_PROTECTION_REFUSED} (treba GitHub Pro). Keď sa plán zmení, zapni ju v Nastavenia → GitHub → "
    "„Ochrana vetvy pri súkromnom repozitári“."
)


def _branch_protection_available(db: Session) -> bool:
    """Every repository the cockpit creates is private, so protection is possible only when the plan allows it."""
    return system_setting_service.get_bool(db, "github_private_branch_protection")


@router.get("/create-presets", response_model=ProjectCreatePresets)
def get_create_presets(db: Session = Depends(get_db)) -> ProjectCreatePresets:
    """What the new-project form starts with (DEV-37) — the options the Manažér used to tick every time."""
    available = _branch_protection_available(db)
    return ProjectCreatePresets(
        **NEW_PROJECT_PRESETS,
        branch_protection_available=available,
        branch_protection_note=None if available else BRANCH_PROTECTION_NOTE,
        web_available=project_surfaces_service.WEB_PROJECTS_AVAILABLE,
        web_note=None if project_surfaces_service.WEB_PROJECTS_AVAILABLE else project_surfaces_service.WEB_NOT_YET,
        templates=_template_options(),
        default_template=app_template_service.DEFAULT_TEMPLATE,
        # DEV-395 — the languages an app on a template can speak.
        languages=[LanguageOption(code=code, label=label) for code, label in app_languages.LANGUAGES.items()],
        # DEV-399: a new project on the template starts speaking Slovak, Hungarian and English.
        default_languages=list(app_languages.NEW_PROJECT_LANGUAGES),
    )


@router.get("/adoptable", response_model=list[_AdoptableCandidate])
def list_adoptable_projects(
    current_user: User = Depends(require_shu_or_above),
    db: Session = Depends(get_db),
) -> list[_AdoptableCandidate]:
    """Priečinky, ktoré na disku sú, ale kokpit ich nepozná (ICCINT-85).

    Manažér tak nemusí názov písať naspamäť ani ho trafiť na písmeno — vyberá zo zoznamu toho, čo
    naozaj existuje. Preskakujú sa prázdne priečinky (tie nie sú čím prevziať) a všetko, čo už
    projektom je.
    """
    from backend.services.claude_agent import PROJECTS_ROOT

    known = set(db.execute(select(Project.slug)).scalars())
    out: list[_AdoptableCandidate] = []
    try:
        entries = sorted(PROJECTS_ROOT.iterdir())
    except OSError:
        return out
    for entry in entries:
        if not entry.is_dir() or entry.name.startswith(".") or entry.name in known:
            continue
        try:
            if not any(entry.iterdir()):
                continue
        except OSError:
            continue
        name, _ = project_adoption._name_from_charter(entry)
        out.append(_AdoptableCandidate(slug=entry.name, source_path=str(entry), name=name))
    return out


def _ports_for_adoption(db: Session, found: project_adoption.Discovered) -> dict:
    """Aké porty sa pri prevzatí ZAPÍŠU do evidencie (ICCINT-120).

    ⚠️ **Prevzatie neprepisuje evidenciu tým, čo našlo na disku — prideľuje podľa štandardu.** Staré
    projekty vznikli, keď systém prideľovania portov ešte nebol; ich čísla (NEX Inbox: 8000/5173/5433)
    D-020 nespĺňajú, a kokpit ich preto odmietal — prevzatie sa vôbec nedalo dokončiť.

    Director 11.09.2026: *„Prevziať aplikáciu do NEX Studio Visual znamená zaviesť aj ustanovené
    pravidlá. Starý projekt nemá rozbiť.“*

    Tie polia totiž nie sú záznam o tom, na čom aplikácia počúva — sú to položky v **evidencii pridelených
    portov**. Zapísať do nej staré čísla by neznamenalo zaznamenať skutočnosť, ale zaviesť trvalú
    výnimku; evidencia s výnimkami prestane byť evidenciou.

    **Bežiacej aplikácie sa to nedotkne** — overené po celej ceste: generované nasadenie si vnútorné porty
    číta z compose samotného projektu (``uat_provisioner.detect_internal_port``), tieto polia sa
    používajú IBA na zápis do evidencie (``port_registry.record_allocation``), a ``loopback_base_port``
    nikto pri nasadzovaní neodovzdáva.

    Projekt, ktorý štandard už spĺňa, si svoje porty PONECHÁ — zbytočné prečíslovanie by evidenciu
    rozišlo s realitou tam, kde sedela.
    """
    block_size = system_setting_service.get_int(db, "port_block_size") or 10
    range_min = system_setting_service.get_int(db, "port_range_min")
    be, fe, dbp = found.backend_port, found.frontend_port, found.db_port

    uz_standardny = be is not None and be >= range_min and be % block_size == 0 and fe == be + 1 and dbp == be + 2
    if uz_standardny:
        return {"found_backend_port": be, "found_frontend_port": fe, "found_db_port": dbp}

    base = port_registry_service.suggest_next_port_block(db)
    poznamka = (
        f"porty: projekt dnes používa {be or '?'} / {fe or '?'} / {dbp or '?'}; pri prevzatí dostane "
        f"blok {base} / {base + 1} / {base + 2} podľa nášho štandardu (D-020). "
        "Na bežiacu aplikáciu to nemá vplyv — je to zápis do evidencie, aplikácia počúva ďalej na svojom."
    )
    return {
        "backend_port": base,
        "frontend_port": base + 1,
        "db_port": base + 2,
        "found_backend_port": be,
        "found_frontend_port": fe,
        "found_db_port": dbp,
        "notes": [*found.notes, poznamka],
    }


@router.get("/adoptable/{slug}", response_model=_AdoptionPreview)
def preview_adoption(
    slug: str,
    current_user: User = Depends(require_shu_or_above),
    db: Session = Depends(get_db),
) -> _AdoptionPreview:
    """Prečítaj z disku všetko, čo sa o projekte prečítať dá — a povedz, čo sa prečítať nedalo.

    Nič sa tu nezakladá. Je to len prehliadka pred potvrdením: uhádnutý údaj by vyzeral ako zistený,
    a evidencia, ktorá tvrdí niečo iné než disk, je horšia než prázdne políčko.
    """
    from backend.services.claude_agent import PROJECTS_ROOT

    root = PROJECTS_ROOT / slug
    if not root.is_dir():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Priečinok '{slug}' na disku nie je — prevziať sa dá len to, čo existuje.",
        )
    if db.execute(select(Project.id).where(Project.slug == slug)).scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Projekt '{slug}' už v NEX Studio Visual je — prevziať sa dá len ten, ktorý v ňom ešte nie je.",
        )
    found = project_adoption.discover(root, slug)
    data = vars(found) | _ports_for_adoption(db, found)
    return _AdoptionPreview(**data)


@router.get("/{project_id}", response_model=ProjectRead)
def get_project(
    project_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProjectRead:
    """Return a single project by primary key."""
    try:
        project = project_service.get_by_id(db, project_id)
    except ValueError as exc:
        raise http_error(exc) from exc
    authz.authorize_project(current_user, project)
    result = ProjectRead.model_validate(project)
    # CR-V2-027: compute the PROD-deploy flag here (one query) so the FE can disable + explain the
    # delete control without a second round-trip. Only authoritative on this detail endpoint.
    result.has_prod_deploy = deploy_service.project_had_prod_deploy(db, project.id)
    return result


@router.get("/{project_id}/nexshared-status", response_model=NexsharedStatus)
def get_nexshared_status(
    project_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NexsharedStatus:
    """nex-shared upgrade status for the auto-notify prompt (#3): the app's pinned version vs
    the latest published tag + the "Čo prinesie" changelog delta. Drives the opt-in prompt shown
    when the Manažér founds a new version. Never a false prompt (no pin / no source → offer nothing)."""
    try:
        project = project_service.get_by_id(db, project_id)
    except ValueError as exc:
        raise http_error(exc) from exc
    authz.authorize_project(current_user, project)
    return NexsharedStatus(**nexshared_status_of(project))


def nexshared_status_of(project: Project) -> dict:
    """The nex-shared status of *project* with each frontend by the name the Manažér knows it (DEV-161: Administrácia /
    Web, not its directory) — the prompt's and the version proposal's (DEV-1329) one reading."""
    if not project.source_path:
        return {"current": None, "latest": None, "behind": 0, "up_to_date": False, "changelog": [], "frontends": []}
    surfaces = project_surfaces_service.surfaces_of(project)
    status_ = nexshared_service.status_for_source(project.source_path, directories=tuple(s.directory for s in surfaces))
    labels = {s.directory: s.label for s in surfaces}
    status_["frontends"] = [{**f, "label": labels[f["directory"]]} for f in status_["frontends"]]
    return status_


class _NexsharedUpgradeRequest(BaseModel):
    target_version: str


@router.post("/{project_id}/nexshared-upgrade")
def upgrade_nexshared(
    project_id: UUID,
    payload: _NexsharedUpgradeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Opt-in bump (#3): rewrite the app's nex-shared pin to ``target_version`` in every frontend (``frontend/``,
    and ``web/`` in a Web project — DEV-161) + commit it, so the new version's build (and its Vizuál preview) run on
    the chosen nex-shared. The Manažér decides per version; nothing happens without this call."""
    try:
        project = project_service.get_by_id(db, project_id)
    except ValueError as exc:
        raise http_error(exc) from exc
    authz.authorize_project(current_user, project)
    if not project.source_path:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Projekt nemá zdrojovú cestu.")
    directories = project_surfaces_service.frontend_directories(project.type)
    if not nexshared_service.upgrade_source_pin(project.source_path, payload.target_version, directories=directories):
        # Since the lockfile step exists, this covers far more than a bad pin: npm unreachable, the
        # resolver failing, or the lockfile not actually reaching the target. Saying "neplatná verzia"
        # for a network blip sent the Manager looking for a typo that was not there.
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Povýšenie sa nepodarilo dokončiť — verzia knižnice sa nezapísala do zámku "
                "závislostí, takže by sa zostavovala pôvodná. V projekte sa nič nezmenilo. "
                "Skús to znova; ak to potrvá, over dostupnosť GitHubu."
            ),
        )
    committed = nexshared_service.commit_pin_upgrade(
        project.source_path, payload.target_version, directories=directories
    )
    return {"upgraded": True, "target_version": payload.target_version, "committed": committed}


def _template_options() -> list[TemplateOption]:
    return [
        TemplateOption(id=k, label=t.label, description=t.description)
        for k, t in app_template_service.TEMPLATES.items()
    ]


@router.get("/{project_id}/app-template-conversion", response_model=AppTemplateConversionOffer)
def get_app_template_conversion(
    project_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AppTemplateConversionOffer:
    """DEV-254: may this project be put onto an app template now — and if not, why (the form greys the offer out
    with the sentence). A project already on a template is offered nothing."""
    try:
        project = project_service.get_by_id(db, project_id)
    except ValueError as exc:
        raise http_error(exc) from exc
    authz.authorize_project(current_user, project)
    reason = app_template_service.conversion_refusal(db, project)
    return AppTemplateConversionOffer(
        available=reason is None,
        reason=reason,
        templates=_template_options(),
        default_template=app_template_service.DEFAULT_TEMPLATE,
    )


@router.post("/{project_id}/app-template-conversion", response_model=AppTemplateConversionResult)
def convert_to_app_template(
    project_id: UUID,
    payload: AppTemplateConversionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AppTemplateConversionResult:
    """DEV-254: put an existing project onto an app template — the cockpit adds the manifest and nex-app-kit in one
    commit and remembers the template; the next version moves the screens into the frame. Director 29.10.2026:
    „Začneme s projektom nex-knowledge“."""
    try:
        project = project_service.get_by_id(db, project_id)
    except ValueError as exc:
        raise http_error(exc) from exc
    authz.authorize_project(current_user, project)
    reason = app_template_service.conversion_refusal(db, project)
    if reason:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=reason)
    if payload.template not in app_template_service.TEMPLATES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=f"Šablóna aplikácie „{payload.template}“ neexistuje."
        )
    try:
        done = app_template_service.convert_project(
            Path(project.source_path),
            app_template_service.TemplateChoice(template=payload.template, ai=payload.ai),
            name=project.name,
            slug=project.slug,
            auth_mode=project.auth_mode,
            ports=(project.backend_port or 0, project.frontend_port or 0, project.db_port or 0),
        )
    except app_template_service.AppTemplateError as exc:
        # DEV-504 — a conversion the project's state cannot take is a refusal with its reason, not a server error.
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    project.template = payload.template
    db.commit()
    return AppTemplateConversionResult(
        template=payload.template, kit_version=done.kit_version, raised_packages=[str(r) for r in done.raised]
    )


@router.get("/{project_id}/app-kit-status", response_model=AppKitStatus)
def get_app_kit_status(
    project_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AppKitStatus:
    """DEV-253: the nex-app-kit of a project on an app template vs the newest release, with „Čo prinesie“ — the
    opt-in prompt when the Manažér founds a new version, as for nex-shared. A project without a template (or without
    a source) is offered nothing."""
    try:
        project = project_service.get_by_id(db, project_id)
    except ValueError as exc:
        raise http_error(exc) from exc
    authz.authorize_project(current_user, project)
    if not project.template or not project.source_path:
        return AppKitStatus()
    found = app_kit_service.status_for_source(project.source_path)
    return AppKitStatus(
        **found,
        # DEV-395: the settings offer the upgrade beside the languages when the kit does not know them yet.
        languages_known=app_languages.kit_knows(found["current"]),
        languages_from=dict(app_languages.KIT_SINCE),
    )


def _refuse_while_an_agent_works(db: Session, project: Project) -> None:
    """DEV-395/DEV-400: the kit's files are rewritten and committed only while no agent is at work in the checkout —
    they would change under its hands."""
    working = db.execute(
        select(Version.version_number)
        .join(PipelineState, PipelineState.version_id == Version.id)
        .where(Version.project_id == project.id, PipelineState.status == deploy_service.AGENT_WORKING_STATUS)
        .limit(1)
    ).scalar_one_or_none()
    if working is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Agent práve pracuje na verzii {working} — šablónu povýš, keď dokončí ťah (súbory rámu by mu zmenili "
                "pod rukami)."
            ),
        )


@router.get("/{project_id}/upgrade-brief", response_model=UpgradeBrief)
def get_upgrade_brief(
    project_id: UUID,
    version_number: str = Query(..., min_length=1, max_length=32),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UpgradeBrief:
    """DEV-440: the Zadanie of a new version ``version_number`` that only carries the libraries the Manažér upgraded
    since the previous finished version — the cockpit writes it from their change notes, the Manažér approves it."""
    try:
        project = project_service.get_by_id(db, project_id)
    except ValueError as exc:
        raise http_error(exc) from exc
    authz.authorize_project(current_user, project)
    if not project.source_path:
        return UpgradeBrief()
    coming = Version(id=uuid4(), project_id=project.id, version_number=version_number.strip())
    steps = delivery_statement.base_plan(db, coming)
    found = library_upgrades.upgrades(Path(project.source_path), steps)
    return UpgradeBrief(text=library_upgrades.founding_brief(found))


@router.post("/{project_id}/app-kit-upgrade", response_model=AppKitUpgradeResult)
def upgrade_app_kit(
    project_id: UUID,
    payload: AppKitUpgradeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AppKitUpgradeResult:
    """DEV-253: move the project's nex-app-kit to ``target_version`` — the frame and the server together, one commit
    — so the new version's Vizuál preview and build run on it. Nothing happens without this call."""
    try:
        project = project_service.get_by_id(db, project_id)
    except ValueError as exc:
        raise http_error(exc) from exc
    authz.authorize_project(current_user, project)
    if not project.template or not project.source_path:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Projekt nie je založený na šablóne aplikácie — nex-app-kit v ňom nie je čo povýšiť.",
        )
    # DEV-395: the upgrade is also offered beside the project's languages, while a version may be building.
    _refuse_while_an_agent_works(db, project)
    # DEV-414: the step that failed and what it found — not one sentence for every cause.
    problem = app_kit_service.upgrade_problem(project.source_path, payload.target_version, project.template)
    if problem is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Povýšenie šablóny sa nepodarilo dokončiť — {problem}. Rám ani server sa nezmenili.",
        )
    committed = app_kit_service.commit_upgrade(project.source_path, payload.target_version, project.slug)
    return AppKitUpgradeResult(upgraded=True, target_version=payload.target_version, committed=committed)


@router.post("/{project_id}/app-kit-commit", response_model=AppKitUpgradeResult)
def commit_app_kit(
    project_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AppKitUpgradeResult:
    """DEV-400: save in the project's git an upgrade of nex-app-kit its files already carry — one whose commit failed.
    Only the kit's own files go into the commit; nothing else in the project is touched."""
    try:
        project = project_service.get_by_id(db, project_id)
    except ValueError as exc:
        raise http_error(exc) from exc
    authz.authorize_project(current_user, project)
    if not project.template or not project.source_path:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Projekt nie je založený na šablóne aplikácie — nex-app-kit v ňom nie je čo uložiť.",
        )
    _refuse_while_an_agent_works(db, project)
    version = app_kit_service.uncommitted_version(project.source_path)
    if version is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Šablóna aplikácie je v gite projektu uložená tak, ako ju majú jeho súbory — nie je čo uložiť.",
        )
    committed = app_kit_service.commit_upgrade(project.source_path, version, project.slug)
    if not committed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Povýšenie šablóny na {version} sa do gitu projektu nepodarilo uložiť ani teraz — podrobnosti sú "
                "v logu NEX Studio Visual."
            ),
        )
    return AppKitUpgradeResult(upgraded=True, target_version=version, committed=True)


def _reference_docs(project: Project) -> ReferenceDocsRead:
    root = Path(project.source_path) if project.source_path else None
    if root is None:
        return ReferenceDocsRead(running=False, items=[])
    return ReferenceDocsRead(
        running=reference_docs.running(root),
        items=[
            ReferenceDocRead(
                path=one.path,
                url=one.url,
                description=one.description,
                ok=one.ok,
                said=one.said,
                size=one.size,
                fetched_at=one.fetched_at,
            )
            for one in reference_docs.state(root)
        ],
    )


@router.get("/{project_id}/references", response_model=ReferenceDocsRead)
def get_reference_docs(
    project_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReferenceDocsRead:
    """DEV-511 — the documents from the internet the cockpit downloaded into the project: what came, what did not
    and why. Empty for a project whose brief listed none."""
    try:
        project = project_service.get_by_id(db, project_id)
    except ValueError as exc:
        raise http_error(exc) from exc
    authz.authorize_project(current_user, project)
    return _reference_docs(project)


@router.post("/{project_id}/references/retry", response_model=ReferenceDocsRead)
def retry_reference_docs(
    project_id: UUID,
    background: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReferenceDocsRead:
    """DEV-511 — „Stiahnuť znova“: download again what did not come; what came stays. Runs after the answer."""
    try:
        project = project_service.get_by_id(db, project_id)
    except ValueError as exc:
        raise http_error(exc) from exc
    authz.authorize_project(current_user, project)
    answer = _reference_docs(project)
    if not any(not one.ok for one in answer.items):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Všetky podklady sú stiahnuté.")
    if not answer.running:
        background.add_task(reference_docs.start, Path(project.source_path), None)
    return answer.model_copy(update={"running": True})


@router.get("/{project_id}/git-status")
def get_git_status(
    project_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Working-tree preflight for the New-Version flow (v4.0.25): is the project's tree
    clean enough to found a version? A dirty tree would surface uncommitted work to the
    pipeline agent as an expert scope question the operator can't answer (Tibor/Nazar lens).
    A project with no source path has nothing to guard → reported clean."""
    try:
        project = project_service.get_by_id(db, project_id)
    except ValueError as exc:
        raise http_error(exc) from exc
    authz.authorize_project(current_user, project)
    try:
        # DEV-175: the same answer every founding of a version is refused over.
        return unsaved_work.status(project.source_path)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


class _GitCommitRequest(BaseModel):
    message: Optional[str] = None


@router.post("/{project_id}/git-commit")
def commit_git(
    project_id: UUID,
    payload: _GitCommitRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Commit the pending changes the guard shows so the tree is clean before founding (the guard's
    "Uložiť ich" action). Preserves work — the safe, default resolution. DEV-203: the cockpit's own
    files stay out, as they stay off the guard."""
    try:
        project = project_service.get_by_id(db, project_id)
    except ValueError as exc:
        raise http_error(exc) from exc
    authz.authorize_project(current_user, project)
    if not project.source_path:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Projekt nemá zdrojovú cestu.")
    try:
        result = unsaved_work.save(project.source_path, payload.message or "")
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    if not result.get("ok"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=result.get("error", "Commit zlyhal"))
    return result


@router.post("/{project_id}/git-discard")
def discard_git(
    project_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Discard the pending changes the guard shows → clean tree (the guard's "Zahodiť" action).
    Destructive; the FE gates it behind an explicit operator confirmation. DEV-203: the cockpit's
    own files are left as they are."""
    try:
        project = project_service.get_by_id(db, project_id)
    except ValueError as exc:
        raise http_error(exc) from exc
    authz.authorize_project(current_user, project)
    if not project.source_path:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Projekt nemá zdrojovú cestu.")
    try:
        result = unsaved_work.discard(project.source_path)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    if not result.get("ok"):
        # Pass the service's own reason through. It distinguishes "nothing was deleted, these items
        # cannot be discarded" from "the tree is still dirty afterwards" — a difference the Manager
        # must see, because one of them means his work is intact and the other does not. The generic
        # sentence that used to be here hid both.
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=result.get("error") or "Zahodenie zmien zlyhalo.",
        )
    return result


@router.post(
    "",
    response_model=ProjectRead,
    status_code=status.HTTP_201_CREATED,
    responses={
        409: {"model": PortConflictError, "description": "Port or slug conflict"},
        422: {"model": GitHubRepoNotFoundError, "description": "Validation error or GitHub repo not found"},
    },
)
def create_project(
    payload: ProjectCreate,
    current_user: User = Depends(require_shu_or_above),
    db: Session = Depends(get_db),
) -> ProjectRead:
    """Create a new project.

    Validates before persisting:

    * **Slug uniqueness** — 409 if another project uses the same slug.
    * **Port range** — 422 if any supplied port is outside 10100–14999.
    * **Port uniqueness across projects** — 409 if any supplied port
      is already allocated to another project.
    * **Same-row port uniqueness** — 422 if the payload contains the
      same port number in two different port columns.

    On success:

    * **Creates the GitHub repository** via
      ``github_validation.create_github_repo`` before any DB state
      changes. Failure → 500 and no further work is attempted. A repo
      that already exists is treated as success — reruns and
      deliberate reuse both work. Skipped when ``repo_url`` is NULL.
    * **Seeds the AI Agent's per-project ``MEMORY.md``** in the project
      workspace (``/opt/projects/<slug>/``) once the Stage-3 init script
      has created the checkout. This is the single source of truth for
      project status / history (CR-V2-016, R-DOUBLEWRITE); the old
      DB-driven STATUS.md / HISTORY.md seeding is retired. The agent owns
      every later write (exactly one writer).
    * **Auto-creates initial version v0.1.0** in ``planned`` status —
      per main CLAUDE.md §2 (no spec change without a version binding).
    * The DB insert, version creation and commit happen in a single
      transaction — a failure at any step rolls the row back. If a later
      stage fails after the GitHub repo was already created, the repo
      stays dangling (documented known-item; manual cleanup on the
      GitHub side).
    """
    # DEV-160: a Web project's second frontend is not known to every phase yet — founding one would give a project the
    # cockpit cannot build, preview, verify or deploy. DEV-164 opens it (project_surfaces.WEB_PROJECTS_AVAILABLE).
    if payload.type == project_surfaces_service.WEB and not project_surfaces_service.WEB_PROJECTS_AVAILABLE:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=project_surfaces_service.WEB_NOT_YET
        )

    # Pre-creation validation (ports).
    _validate_ports(db, payload)

    # v4.0.35: the creator is the AUTHENTICATED user — never a client-supplied UUID (that let any caller
    # forge created_by / fall back to a random ri). This binds project ownership to the real creator, so
    # the authz layer can scope a Junior to their own projects.
    payload.created_by = current_user.id

    # Notification owner (CR-NS-012) defaults to the creator when omitted.
    if payload.owner_id is None:
        payload.owner_id = payload.created_by

    gh_timeout = float(system_setting_service.get_int(db, "github_api_timeout_seconds"))
    # The configured organisation, resolved ONCE and threaded through every repo-derived stage below
    # (scaffold argv, push+verify, CI runner, branch protection). Stage 1 honours ``repo_url``
    # verbatim; the later stages used to re-derive an owner and fell back to a hardcoded one, so a
    # non-default organisation was honoured at repo creation and nowhere else.
    github_org = resolve_github_org(db)

    # DEV-37: protection GitHub will refuse is refused here, before anything happens — not discovered after the
    # repository exists, as a warning on a project that was promised a protected branch.
    if payload.enable_branch_protection and payload.repo_url and not _branch_protection_available(db):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=BRANCH_PROTECTION_NOTE)

    # Stage 1 — GitHub repo. Runs before any DB state so a failure is
    # fully reversible (nothing has happened yet on our side).
    if payload.repo_url:
        try:
            github_validation_service.create_github_repo(
                payload.repo_url,
                description=payload.description or "",
                private=True,
                timeout=gh_timeout,
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=GitHubRepoNotFoundError(detail=str(exc), repo_url=payload.repo_url).model_dump(),
            ) from exc
        except RuntimeError as exc:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Repozitár na GitHube sa nepodarilo založiť: {exc}",
            ) from exc
        except httpx.HTTPError as exc:
            logger.warning("GitHub API network error for %r", payload.repo_url, exc_info=True)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"GitHub nebol dostupný pri zakladaní repozitára {payload.repo_url}: {exc}",
            ) from exc

    # Did WE scaffold the workspace this request is about? Only then may a failure discard it.
    # Starts False so the exits that fire before any scaffolding — a duplicate slug, a rejected
    # payload — can never reach the rmtree, and is answered for real just before Stage 3 runs.
    scaffolded_here = False

    try:
        project = project_service.create(db, payload)
        # Vzorkuje sa TU, ešte pred čímkoľvek, čo by do priečinka zapísalo: raz init.sh prebehne, jeho
        # vlastný výstup sa nedá odlíšiť od súborov, ktoré tam priniesol Manažér. Čítanie je jedno a
        # kľúčuje sa ním všetko nižšie — upratovanie, scaffold aj to, či sa vymýšľa prvá verzia.
        # (Presunuté sem z miesta tesne pred scaffoldom, aby o prevzatí vedelo aj zakladanie verzie —
        # ICCINT-89.)
        scaffolded_here = not _workspace_holds_foreign_files(project.source_path)
        adopting = bool(project.source_path) and not scaffolded_here
        # CR-V2-016: STATUS.md/HISTORY.md DB-driven seeding is RETIRED — the AI Agent's
        # own per-project ``MEMORY.md`` is the single source of truth (R-DOUBLEWRITE).
        # The memory is seeded AFTER the workspace exists (Stage 3, ``invoke_init_script``),
        # since it lives in the project workspace (``/opt/projects/<slug>/MEMORY.md``).
        # Auto-create initial version v0.1.0 (planned) per three-agent architecture.
        # Main CLAUDE.md §2: žiadna zmena dokumentu v docs/specs/ bez priradenia
        # ku konkrétnej verzii. Designer's Step 0 VERSION binding finds this
        # version to begin work; status defaults to 'planned' via DB server_default.
        # ICCINT-89: prevzatému projektu sa verzia NEVYMÝŠĽA.
        #
        # Novému projektu sa prvá verzia 0.1.0 založiť musí — bez nej sa v ňom nedá začať a §2 charty
        # hovorí, že žiadna zmena dokumentu neexistuje bez verzie. Pri PREVZATÍ je to však výmysel:
        # projekt svoju históriu má. Zmerané 09.09.2026 na NEX Managerovi — aplikácia bežala ako 1.0.99
        # a v docs/specs/versions/ mala v0.1.0 aj v1.0.0, kým kokpit ukazoval jedinú „plánovanú“ 0.1.0.
        #
        # ⚠️ A nebolo to len nepekné číslo: priečinok docs/specs/versions/v0.1.0/ tam UŽ EXISTOVAL
        # a mal vlastný obsah. Keby sa tá vymyslená verzia rozbehla, písalo by sa do cudzích dokumentov.
        #
        # Prvú verziu si teda pri prevzatí založí Manažér sám — a to číslo, ktoré na disku naozaj je,
        # vidí v prehliadke pred prevzatím (``project_adoption.discover``).
        if not adopting:
            version_service.create(
                db,
                project.id,
                VersionCreate(version_number="0.1.0", name="Initial prototype"),
                user_id=payload.created_by,
            )
        # CR-R2-1 (#1a): set uat_slug at creation so a deployable app carries its UAT target from the
        # start (early visibility — the completion guard + UAT board no longer wait for the Phase-3 lazy
        # derive at first release). Idempotent (set_uat_slug flushes; the route's db.commit() persists it).
        # An underivable slug must NOT 500 the create — log + continue; the Phase-3 lazy derive stays the
        # safety net.
        try:
            project_service.set_uat_slug(db, project)
        except ValueError as exc:
            logger.warning("uat_slug not set at create for slug=%s: %s", project.slug, exc)
        # Stage 3 — filesystem bootstrap via icc-claude-template/init.sh.
        # Runs BEFORE db.commit() so a bootstrap failure rolls back the
        # DB row cleanly. Disabled when template_init_script_path is empty.

        # ICCINT-85: PREVZATIE — priečinok už obsahuje projekt, takže sa doň nescaffolduje.
        #
        # Príznak ``adopted`` v systéme bol už predtým a chartre ho rešpektovali, ale zakladanie napriek
        # nemu spúšťalo ``init.sh`` vždy. Ten sa pri prevzatí zastavil na vlastnej poistke:
        # „ERROR: /opt/projects/nex-manager/CLAUDE.md already exists (use --force to overwrite)“ —
        # zmerané 09.09.2026 pri treťom pokuse o prevzatie NEX Managera. Prevzatie cez kokpit teda
        # nikdy nemohlo prejsť.
        #
        # Vynecháva sa TROJE, a každé z iného dôvodu:
        #   * scaffold — do hotového projektu niet čo rozbaliť a jeho poistka to správne odmieta;
        #   * odoslanie do repozitára — repozitár existuje a je odoslaný, tu by sme len tlačili
        #     miestny stav do cudzej histórie;
        #   * kroky po scaffolde (CI, ochrana vetvy, skúšobné spustenie) — bežiacemu projektu by
        #     prepisovali nastavenia, ktoré si niekto nastavil sám, a skúšobné spustenie robí
        #     ``docker compose down -v``, čo by živému projektu zmazalo databázu.
        #
        # Chartre agenta sa dopĺňajú aj tak (nižšie, s ``adopted=True``) — bez nich by sa v projekte
        # nedal spustiť agent, a to je práve to, kvôli čomu sa preberá.
        if adopting:
            logger.info(
                "Prevzatie projektu slug=%s — priečinok %s už obsahuje projekt, takže sa nescaffolduje, "
                "neodosiela do repozitára ani nenastavuje CI; dopĺňajú sa iba pravidlá agenta",
                project.slug,
                project.source_path,
            )

        try:
            if not adopting:
                invoke_init_script(db, project)
        except TemplateBootstrapError as exc:
            db.rollback()
            # init.sh runs under `set -euo pipefail` and writes CLAUDE.md well before it finishes, so
            # anything failing after that point — the nex-shared lock guard, a git commit, a full
            # disk, the subprocess timeout — leaves a half-scaffolded directory behind. That directory
            # then blocks the slug FOREVER: the DB row is gone, so no delete route can reach it, and a
            # retry dies in Stage 1 on the leftover. This exit was the one most likely to produce it
            # and the one that did not clean up.
            _discard_orphaned_workspace(project.source_path, project.slug, scaffolded_by_this_create=scaffolded_here)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Priečinok projektu sa nepodarilo pripraviť: {exc}",
            ) from exc

        # CR-V2-018: provision the v2 two-agent ``Pravidlá agenta`` charters into the just-bootstrapped
        # workspace + normalise it to v2 shape. HARD step (unlike the best-effort post-scaffold seeds):
        # the engine fail-closes on a missing ai-agent/auditor charter, so a silent skip would block the
        # pipeline at first dispatch with "Agent dispatch failed". Rolls back + 500s on failure (mirrors
        # Stage 3); no-ops when there is no checkout on disk (dry-run / disabled bootstrap). Bound to the
        # engine's project root (``PROJECTS_ROOT / slug`` = the agent's cwd + charter-read root), NOT
        # ``source_path`` — equal under the invariant, but binding here keeps charters + deny globs aligned
        # with where the engine actually reads/runs.
        from backend.services.claude_agent import PROJECTS_ROOT
        from backend.services.create_project_postscaffold import (
            ProvisioningError,
            provision_v2_agent_charters,
        )

        # ICCINT-51: zapíš, ako projekt vznikol. Pôvodné pravidlá prevzatého projektu odloží zakladanie nižšie
        # (``.pre-nex-studio``); charty kokpitu sa od DEV-47 obnovujú v každom projekte pred novým sedením agenta.
        project.adopted = not scaffolded_here
        db.flush()
        try:
            provision_v2_agent_charters(
                PROJECTS_ROOT / project.slug,
                project.slug,
                project.name,
                adopted=not scaffolded_here,
                project_type=project.type,
                # DEV-253: an adopted project keeps its own frame, so its agents get no template rules either.
                template=None if adopting else payload.template,
                languages=list(project.languages or app_languages.DEFAULT_LANGUAGES),
            )
        except ProvisioningError as exc:
            db.rollback()
            _discard_orphaned_workspace(project.source_path, project.slug, scaffolded_by_this_create=scaffolded_here)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Príprava pokynov pre agentov projektu zlyhala: {exc}",
            ) from exc

        # DEV-253: a project on an app template gets the template's frame — frontend, server, compose, its settings —
        # filled from the newest nex-app-kit over what init.sh made, and committed before the first push. HARD step
        # like the charters: a project announced on the template without its frame would send the agent to build one.
        if payload.template and adopting:
            # An adopted project keeps its own frame: the template is not filled over it, so it is not remembered
            # on it either — the agents would build it as a project on the template.
            project.template = None
            # DEV-395: languages live in the template's catalogs — an adopted project speaks what its code speaks.
            project.languages = list(app_languages.DEFAULT_LANGUAGES)
        elif payload.template:
            try:
                app_template_service.apply_template(
                    PROJECTS_ROOT / project.slug,
                    app_template_service.TemplateChoice(
                        template=payload.template,
                        ai=payload.ai,
                        languages=tuple(payload.languages),
                        guide=payload.guide,
                    ),
                    name=project.name,
                    slug=project.slug,
                    auth_mode=project.auth_mode,
                    ports=(project.backend_port or 0, project.frontend_port or 0, project.db_port or 0),
                    # DEV-523: a Web project on the template — its web from the template too.
                    web_port=project.web_port if project.type == "web" else None,
                )
            except app_template_service.AppTemplateError as exc:
                db.rollback()
                _discard_orphaned_workspace(
                    project.source_path, project.slug, scaffolded_by_this_create=scaffolded_here
                )
                raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)) from exc

        # CR-V2-016: seed the AI Agent's per-project ``MEMORY.md`` (single source of
        # truth — replaces the retired STATUS.md/HISTORY.md DB-driven seeding). One-shot
        # scaffold in the just-bootstrapped workspace; the agent owns every later write
        # (R-DOUBLEWRITE — exactly one writer). No-ops when there is no checkout on disk
        # (dry-run / disabled bootstrap) or when a memory already exists.
        project_memory.seed_memory(project.slug, project.name)

        # Stage 4 — F-004 K-001 push + verify, K-002 rollback on failure.
        # Runs only if payload.repo_url + source_path + .git directory exist.
        # The .git check is post-init.sh: dry-run mode, disabled bootstrap
        # (template_init_script_path=""), or partial scaffold failure all
        # legitimately produce no .git → Stage 4 logged + skipped (best-effort,
        # matches Stage 5+6 pattern). Rollback v partial-push-failure:
        # local .git deleted; GitHub repo zostáva (manual cleanup by Director).
        stage4_should_run = (
            not adopting  # ICCINT-85: prevzatý projekt je v repozitári už dávno — netlačíme doň nič
            and payload.repo_url
            and project.source_path
            and Path(project.source_path).joinpath(".git").is_dir()
        )
        if stage4_should_run:
            from backend.services.template_bootstrap import _repo_from_url

            repo_full_name = _repo_from_url(payload.repo_url, project.slug, default_owner=github_org)
            try:
                push_and_verify(target=project.source_path, repo_full_name=repo_full_name)
            except GitPushVerificationError as exc:
                # K-002: clean up local .git so re-run is idempotent
                rollback_partial_state(
                    target=project.source_path,
                    repo_full_name=repo_full_name,
                    delete_github_repo=False,  # Director confirms manually
                )
                db.rollback()
                _discard_orphaned_workspace(
                    project.source_path, project.slug, scaffolded_by_this_create=scaffolded_here
                )
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail=(
                        f"Odoslanie projektu na GitHub a jeho overenie zlyhalo: {exc}. Miestny priečinok som zmazal, "
                        "takže projekt s rovnakým menom sa dá založiť znova. Repozitár "
                        f"{repo_full_name} na GitHube ostal — ak ho netreba, zmaže ho náš technický tím."
                    ),
                ) from exc
        elif payload.repo_url and project.source_path:
            # repo_url + source_path set but no .git — log info, skip Stage 4.
            # Common in tests (init.sh dry-run mode) or disabled bootstrap.
            logger.info(
                "Stage 4 (push+verify) SKIPPED for slug=%s — no .git directory in %s "
                "(init.sh dry-run, disabled bootstrap, or partial scaffold)",
                project.slug,
                project.source_path,
            )

        # Stage 5+6 — F-004 K-004 smoke test + K-005 CI/CD opt-in.
        # Both are best-effort (logged warnings, NIE 500) — partial success
        # acceptable. Director can re-run smoke / wire CI manually if needed.
        from backend.services.create_project_postscaffold import (
            run_post_scaffold_steps,
        )

        # ICCINT-85: pri prevzatí sa kroky po scaffolde nespúšťajú (viď dôvod vyššie), ale mlčať sa
        # o tom nesmie — Manažér musí vedieť, že prevzatý projekt si CI a ochranu vetvy drží vlastnú.
        # ICCINT-121: a MUSÍ sa povedať aj to jediné, čo sa naozaj zmenilo. Veta dovtedy menovala
        # štyri veci, ktoré sa NESPRAVILI, a zamlčala tú jednu, ktorá sa spravila — koreňová charta
        # sa prepisuje (``provision_v2_agent_charters``, pôvodná ide bokom ako ``.pre-nex-studio``).
        # Vymenovať vynechané kroky a zatajiť vykonaný je horšie než nepovedať nič: Manažér z toho
        # odchádza s presvedčením, že sa projektu nikto nedotkol.
        setup_warnings = (
            [
                "Projekt bol prevzatý, takže sa doň nezasahovalo: nenastavovalo sa CI, ochrana vetvy "
                "ani skúšobné spustenie. Ak si ich projekt už má, platia ďalej.",
                "Prepísala sa charta CLAUDE.md — pôvodná je vedľa nej ako CLAUDE.md.pre-nex-studio. "
                "Vlastné pravidlá z nej treba do novej charty preniesť, inak pre tento projekt "
                "prestanú platiť.",
                *([ADOPTED_WITHOUT_TEMPLATE] if payload.template else []),
            ]
            if adopting
            else run_post_scaffold_steps(
                target=project.source_path or "",
                slug=project.slug,
                repo_url=payload.repo_url,
                project_type=project.type,
                auth_mode=project.auth_mode,
                enable_cicd=payload.enable_cicd,
                full_smoke=payload.full_smoke,
                enable_branch_protection=payload.enable_branch_protection,
                github_org=github_org,
            )
        )

        # Align the freshly scaffolded (root-owned) workspace with the 1000:1000 convention so the
        # non-root Vizuál sandbox can operate on it. Last step of scaffolding, so it covers everything
        # init.sh + charter provisioning + post-scaffold wrote. Best-effort (never aborts the create).
        workspace_owner.chown_workspace(project.source_path)

        # ICCINT-88: zapíš to k projektu, nie len do odpovede. Dialóg zakladania po úspechu odchádza
        # na stránku projektu, takže odpoveď zanikne skôr, než ju stihne niekto prečítať — a správa,
        # ktorú nikto neprečíta, je to isté ako ticho. Zmerané 09.09.2026 pri prevzatí NEX Managera.
        project.setup_warnings = setup_warnings

        db.commit()

        # Record the block in the ONE registry (ICCINT-2). Runs after the commit so we never
        # claim a block for a create that rolled back. Reading the registry stops us handing out
        # a neighbour's ports; writing back is what stops the registry going stale again — every
        # hole found on 21.08.2026 came from an allocation nobody copied into the KB by hand.
        # Best-effort, but the failure travels to the Manažér in setup_warnings rather than dying
        # in the log: an unrecorded block is exactly how the next project gets handed this one.
        block_warning = port_registry_service.record_allocation(
            slug=project.slug,
            base=project.backend_port,
            block_size=system_setting_service.get_int(db, "port_block_size") or 10,
            backend_port=project.backend_port,
            frontend_port=project.frontend_port,
            db_port=project.db_port,
        )
        if block_warning:
            # Zápis do evidencie portov beží ZÁMERNE až po commite (aby sme netvrdili blok pre
            # založenie, ktoré sa vrátilo späť) — takže jeho výsledok potrebuje vlastný zápis.
            setup_warnings = [*setup_warnings, block_warning]
            project.setup_warnings = setup_warnings
            db.commit()
    except ValueError as exc:
        db.rollback()
        raise http_error(exc) from exc
    except OSError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Súbory projektu sa nepodarilo pripraviť: {exc}",
        ) from exc
    db.refresh(project)
    # What did NOT finish. The steps are best-effort by design and the project is genuinely created,
    # but "the Manager can finish manually" only works if he is told there is something to finish.
    # Číta sa z projektu, nie z premennej vedľa — inak by odpoveď hovorila niečo iné než to, čo si
    # o sebe projekt pamätá, a stránka projektu by ukazovala tretiu verziu pravdy (ICCINT-88).
    return ProjectRead.model_validate(project)


@router.patch("/{project_id}", response_model=ProjectRead)
def update_project(
    project_id: UUID,
    payload: ProjectUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProjectRead:
    """Partially update a project's mutable fields.

    ``id``, ``slug``, ``type``, ``auth_mode``, ``created_by`` and
    ``created_at`` are immutable; ``updated_at`` is refreshed by the ORM. Fields omitted from
    the payload are left unchanged.
    """
    project_row = authz.assert_project_id_access(db, current_user, project_id)
    # DEV-703: archiving goes through the archive's own rule — never while an agent works or a deploy runs.
    if payload.status == project_archive.ARCHIVED and not project_archive.is_archived(project_row):
        refused = project_archive.refusal_to_archive(db, project_row)
        if refused:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=refused)

    # Ports get the SAME scrutiny as on create. Without this the update path could write a
    # port the create path refuses — a reserved block, or one another project already holds.
    # ``project_id`` keeps the project's own current ports from reading as a conflict.
    touches_ports = any(field in payload.model_fields_set for field in ("backend_port", "frontend_port", "db_port"))
    if touches_ports:
        _validate_ports(db, payload, project_id=project_id)

    try:
        project = project_service.update(db, project_id, payload)
        db.commit()
    except ValueError as exc:
        db.rollback()
        raise http_error(exc) from exc
    db.refresh(project)

    # Move the block in the registry too. A port changed here and left unrecorded there is
    # exactly the drift ICCINT-2 removed: the abandoned block would stay reserved against
    # everyone else and the new one would look free to the next project.
    result = ProjectRead.model_validate(project)
    if touches_ports:
        block_warning = port_registry_service.record_allocation(
            slug=project.slug,
            base=project.backend_port,
            block_size=system_setting_service.get_int(db, "port_block_size") or 10,
            backend_port=project.backend_port,
            frontend_port=project.frontend_port,
            db_port=project.db_port,
        )
        if block_warning:
            result.setup_warnings = [block_warning]
    return result


class ProjectArchiveState(BaseModel):
    """DEV-703 — whether the project is archived, and why it cannot be archived now (``None`` when it can)."""

    archived: bool
    refusal: Optional[str] = None


def _archive_state(db: Session, project: Project) -> ProjectArchiveState:
    archived = project_archive.is_archived(project)
    return ProjectArchiveState(
        archived=archived, refusal=None if archived else project_archive.refusal_to_archive(db, project)
    )


@router.get("/{project_id}/archive", response_model=ProjectArchiveState)
def archive_state(
    project_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProjectArchiveState:
    """DEV-703 — what the project page offers: „Archivovať“ (greyed with the reason) or „Vrátiť z archívu“."""
    return _archive_state(db, authz.assert_project_id_access(db, current_user, project_id))


@router.post("/{project_id}/archive", response_model=ProjectArchiveState)
def archive_project(
    project_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProjectArchiveState:
    """DEV-703 — archive the project (its owner or the admin): not developed, its installations keep running.

    * **409** — an agent works on one of its versions, an installation is being deployed, or it is archived already.
    """
    project = authz.assert_project_id_access(db, current_user, project_id)
    try:
        project_archive.archive(db, project)
    except ValueError as exc:  # refused before anything changed
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    db.commit()
    return _archive_state(db, project)


@router.post("/{project_id}/restore", response_model=ProjectArchiveState)
def restore_project(
    project_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProjectArchiveState:
    """DEV-703 — bring the project back from the archive, as it was (its unfinished version included).

    * **409** — the project is not archived.
    """
    project = authz.assert_project_id_access(db, current_user, project_id)
    try:
        project_archive.restore(db, project)
    except ValueError as exc:  # refused before anything changed
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    db.commit()
    return _archive_state(db, project)


@router.delete("/{project_id}", response_model=ProjectDeleted)
def delete_project(
    project_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_shu_or_above),
    kb_writer: KnowledgeBaseWriter = Depends(get_knowledge_base_writer),
    rag_indexer: RAGIndexer = Depends(get_rag_indexer),
    delete_github: bool = Query(
        default=False,
        description=(
            "When true, also delete the project's GitHub repository via "
            "the API (needs delete_repo token scope). Default false — "
            "only the DB row and KB folder are removed, repo stays."
        ),
    ),
) -> ProjectDeleted:
    """Hard-delete a project by primary key.

    Guards (CR-V2-027, v4.0.35): **owner or privileged** (the project's creator, or an ``ri``/``ha`` lead;
    a Junior can delete only their OWN project, others get 403),
    **only a project that has never had a successful PROD deploy** — once a project graduates to PROD it
    can only be archived (409 otherwise) — and **only a project whose UAT teardown destroys no data**
    (409 otherwise): the teardown below is ``docker compose down -v``, so a UAT that was really deployed
    would lose its database with it (see :func:`_uat_teardown_destroys_data`). Archiving is the preferred
    soft-disable path generally — callers should prefer ``PATCH`` with ``status='archived'`` and reserve
    delete for early/throwaway projects.

    Every inbound FK to ``projects.id`` uses ``ON DELETE CASCADE``, so
    dependent rows (modules, specifications, design documents,
    KB docs, architect sessions, epics, delegations, migration
    tables, report configs — and the project's **customers** with their whole
    **deploy/acceptance history**) are removed automatically.

    Side effects on success:

    * The project's UAT environment ``{uat_slug}`` is torn down with ``docker compose down -v``
      (best-effort). The ``-v`` takes its volumes, so this is destructive — hence the guard above,
      which lets the delete through only when there is no UAT data to lose.

    * The on-disk project workspace ``{source_path}`` (= ``/opt/projects/{slug}``, incl. the per-project
      ``MEMORY.md``) is removed so the slug can be cleanly re-created (best-effort, guarded to a path
      strictly under PROJECTS_ROOT).
    * The KB folder ``{knowledge_base_path}/projects/{slug}/`` (any
      project-scoped KB docs) is removed so a deleted project leaves no
      orphaned KB tree.
    * The project's RAG entries (Qdrant points in tenant ``icc`` whose
      ``source_file`` is under ``projects/{slug}/``) are removed too, so a
      deleted project also leaves no ghost in RAG search — best-effort,
      keyed on the slug prefix (the disk docs are already gone).
    * If ``delete_github=true`` is passed, the backing GitHub
      repository is deleted too. Off by default — the DB row and KB
      folder go, but the repo stays in case the caller wants to
      re-register the project later or keep history on GitHub.
    """
    # Capture slug + repo_url before deletion so we can drive the
    # KB / GitHub cleanup after the DB row is gone. Uses the service
    # lookup so "missing" still surfaces as a clean ValueError.
    try:
        project = project_service.get_by_id(db, project_id)
    except ValueError as exc:
        raise http_error(exc) from exc
    # v4.0.35: delete was owner-or-admin — now owner-or-admin (a Junior may delete their OWN throwaway project; a
    # Medior does NOT gain delete on projects they don't own). ha is NOT privileged for this write.
    authz.authorize_project(current_user, project)

    slug = project.slug
    repo_url = project.repo_url
    source_path = project.source_path  # capture before delete for workspace cleanup (CR-V2-027)
    uat_slug = project.uat_slug  # capture before delete for UAT teardown (v0.9.0 Phase 3 CR-2)
    # DEV-162: every frontend has its own Vizuál preview — captured before the row is gone.
    preview_directories = tuple(s.directory for s in project_surfaces_service.surfaces_of(project))
    # DEV-342: the images the cockpit built for it — read from its compose before the workspace goes.
    images = orchestrator.project_images(Path(source_path) / "docker-compose.yml") if source_path else []
    notes: list[str] = []
    left_behind: list[str] = []

    # CR-V2-027: a project graduates to PROD on its first successful prod deploy; from then on it can
    # only be archived, never hard-deleted (the deploy audit trail + any live customers must survive).
    if deploy_service.project_had_prod_deploy(db, project_id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Projekt {slug!r} už bol nasadený do PROD — namiesto mazania ho archivuj (PATCH status='archived')."
            ),
        )

    # Same guard for a UAT that holds data (audit 2026-07-28). The teardown below is
    # ``docker compose down -v`` — it takes the UAT database and everything the customer ever entered
    # into it, which is exactly as irreversible as the PROD history the guard above protects. Covering
    # PROD but not UAT was an oversight, not a policy: /opt/uat carries live customer data, and a
    # project slug maps straight onto it (``nex-inbox`` → ``/opt/uat/inbox``). A project whose UAT
    # would really be destroyed can therefore only be archived, same as a PROD one.
    if uat_slug and _uat_teardown_destroys_data(db, project_id, uat_slug):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Projekt {slug!r} má UAT prostredie {uat_slug!r} s databázou — jeho zmazanie by ju aj so "
                f"všetkými údajmi, ktoré do nej zákazník zadal, nenávratne odstránilo. Namiesto mazania ho "
                f"archivuj (PATCH status='archived')."
            ),
        )

    try:
        # DEV-342: an idea is never deleted with its project — it goes back to Nápady with its talk, in this commit.
        returned = ideas_service.back_to_ideas(db, project_id)
        project_service.delete(db, project_id)
        db.commit()
    except ValueError as exc:
        db.rollback()
        raise http_error(exc) from exc

    # UAT teardown — orphan prevention (v0.9.0 Phase 3 CR-2). A deleted project's UAT is orphaned:
    # tear down its containers (`docker compose down -v`) + reclaim the allocated port. Best-effort,
    # never raises, never undoes the committed delete — mirrors the KB / GitHub cleanups below.
    # (Version supersede is NOT a teardown — a new version of a LIVE project redeploys the same UAT.)
    if uat_slug:
        ok, detail = uat_provisioner.teardown_uat(uat_slug)
        if not ok:
            logger.warning("UAT teardown failed for deleted project %r (uat_slug=%r): %s", slug, uat_slug, detail)

    # CI runner teardown — orphan prevention (Director 2026-07-16). A deleted project's runner and its own Docker
    # daemon (DEV-145) would otherwise linger; remove them. Best-effort, never raises, never undoes the committed
    # delete — mirrors the UAT teardown above.
    from backend.services import ci_runner

    ci_runner.deprovision(slug)
    notes += [f"Rozhovor „{title}“ je späť v Projektantovi celý, aj so zadaním." for title in returned]
    stayed = (port_registry_service.release_allocation(slug), orchestrator.throw_away_project_images(images))
    left_behind += [sentence for sentence in stayed if sentence]

    # DEV-109: the project's preview — container vizual-<slug> and the route its labels give Traefik — would
    # otherwise keep serving a deleted project's frontend. Best-effort and logged, like every cleanup around it.
    # DEV-162: the preview of every frontend of the project — a Web project's web has one of its own.
    # DEV-534: the screenshots pasted into its conversations.
    conversation_images.remove_project(slug)
    for directory in preview_directories:
        try:
            vizual_sandbox.teardown(slug, directory=directory)
            if vizual_sandbox.status(slug, directory=directory)["running"]:
                logger.warning(
                    "Preview %s still runs after deleting project %r",
                    vizual_sandbox.container_name(slug, directory),
                    slug,
                )
        except ValueError as exc:
            logger.warning("Preview cleanup skipped for deleted project %r: %s", slug, exc)

    # KB cleanup — best-effort. A failure here does not undo the DB
    # delete (that has already committed); we log and return 204 so
    # the caller sees the project as gone, and a follow-up orphan
    # scan picks up any stragglers.
    try:
        kb_writer.delete_project(slug)
    except OSError as exc:
        logger.warning("KB cleanup failed for deleted project %r: %s", slug, exc)

    # RAG cleanup — best-effort. The KB rmtree above clears the project's docs
    # on disk but NOT their Qdrant vectors; without this a deleted project would
    # still surface in RAG search. Delete the project's points (tenant 'icc',
    # source_file under projects/<slug>/) keyed on the slug PREFIX — the disk
    # files are already gone, so the path prefix is the only reliable key. Never
    # raises: a Qdrant failure must NOT undo the already-committed DB delete
    # (mirrors the KB / GitHub / UAT cleanups). rag_indexer is None when indexing
    # is disabled (e.g. tests) — skip cleanly in that case.
    if rag_indexer is not None:
        try:
            removed = rag_indexer.delete_project_documents(slug)
            logger.info("RAG cleanup removed %d points for deleted project %r", removed, slug)
        except Exception as exc:  # noqa: BLE001 — best-effort, must never undo the committed delete
            logger.warning("RAG cleanup failed for deleted project %r: %s", slug, exc)

    # Workspace cleanup — best-effort (CR-V2-027). Remove the on-disk project workspace so a deleted
    # project leaves no orphaned tree and the slug can be cleanly re-created (the per-project MEMORY.md
    # lives here and goes with it). Guarded: only an existing dir strictly UNDER PROJECTS_ROOT is removed,
    # never the root itself or a path outside it. A failure does not undo the committed DB delete.
    if source_path:
        from backend.services.claude_agent import PROJECTS_ROOT

        if _workspace_safe_to_remove(source_path, PROJECTS_ROOT):
            try:
                shutil.rmtree(source_path)
            except OSError as exc:
                logger.warning("Workspace cleanup failed for deleted project %r (%s): %s", slug, source_path, exc)
        else:
            logger.warning(
                "Workspace cleanup SKIPPED for deleted project %r — %r not a dir strictly under %s",
                slug,
                source_path,
                PROJECTS_ROOT,
            )

    # GitHub repo cleanup — opt-in; DEV-342: and the Manažér is told how it ended, not only the server's log.
    if repo_url:
        sentence, done = _github_outcome(db, repo_url, delete_github)
        (notes if done else left_behind).append(sentence)
    return ProjectDeleted(notes=notes, left_behind=left_behind)


def _github_outcome(db: Session, repo_url: str, delete_github: bool) -> tuple[str, bool]:
    """One sentence on the project's GitHub repository after the delete, and whether it went as the Manažér chose —
    gone, or kept on purpose; kept against his choice is left behind, with why."""
    if not delete_github:
        return f"Repozitár {repo_url} na GitHube ostal — jeho zmazanie nebolo zaškrtnuté.", True
    gh_timeout = float(system_setting_service.get_int(db, "github_api_timeout_seconds"))
    try:
        deleted = github_validation_service.delete_github_repo(repo_url, timeout=gh_timeout)
    except (ValueError, RuntimeError) as exc:
        logger.warning("GitHub repo delete failed for %r: %s", repo_url, exc)
        return (
            f"Repozitár {repo_url} na GitHube ostal — GitHub zmazanie odmietol (kľúč NEX Studio Visual na to nemá "
            "oprávnenie alebo repozitár nemá správny tvar). Zmaž ho na GitHube ručne."
        ), False
    except httpx.HTTPError as exc:
        logger.warning("GitHub API unreachable during delete of %r: %s", repo_url, exc)
        return f"Repozitár {repo_url} na GitHube ostal — GitHub nebol dostupný. Zmaž ho na GitHube ručne.", False
    return (
        f"Repozitár {repo_url} na GitHube je zmazaný."
        if deleted
        else f"Repozitár {repo_url} na GitHube už neexistoval."
    ), True


class _ReassignRequest(BaseModel):
    """Komu sa projekt zveruje (ICCINT-78)."""

    to_user_id: UUID
    note: str | None = None


class _HandoverResult(BaseModel):
    """Čo sa zverením stalo — vrátane toho, čo sa NEstalo (ICCINT-80).

    Zodpovednosť a upozornenia sú dva rôzne údaje. Keď nový manažér nemá zapísaný Telegram,
    zodpovednosť sa presunie a upozornenia zostanú starému — a kokpit to musí povedať nahlas,
    lebo ticho by tu znamenalo, že sa hlásenia stratia bez toho, aby si to niekto všimol.
    """

    project: ProjectRead
    notifications_follow_manager: bool
    notifications_blocked_reason: str | None = None


class _AssignmentRead(BaseModel):
    """Jeden riadok histórie presunov.

    Ľudia sa uvádzajú **menom a priezviskom**, nie prihlasovacím menom (ICCINT-81): manažér zveruje
    projekt človeku, nie účtu, a nemá si v hlave prekladať ``tibi`` na Tibora. Kde meno v konte nie je
    vyplnené, ostáva prihlasovacie meno — radšej ono než prázdno.
    """

    from_person: str | None
    to_person: str
    assigned_by_person: str
    note: str | None
    created_at: datetime


@router.post("/{project_id}/reassign", response_model=_HandoverResult)
def reassign_project(
    project_id: UUID,
    payload: _ReassignRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> _HandoverResult:
    """Zver projekt inému pracovníkovi — **jedine admin** (ICCINT-78).

    Pracovné kontá vidia len svoje projekty a túto možnosť nemajú vôbec. Nie je to úroveň práv navyše;
    je to jediné miesto, kde sa o vlastníctve rozhoduje. Director 08.09.2026: *„admin bude mať možnosť
    vidieť všetky a jediný bude mať možnosť presunúť projekt inému pracovníkovi.“*

    Presun je zároveň náhrada za zdieľané prihlasovacie údaje: keď je niekto neprítomný, projekt sa zverí
    zastupujúcemu, ktorý pracuje **pod sebou** — takže v zázname ostane pravda o tom, kto čo urobil (D-028).

    * **403** — volajúci nie je admin.
    * **404** — projekt alebo cieľový používateľ neexistuje.
    """
    if not authz.is_admin(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Presúvať projekty smie iba admin.",
        )
    try:
        handover = project_service.reassign(
            db,
            project_id,
            to_user_id=payload.to_user_id,
            assigned_by=current_user.id,
            note=payload.note,
        )
        db.commit()
    except ValueError as exc:
        db.rollback()
        raise http_error(exc) from exc
    project = handover.project
    db.refresh(project)

    # Druhá polovica presunu upozornení: zápis na disku, z ktorého číta hook samotného agenta
    # (ICCINT-80). Až PO commite a best-effort — zlyhanie zápisu nesmie zrušiť zverenie, ktoré
    # už v databáze platí. Rovnaký vzor ako upratanie priečinka pri mazaní projektu vyššie.
    if handover.notifications_follow_manager:
        new_owner = db.get(User, payload.to_user_id)
        chat_id = (new_owner.telegram_chat_id or "").strip() if new_owner else ""
        if chat_id:
            try:
                sync_notify_chat_id(project, chat_id)
            except OSError as exc:
                logger.warning("Notify recipient sync failed for %r: %s", project.slug, exc)

    return _HandoverResult(
        project=ProjectRead.model_validate(project),
        notifications_follow_manager=handover.notifications_follow_manager,
        notifications_blocked_reason=handover.notifications_blocked_reason,
    )


@router.get("/{project_id}/assignments", response_model=list[_AssignmentRead])
def read_project_assignments(
    project_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[_AssignmentRead]:
    """Komu projekt patril predtým. Bez toho sa nedá rozoznať trvalé odovzdanie od týždňovej výpožičky,
    kým bol niekto preč."""
    project = db.execute(select(Project).where(Project.id == project_id)).scalar_one_or_none()
    if project is None:
        raise http_error(NotFoundError(f"Projekt {project_id} neexistuje."))
    authz.authorize_project(current_user, project)

    names = {
        uid: person_label(first, last, username)
        for uid, first, last, username in db.execute(
            select(User.id, User.first_name, User.last_name, User.username)
        ).all()
    }
    return [
        _AssignmentRead(
            from_person=names.get(row.from_user_id) if row.from_user_id else None,
            to_person=names.get(row.to_user_id, "?"),
            assigned_by_person=names.get(row.assigned_by, "?"),
            note=row.note,
            created_at=row.created_at,
        )
        for row in project_service.assignment_history(db, project_id)
    ]


# ── Dedovo zadanie pre prácu, ktorá sa ešte nezačala (ICCINT-152) ─────────────
#
# Dedo návrh len POLOŽÍ (`POST /api/v1/dedo/projects/{id}/proposals`). Všetko, čo niečo zakladá alebo
# spúšťa, je tu — pod účtom Manažéra, s jeho prístupom k projektu. Je to tá istá deliaca čiara ako pri
# návrhu do bežiacej stavby: Dedo navrhuje, Manažér rozhoduje.


@router.get("/{project_id}/dedo-proposal", response_model=DedoProjectProposalRead | None)
def get_dedo_proposal(
    project_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_shu_or_above),
) -> DedoProjectProposalRead | None:
    """Zadanie od Deda, ktoré čaká na rozhodnutie — alebo ``null``, keď žiadne nie je.

    Prázdna odpoveď je správna odpoveď, nie chyba: väčšinu času Dedo nič nenavrhuje a stránka projektu
    sa má tváriť presne tak, ako sa tvárila doteraz. DEV-149: pri novej verzii nesie aj číslo, s ktorým
    verzia vznikne — Manažér ho vidí a môže zmeniť skôr, než klikne.
    """
    authz.assert_project_id_access(db, current_user, project_id)
    proposal = dedo_proposal_service.open_for_project(db, project_id)
    if proposal is None:
        return None
    return DedoProjectProposalRead.model_validate(proposal).model_copy(
        update={
            "version_number": dedo_proposal_service.founding_number(db, proposal),
            "unstarted_version_numbers": dedo_proposal_service.unstarted_numbers(db, proposal),
        }
    )


@router.post("/{project_id}/dedo-proposal/send", response_model=DedoProjectProposalSendResponse)
async def send_dedo_proposal(
    project_id: UUID,
    payload: DedoProjectProposalSendRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_shu_or_above),
) -> DedoProjectProposalSendResponse:
    """Manažér zadanie schválil — TU vzniká verzia, pod jeho účtom.

    ``fast_fix`` založí opravnú verziu a spustí ju presne tou cestou, akou ju spúšťa formulár *Rýchla
    oprava*; ``new_version`` založí verziu ako koncept so zadaním v popise a **nespustí nič**.

    ⚠️ Text sa berie z tela požiadavky, nie z návrhu: Manažér ho mohol upraviť a platí to, čo mal na
    obrazovke. A koná sa nad návrhom, ktorý MENUJE — nie nad „tým, čo je otvorené teraz" (409, keď ho
    Dedo medzitým nahradil).
    """
    project = authz.assert_project_id_access(db, current_user, project_id)
    try:
        proposal = dedo_proposal_service.for_decision(db, project_id, payload.proposal_id)
    except dedo_proposal_service.ProposalNotFound as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except dedo_proposal_service.ProposalError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    # DEV-175: a version is founded only over saved work; the brief stays open for after the Manažér saved it.
    refused = await run_blocking(unsaved_work.refusal, project.id, project.source_path, cap=unsaved_work.CHECK_CAP)
    if refused:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=refused)
    verb = proposal.proposed_action
    if verb == "fast_fix":
        # DEV-492: a fast fix is founded as a version and started from its tickets — never from a proposal's text.
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=dedo_message_service.FAST_FIX_IS_A_TICKET)
    # DEV-736: the brief's tickets are read before anything is founded — the Staviteľ gets each one's whole text, and a
    # ticket Plane cannot give stops the founding with its sentence instead of founding a version without it.
    try:
        texts = await run_blocking(
            dedo_proposal_service.brief_ticket_texts,
            plane_tickets.gateway,
            project.plane_module_id,
            project.name,
            list(proposal.tickets or []),
            cap=60,
        )
    except dedo_proposal_service.ProposalError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except BlockingWorkTimedOut as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Plane do minúty neodpovedal — tikety zadania sa nedali prečítať. Verzia sa nezaložila — Staviteľ by "
                "nedostal ich obsah. Zadanie ostáva, založenie môžeš zopakovať."
            ),
        ) from exc
    try:
        # DEV-149: the number the Manažér had on screen — Dedo's proposed one or the suggestion.
        number = payload.version_number or dedo_proposal_service.founding_number(db, proposal)
        # DEV-206: a version that has not started yet (a new project's 0.1.0) is filled, not founded next to.
        version = version_service.unstarted_version(db, project_id, number)
        if version is not None:
            version.description = payload.text
            db.flush()
        else:
            version = version_service.create(
                db,
                project_id,
                VersionCreate(version_number=number, name="Nová verzia", description=payload.text),
                current_user.id,
            )
        # ⚠️ Dva kroky, nie jeden. Popis je nadpisová poznámka; ZADANIE je to, čo číta fáza
        # Príprava (`customer-requirements.md`). 26.09.2026 pri prvom skutočnom použití vyšlo
        # najavo, že sa zapisoval len popis — verzia vznikla, v kokpite vyzerala správne a agent
        # by dostal prázdny brief. Presne tá jedna vec, kvôli ktorej ICCINT-152 vznikol.
        #
        # `replace_existing` zostáva vypnuté: keď v priečinku verzie už zákaznícka špecifikácia
        # je, Dedov návrh ju NESMIE prepísať (ICCINT-71 — takto sa raz stratilo 71 riadkov
        # ručnej práce a agent dostal 51 znakov namiesto 3 380).
        version_service.write_zadanie(db, version.id, payload.text)
    except version_service.ZadanieWouldBeOverwritten as exc:
        # ⚠️ ICCINT-71: v priečinku tej verzie UŽ leží zákaznícka špecifikácia. Raz sa takto stratilo
        # 71 riadkov ručnej práce a agent dostal 51 znakov namiesto 3 380. Dedov návrh nesmie byť tá
        # istá nehoda druhýkrát — nič sa nezapíše a Manažér sa dozvie, ČO tam je, nie že „to nejde".
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"V priečinku tej verzie už leží zadanie ({exc.rel_path}) a Dedov návrh by ho prepísal. "
                "Nič som nezapísal. Pozri sa, čo tam je, a rozhodni — verzia sa nezaložila."
            ),
        ) from exc
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    # DEV-623: the tickets the brief was written from go into the version — the database first, Plane after the commit.
    made, warnings = dedo_proposal_service.put_tickets_in(db, proposal, version, current_user, texts)
    moved = [(link.plane_issue_id, link.plane_identifier) for link in made]
    version_label = f"v{version.version_number}"
    dedo_proposal_service.mark_sent(db, proposal, user_id=current_user.id, version_id=version.id)
    version_id = version.id
    db.commit()
    logger.info("Manažér poslal Dedovo zadanie (%s) — vznikla verzia %s", verb, version_id)
    if moved:
        try:
            warnings += await run_blocking(
                dedo_proposal_service.follow_put_in,
                plane_tickets.gateway,
                moved,
                version=version_label,
                project=project.name,
                who=plane_tickets.person(current_user),
                cap=60,
            )
        except BlockingWorkTimedOut:
            warnings.append(
                f"Tikety sú vo verzii {version_label} zaradené; Plane do minúty neodpovedal, v Plane sa neposunuli."
            )
    return DedoProjectProposalSendResponse(version_id=version_id, warnings=warnings)


@router.post("/{project_id}/dedo-proposal/reject", status_code=status.HTTP_200_OK)
def reject_dedo_proposal(
    project_id: UUID,
    payload: DedoProjectProposalRejectRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_shu_or_above),
) -> dict[str, str]:
    """Manažér zadanie zamietol. Nevzniká z neho nič a Dedovi zmizne z ponuky."""
    authz.assert_project_id_access(db, current_user, project_id)
    try:
        proposal = dedo_proposal_service.for_decision(db, project_id, payload.proposal_id)
    except dedo_proposal_service.ProposalNotFound as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except dedo_proposal_service.ProposalError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    dedo_proposal_service.mark_rejected(db, proposal, user_id=current_user.id)
    db.commit()
    return {"status": "rejected"}
