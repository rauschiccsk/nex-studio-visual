"""Pydantic schemas for Project domain objects.

Mirrors :mod:`backend.db.models.projects.Project`.  Field names, max
lengths and default values match the SQLAlchemy model exactly so that
``ProjectRead.model_validate(project_orm_instance)`` round-trips cleanly.

Type, auth-mode and status values correspond to the ``ck_projects_type``,
``ck_projects_auth_mode`` and ``ck_projects_status`` CHECK constraints on the
``projects`` table (``standard | web``, ``password | token`` and
``active | archived | paused`` respectively).  The ORM columns are ``String``
types guarded by DB-level CHECKs rather than Python Enums, so ``Literal`` is the
narrowest faithful representation — consistent with the approach used in
:mod:`backend.schemas.guardian` and :mod:`backend.schemas.user`.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# Mirrors the CHECK constraint `type IN ('standard', 'web')` on the
# ``projects`` table — the project archetype (preset surface composition).
ProjectType = Literal["standard", "web"]

# Mirrors the CHECK constraint `auth_mode IN ('password', 'token')` on the
# ``projects`` table — the login flavour wired onto every surface.
ProjectAuthMode = Literal["password", "token"]

# Mirrors the CHECK constraint `status IN ('active', 'archived', 'paused')`
# on the ``projects`` table.
ProjectStatus = Literal["active", "archived", "paused"]

# Tri-state port verdict — mirrors ``backend.services.port_registry.PortState``.
# "unknown" exists because a boolean forced callers to collapse "the host could
# not be consulted" into one of the two answers, and it always collapsed into
# "available" — which is how a port another container was already publishing got
# handed out a second time.
PortAvailabilityState = Literal["free", "taken", "unknown"]


class PortBlockSuggestResponse(BaseModel):
    """Response for block-based port suggestion.

    A port block is a contiguous range of ``block_size`` ports starting
    at ``base`` — per DECISIONS.md D-020 the default block is 10 ports
    with ``+0 backend``, ``+1 frontend``, ``+2 db``, and ``+3..+9`` as
    per-project reserve. Consumers fill the first three slots in the
    new-project form; the reserve stays unallocated until the project
    needs cache / worker / admin-UI.
    """

    base: int = Field(description="Base port of the first free block in the ICC range.")
    block_size: int = Field(description="Number of consecutive ports reserved per project block.")
    warnings: list[str] = Field(
        default_factory=list,
        description="Configuration warnings gathered while resolving the block.",
    )


class PortConflictError(BaseModel):
    """Error detail returned when a requested port is already allocated."""

    detail: str = Field(description="Human-readable conflict description.")
    port: int = Field(description="The conflicting port number.")
    conflict_project: str | None = Field(
        default=None,
        description="Name of the project that occupies the port.",
    )


class GitHubRepoNotFoundError(BaseModel):
    """Error detail returned when the GitHub repository cannot be found."""

    detail: str = Field(description="Human-readable error message.")
    repo_url: str = Field(description="The repository URL that was not found.")


#: The scaffolder's own slug rule (``init.sh``: ``^[a-z][a-z0-9-]*[a-z0-9]$``), mirrored so the
#: cockpit refuses a name it would reject — before a GitHub repo exists to clean up.
_SLUG_RE = re.compile(r"^[a-z][a-z0-9-]*[a-z0-9]$")


#: DEV-37: what the new-project form starts with. Director 09.10.2026: „Chcem aby pri založení nového projektu
#: už tie voľby boli prednastavené." — CI and the full check on; branch protection off (GitHub refuses it on a
#: private repository below GitHub Pro); „Vývoj na zákazku" off. The FORM's starting point, served by
#: ``GET /projects/create-presets`` — the API defaults below (for a caller that omits a flag) stay opt-in.
NEW_PROJECT_PRESETS: dict[str, bool] = {
    "enable_cicd": True,
    "full_smoke": True,
    "enable_branch_protection": False,
    "custom_development_enabled": False,
}


class TemplateOption(BaseModel):
    """An app template the new-project form offers (DEV-253)."""

    id: str
    label: str
    description: str


class LanguageOption(BaseModel):
    """DEV-395 — a language an app on the template can speak, as the forms offer it."""

    code: str
    label: str


def _known_languages(value: Optional[list[str]]) -> Optional[list[str]]:
    from backend.services import app_languages

    if value is None:
        return value
    reason = app_languages.refusal(value)
    if reason:
        raise ValueError(reason)
    return value


class ChangelogEntry(BaseModel):
    """One ``## vX.Y.Z`` section of a kit's CHANGELOG — the prompt's „Čo prinesie“.

    DEV-1330: the section opens with three lines for the Manažér (``nexshared.manager_note``); ``body`` is the whole
    section, ``technical`` the text under the three lines — the whole section when they are missing."""

    version: str
    body: str
    #: „Pre Manažéra“ — what people using the app notice; ``None`` when the release does not say.
    manager: Optional[str] = None
    #: „Mení správanie“ — ``unknown`` when the release does not say.
    changes_behavior: Literal["yes", "no", "unknown"] = "unknown"
    #: „Aplikácia doplní“ — ``None`` for „nič“ and when the release does not say.
    app_adds: Optional[str] = None
    technical: str = ""


class AppAddition(BaseModel):
    """DEV-1330 — what the app itself adds after an upgrade, and the release that asks for it."""

    version: str
    text: str


class UpgradeSummary(BaseModel):
    """DEV-1330 — an upgrade as a whole: it changes the app's behaviour when any of its releases does, a release that
    does not say counting as one that does (``undescribed`` names them)."""

    changes_behavior: bool = False
    undescribed: list[str] = Field(default_factory=list)
    app_adds: list[AppAddition] = Field(default_factory=list)


class AppKitPart(BaseModel):
    """One side of nex-app-kit in a project — the frame (frontend lockfile) or the server (its pin)."""

    name: str
    label: str
    current: Optional[str] = None


class UpgradeBrief(BaseModel):
    """DEV-440: the Zadanie the cockpit writes for a version that only upgrades the frame's libraries; ``None``
    without an upgrade since the previous finished version."""

    text: Optional[str] = None


class AppKitStatus(BaseModel):
    """DEV-253: the nex-app-kit a project on an app template builds with vs the newest release."""

    current: Optional[str] = None
    latest: Optional[str] = None
    behind: int = 0
    up_to_date: bool = False
    changelog: list[ChangelogEntry] = Field(default_factory=list)
    summary: UpgradeSummary = Field(default_factory=UpgradeSummary)
    parts: list[AppKitPart] = Field(default_factory=list)
    #: DEV-395/DEV-399: the languages the project's kit can speak, and the release each language comes with.
    languages_known: list[str] = Field(default_factory=list)
    languages_from: dict[str, str] = Field(default_factory=dict)
    #: DEV-400: the release the project's files name but its git does not hold yet — an upgrade left unsaved.
    uncommitted: Optional[str] = None


class NexsharedFrontend(BaseModel):
    """One frontend's nex-shared — a Web project has two: Administrácia (``frontend/``) and Web (``web/``, DEV-161)."""

    directory: str
    label: str
    current: Optional[str] = None


class NexsharedStatus(BaseModel):
    """#3: the nex-shared an app builds with vs the latest published tag; ``current`` is the oldest of ``frontends``."""

    current: Optional[str] = None
    latest: Optional[str] = None
    behind: int = 0
    up_to_date: bool = False
    changelog: list[ChangelogEntry] = Field(default_factory=list)
    summary: UpgradeSummary = Field(default_factory=UpgradeSummary)
    frontends: list[NexsharedFrontend] = Field(default_factory=list)


class AppTemplateConversionOffer(BaseModel):
    """DEV-254: whether a project without a template can be put onto one now, and on which."""

    available: bool
    #: Why not, in a sentence for the Manažér — the form shows the offer greyed out with it.
    reason: Optional[str] = None
    templates: list[TemplateOption] = Field(default_factory=list)
    default_template: Optional[str] = None


class AppTemplateConversionRequest(BaseModel):
    template: str
    ai: bool = False


class AppTemplateConversionResult(BaseModel):
    template: str
    kit_version: str
    #: DEV-504 — frontend packages raised because nex-app-kit asks for newer ones („react-router-dom ^6.28.0 → ^7.1.0“).
    raised_packages: list[str] = []


class AppKitUpgradeRequest(BaseModel):
    target_version: str


class AppKitUpgradeResult(BaseModel):
    upgraded: bool
    target_version: str
    #: ``False`` when the files moved but the commit failed — the project then has unsaved changes.
    committed: bool


class ProjectCreatePresets(BaseModel):
    """The new-project form's starting options (DEV-37), and whether branch protection can be offered at all."""

    enable_cicd: bool
    full_smoke: bool
    enable_branch_protection: bool
    custom_development_enabled: bool
    #: ``False`` while GitHub refuses protection on a private repository (setting
    #: ``github_private_branch_protection``); the form then greys the option out and shows the note.
    branch_protection_available: bool
    branch_protection_note: Optional[str] = None
    #: DEV-160: ``False`` until the cockpit can build, preview, verify and deploy a Web project's second frontend;
    #: the form then greys „Web“ out and shows the note. The create route refuses ``type=web`` by the same rule.
    web_available: bool = False
    web_note: Optional[str] = None
    #: DEV-253: the app templates a project can be founded on, the one offered first.
    templates: list[TemplateOption] = Field(default_factory=list)
    default_template: Optional[str] = None
    #: DEV-395: the languages an app on a template can speak, and what a project speaks unless the Manažér chooses.
    languages: list[LanguageOption] = Field(default_factory=list)
    default_languages: list[str] = Field(default_factory=lambda: ["sk"])


class ProjectCreate(BaseModel):
    """Payload for creating a new project.

    ``id``, ``created_at`` and ``updated_at`` are server-generated and
    therefore excluded.  ``status`` and ``guardian_enabled`` default to
    the values set by the DB-level ``server_default`` so callers may
    omit them.  Nullable columns default to ``None``.
    """

    name: str = Field(
        ...,
        min_length=1,
        max_length=255,
        description="Human-readable project name, unique across the system.",
    )
    slug: str = Field(
        ...,
        min_length=1,
        max_length=100,
        description=(
            "URL-safe identifier, unique across the system. Kebab-case, mirroring the scaffolder's own "
            "rule (^[a-z][a-z0-9-]*[a-z0-9]$) so a name it would reject never reaches it."
        ),
    )

    type: ProjectType = Field(
        ...,
        description="Project archetype (surface composition): standard | web.",
    )
    auth_mode: ProjectAuthMode = Field(
        ...,
        description="Login flavour wired onto every surface: password | token. Required.",
    )
    description: str = Field(
        ...,
        description="Project description.",
    )
    status: ProjectStatus = Field(
        default="active",
        description="Lifecycle status: active | archived | paused.",
    )
    backend_port: Optional[int] = Field(
        default=None,
        description="Backend service port from the ICC Port Registry.",
    )
    frontend_port: Optional[int] = Field(
        default=None,
        description="Frontend service port from the ICC Port Registry.",
    )
    db_port: Optional[int] = Field(
        default=None,
        description="Database port from the ICC Port Registry.",
    )
    repo_url: Optional[str] = Field(
        default=None,
        max_length=255,
        description="Git repository URL, e.g. 'rauschiccsk/nex-horizont'.",
    )
    source_path: Optional[str] = Field(
        default=None,
        description="Filesystem path to the source checkout, e.g. '/opt/nex-horizont-src/'.",
    )
    kb_path: Optional[str] = Field(
        default=None,
        description="Filesystem path to the project knowledge base directory.",
    )
    #: INERT — settable at create and update, echoed back by ``ProjectRead``, and read by NO code: no
    #: screen renders it, no agent brief carries it, no gate consults it. There is no Guardian review in
    #: this product. It survives as a persisted column rather than being dropped, because removing a
    #: column is a migration with a blast radius the finding does not justify — but nothing should be
    #: built on it, and nothing should read it as a promise. (Closing audit, v4.0.80.)
    guardian_enabled: bool = Field(
        default=False,
        description="Whether Guardian review is enabled for this project.",
    )
    custom_development_enabled: bool = Field(
        default=False,
        description=(
            "Vývoj na zákazku — the only switch permitting deviation from the unified default design "
            "(firemné zásady §4). Set once at creation (like type / auth_mode). Default False."
        ),
    )
    #: DEV-253: the app template to found the project on (``backend.services.app_template.TEMPLATES``), or ``None``
    #: for a project without one. Set once at creation, like type and auth_mode.
    template: Optional[str] = Field(
        default=None,
        description="App template (nex-app-kit) the project is founded on, e.g. 'nsv-standard'; None = no template.",
    )
    #: DEV-253: the app runs AI agents — the template's manifest gets an agent role and Nastavenia the tab Agenti.
    ai: bool = Field(default=False, description="The app runs AI agents (only with a template).")
    #: DEV-737: the app has Sprievodca — chosen once, here, like AI; the template writes it, nothing changes it later.
    guide: bool = Field(default=True, description="The app has Sprievodca (only with a template; on by default).")
    languages: list[str] = Field(
        default_factory=lambda: ["sk"],
        description="DEV-395: the languages the app speaks, the main one first; more than Slovak needs a template.",
    )
    created_by: Optional[UUID] = Field(
        default=None,
        description="User who created the project. If omitted, resolved from the active session.",
    )
    owner_id: Optional[UUID] = Field(
        default=None,
        description=(
            "Notification owner (CR-NS-012). Their Telegram chat_id is written into the "
            "project .env. If omitted, defaults to the creator."
        ),
    )
    # F-004 flags — frontend Create Project form (default per spec §4):
    enable_cicd: bool = Field(
        default=False,
        description=(
            "F-004 K-005: copy github-actions-workflow.yml template + commit + push. "
            "Default False per spec §3.5 (opt-in)."
        ),
    )
    full_smoke: bool = Field(
        default=False,
        description=(
            "F-004 K-004: run full smoke test (build + up + health) instead of minimal "
            "(build only). Default False per spec §3.4."
        ),
    )
    enable_branch_protection: bool = Field(
        default=False,
        description=(
            "F-004 K-001-extension: configure GitHub branch protection (require PR, "
            "no force push). Default False per spec O-3 + Dedo approval."
        ),
    )

    @field_validator("template")
    @classmethod
    def _template_must_exist(cls, value: Optional[str]) -> Optional[str]:
        from backend.services.app_template import TEMPLATES

        if value is not None and value not in TEMPLATES:
            known = ", ".join(f"„{k}“" for k in TEMPLATES)
            raise ValueError(f"Šablóna aplikácie „{value}“ neexistuje — sú tieto: {known}.")
        return value

    @model_validator(mode="after")
    def _template_fits_the_project(self) -> "ProjectCreate":
        # DEV-523: the template has a web too — a Web project on it gets the administration and the web from it.
        if self.ai and self.template is None:
            raise ValueError("AI agentov v šablóne si vyber spolu so šablónou aplikácie.")
        from backend.services import app_languages

        reason = app_languages.needs_template_refusal(self.languages, self.template)
        if reason:
            raise ValueError(reason)
        return self

    @field_validator("languages")
    @classmethod
    def _languages_must_be_known(cls, value: list[str]) -> list[str]:
        return _known_languages(value)

    @field_validator("slug")
    @classmethod
    def _slug_must_match_the_scaffolder(cls, value: str) -> str:
        """Reject here what ``init.sh`` would reject later, in Slovak, before anything is created.

        The scaffolder enforces ``^[a-z][a-z0-9-]*[a-z0-9]$`` and exits 1 on anything else. This field
        accepted any string of 1..100 characters, so a name like ``Demo`` or ``my_project`` sailed
        through validation, the GitHub REPOSITORY WAS ALREADY CREATED, and the create then died in
        Stage 3 with a raw English regex — leaving a repo behind and no project. Same rule, stated at
        the only point where refusing it is free.
        """
        if not _SLUG_RE.match(value):
            raise ValueError(
                "Skratka projektu smie obsahovať len malé písmená bez diakritiky, číslice a spojovník. "
                "Musí sa začínať písmenom, končiť písmenom alebo číslicou a mať aspoň dva znaky "
                "(napríklad „nex-inbox“)."
            )
        return value


class ProjectUpdate(BaseModel):
    """Partial update for an existing project.

    ``id`` and ``created_at`` are immutable.  ``updated_at`` is managed
    by the ORM via ``onupdate=func.now()`` and must not be set by
    clients.  ``created_by`` is an audit column and must not be
    rewritten after the fact.  ``slug`` is auto-generated from ``name``;
    ``type`` and ``auth_mode`` are archetype/login presets fixed at
    creation, so all three are excluded.  All remaining fields are optional
    to support PATCH-style semantics.
    """

    name: Optional[str] = Field(
        default=None,
        min_length=1,
        max_length=255,
        description="Updated human-readable project name.",
    )
    description: Optional[str] = Field(
        default=None,
        description="Updated project description.",
    )
    status: Optional[ProjectStatus] = Field(
        default=None,
        description="Updated lifecycle status: active | archived | paused.",
    )
    backend_port: Optional[int] = Field(
        default=None,
        description="Updated backend service port.",
    )
    frontend_port: Optional[int] = Field(
        default=None,
        description="Updated frontend service port.",
    )
    db_port: Optional[int] = Field(
        default=None,
        description="Updated database port.",
    )
    repo_url: Optional[str] = Field(
        default=None,
        max_length=255,
        description="Updated Git repository URL.",
    )
    source_path: Optional[str] = Field(
        default=None,
        description="Updated source checkout path.",
    )
    kb_path: Optional[str] = Field(
        default=None,
        description="Updated knowledge base directory path.",
    )
    guardian_enabled: Optional[bool] = Field(
        default=None,
        description="Updated Guardian-enabled flag.",
    )
    languages: Optional[list[str]] = Field(
        default=None,
        description="DEV-395: the languages the app speaks, the main one first; applies from the next build turn.",
    )
    abbreviation: Optional[str] = Field(
        default=None, description="DEV-718: 2–5 capital letters or digits, unique among the projects (NIB, NMG…)."
    )
    color: Optional[str] = Field(default=None, description="DEV-718: a key of the project colours' palette.")

    @field_validator("languages")
    @classmethod
    def _languages_must_be_known(cls, value: Optional[list[str]]) -> Optional[list[str]]:
        return _known_languages(value)

    @field_validator("abbreviation")
    @classmethod
    def _abbreviation_shape(cls, value: Optional[str]) -> Optional[str]:
        from backend.services import project_brand

        if value is None:
            return None
        value = project_brand.normalised(value)
        if not project_brand.ABBREVIATION.match(value):
            raise ValueError(project_brand.BAD_ABBREVIATION)
        return value

    @field_validator("color")
    @classmethod
    def _colour_of_the_palette(cls, value: Optional[str]) -> Optional[str]:
        from backend.services import project_brand

        if value is not None and value not in project_brand.PALETTE:
            raise ValueError(project_brand.BAD_COLOUR)
        return value


class ProjectBrand(BaseModel):
    """DEV-718 — a project's abbreviation and colour, for every screen that names the project."""

    slug: str
    name: str
    abbreviation: Optional[str] = None
    color: Optional[str] = None


class ProjectDeleted(BaseModel):
    """DEV-342 — what deleting a project did beyond the project itself, in sentences for the Manažér: ``notes`` what was
    done (the ideas back in Nápady, the GitHub repository), ``left_behind`` what stayed and needs a hand."""

    notes: list[str] = Field(default_factory=list)
    left_behind: list[str] = Field(default_factory=list)


class ProjectRead(BaseModel):
    """Serialised representation of a project row.

    Mirrors every column on :class:`backend.db.models.projects.Project`.
    ``from_attributes=True`` enables construction directly from an ORM
    instance via ``ProjectRead.model_validate(obj)``.
    """

    model_config = ConfigDict(from_attributes=True)

    #: Slovak sentences naming the founding steps that did NOT finish (CI wiring, the runner, the smoke
    #: test, branch protection). Populated ONLY by ``POST /projects``; every other route leaves it empty,
    #: which is why it is not a column. The post-scaffold steps are best-effort by design and never abort
    #: a create — but the route used to discard their outcome entirely and answer 201, so the cockpit drew
    #: a finished project whose CI had never been wired and said nothing. Empty list = everything ran.
    setup_warnings: list[str] = Field(default_factory=list)
    #: ICCINT-51 / DEV-493: taken over by the cockpit rather than founded — its skipped steps are information.
    adopted: bool = False

    id: UUID
    name: str = Field(..., min_length=1, max_length=255)
    slug: str = Field(..., min_length=1, max_length=100)
    type: ProjectType
    auth_mode: ProjectAuthMode
    #: DEV-253: the app template the project was founded on; ``None`` = none.
    template: Optional[str] = None
    description: str
    status: ProjectStatus
    backend_port: Optional[int] = None
    frontend_port: Optional[int] = None
    db_port: Optional[int] = None
    #: DEV-160: the public web's port of a Web project (``None`` for any other).
    web_port: Optional[int] = None
    repo_url: Optional[str] = Field(default=None, max_length=255)
    source_path: Optional[str] = None
    kb_path: Optional[str] = None
    guardian_enabled: bool
    custom_development_enabled: bool
    #: DEV-395: the languages the app speaks, the main one first.
    languages: list[str] = Field(default_factory=lambda: ["sk"])
    #: DEV-718 — the project's abbreviation and colour (a key of the palette).
    abbreviation: Optional[str] = None
    color: Optional[str] = None
    created_by: UUID
    owner_id: Optional[UUID] = None
    created_at: datetime
    updated_at: datetime
    # Computed on the project-detail endpoint (GET /{id}); ``False`` on list / create / patch responses
    # (not computed there). Drives the FE guard that blocks deleting a PROD-deployed project (CR-V2-027):
    # a project graduates to PROD on its first successful prod deploy and can then only be archived.
    has_prod_deploy: bool = False


class ReferenceDocRead(BaseModel):
    """DEV-511 — one document from the internet the project's brief lists, as the last download left it."""

    path: str
    url: str
    description: str
    ok: bool
    said: Optional[str] = None
    size: Optional[int] = None
    fetched_at: Optional[str] = None


class ReferenceDocsRead(BaseModel):
    """DEV-511 — the documents from the internet in ``docs/reference/`` of the project: what came, what did not and
    why, and whether a download is going on now."""

    running: bool
    items: list[ReferenceDocRead]
