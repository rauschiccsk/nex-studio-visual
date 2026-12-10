"""Project domain models — projects."""

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import relationship

from backend.db.models.base import Base, TimestampMixin, UUIDMixin


class Project(Base, UUIDMixin, TimestampMixin):
    """Project managed in NEX Studio."""

    __tablename__ = "projects"

    name = Column(String(255), nullable=False)
    slug = Column(String(100), nullable=False)
    # Project archetype (CR-V2-005, replaces v1 ``category``). A ``type`` is a
    # preset SURFACE COMPOSITION / scaffold template (design §4.2):
    #   * ``standard`` → backend + a single app-frontend surface.
    #   * ``web``      → backend + an admin-frontend surface + a public-site
    #     surface (a managed/monitored site). The Web eshop/commerce add-on is
    #     DEFERRED (§7 Open #11) — no commerce code is scaffolded in v2.0.0.
    # Mobil is a deferred future archetype (§8 Open #1) — the enum ships only
    # ``standard``/``web``.
    type = Column(String(20), nullable=False)
    # Mandatory authentication mode (CR-V2-005). Picks the login flavour the
    # scaffolder wires onto the backend + each frontend surface:
    #   * ``password`` → username+password login (like NEX Studio).
    #   * ``token``    → token-launch (like NEX Inbox).
    auth_mode = Column(String(20), nullable=False)
    # DEV-253: the app template the project was founded on (nex-app-kit, e.g. ``nsv-standard``); NULL = none. The frame
    # of a project on a template — left panel, sign-in, Nastavenia, the standard server — comes from the template.
    template = Column(String(50), nullable=True)
    description = Column(Text, nullable=False)
    status = Column(String(20), nullable=False, server_default="active")
    backend_port = Column(Integer, nullable=True)
    frontend_port = Column(Integer, nullable=True)
    db_port = Column(Integer, nullable=True)
    # DEV-160: the port of the public web (``web/``) of a Web project — the second frontend. Set exactly when the type
    # is ``web`` (ck_projects_web_port); the frontends themselves are derived in backend.services.project_surfaces.
    web_port = Column(Integer, nullable=True)
    repo_url = Column(String(255), nullable=True)
    source_path = Column(Text, nullable=True)
    # ICCINT-51: projekt prevzatý (``--adopt``), nie založený kokpitom. Do DEV-47 podľa neho engine vynechával
    # obnovu chárt; odvtedy sa obnovujú aj tu — pri prevzatí sa pôvodné súbory projektu odložili ako
    # ``.pre-nex-studio`` a charty sú kokpitove (zmerané 10.10.2026: v každom projekte presná kópia šablóny).
    # Ostáva ako záznam, ako projekt vznikol.
    adopted = Column(Boolean, nullable=False, server_default="false")
    # ICCINT-88: čo sa pri zakladaní zámerne NEurobilo (CI, ochrana vetvy, skúšobné spustenie) alebo
    # sa nepodarilo. Vetu o tom kokpit zostavoval už predtým, ale žila len v odpovedi na založenie —
    # a dialóg po úspechu odchádza na stránku projektu, takže zanikla skôr, než ju stihol niekto
    # prečítať. Správa, ktorú nikto neprečíta, je to isté ako ticho, a práve tomu má brániť.
    #
    # Nie je to upozornenie na odkliknutie, ale ZÁZNAM o tom, ako projekt vznikol — platí, kým ho
    # niekto ručne nedorobí. Preto sa drží pri projekte a nie v protokole správ.
    setup_warnings = Column(JSONB, nullable=False, server_default="[]")
    kb_path = Column(Text, nullable=True)
    # UAT deploy mapping (F-009, CR-NS-098). Maps this project to its
    # ``/opt/uat/<uat_slug>`` deploy (e.g. ``nex-ledger`` → ``"ledger"``,
    # ``nex-inbox`` → ``"mager"``) so the Fast-Fix Lane can auto-redeploy UAT
    # via ``scripts/uat-deploy.py <uat_slug> --project <slug>``. NULL = no UAT
    # configured → the fast-fix auto-deploy is skipped gracefully.
    uat_slug = Column(String(100), nullable=True)
    # DEV-117: the module of this project's application in Plane's DEV register, by id — a renamed project keeps its
    # tickets. NULL until the cockpit first files a ticket for the project (found by name or created then).
    plane_module_id = Column(String(64), nullable=True)
    # Per-project Miera autonómie override (v2.0.0, CR-V2-008 / AUTON-6). The MIDDLE layer of
    # the dial resolution order (per-build → per-project → global): a non-NULL value here
    # overrides the global ``DEFAULT_SETTINGS['miera_autonomie']`` for every build of this
    # project; NULL (the default) inherits the global. One of the four presets
    # (plna | len_na_konci | pri_klucovych_bodoch | po_kazdej_faze) — validated by the
    # orchestrator resolver, not a DB CHECK (the value set evolves with the dial, kept in
    # one place in code; an unrecognised stored value degrades to the global default).
    miera_autonomie = Column(String(32), nullable=True)
    guardian_enabled = Column(Boolean, nullable=False, server_default="false")
    # STEP 6 (step6-hotovo-design.md, R9): "Vývoj na zákazku" — the ONLY switch that later permits a
    # project to deviate from the unified default design (firemné zásady §4). Set ONCE at creation (like
    # ``type`` / ``auth_mode`` — excluded from ProjectUpdate); an INERT stored datum in STEP 6 (no behaviour
    # binds to it yet — the deviation gate is a future scope). Clones the ``guardian_enabled`` Column shape.
    custom_development_enabled = Column(Boolean, nullable=False, server_default="false")
    # DEV-395: the languages the app speaks, the main one first (``backend.services.app_languages``) — anything but
    # Slovak alone needs the app template. Read at every build turn and Verifikácia, so a change applies from the next.
    languages = Column(JSONB, nullable=False, server_default='["sk"]')
    # DEV-718: the project's abbreviation (NIB, NMG…; unique, migration 180) and colour (a key of
    # project_brand.PALETTE), shown the same on every screen.
    abbreviation = Column(String(5), nullable=True)
    color = Column(String(16), nullable=True)
    created_by = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    # Notification owner (CR-NS-012). Receives agent Telegram notifications
    # for this project via their User.telegram_chat_id. Optional — defaults
    # to the creator at create time; ON DELETE SET NULL so removing the user
    # leaves the project intact (just unowned for notifications).
    owner_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    __table_args__ = (
        UniqueConstraint("name", name="uq_projects_name"),
        UniqueConstraint("slug", name="uq_projects_slug"),
        # DEV-718: an abbreviation is unique regardless of case; projects without one are not compared.
        Index(
            "ux_projects_abbreviation",
            text("upper(abbreviation)"),
            unique=True,
            postgresql_where=text("abbreviation IS NOT NULL"),
        ),
        CheckConstraint(
            "type IN ('standard', 'web')",
            name="ck_projects_type",
        ),
        CheckConstraint(
            "auth_mode IN ('password', 'token')",
            name="ck_projects_auth_mode",
        ),
        CheckConstraint(
            "status IN ('active', 'archived', 'paused')",
            name="ck_projects_status",
        ),
        # Per-project port uniqueness — no two port columns on the same
        # row may share a non-NULL value. Matches migration 030.
        CheckConstraint(
            """
                    (backend_port IS NULL OR frontend_port IS NULL OR backend_port <> frontend_port)
                AND (backend_port IS NULL OR db_port IS NULL OR backend_port <> db_port)
                AND (frontend_port IS NULL OR db_port IS NULL OR frontend_port <> db_port)
                AND (web_port IS NULL OR backend_port IS NULL OR web_port <> backend_port)
                AND (web_port IS NULL OR frontend_port IS NULL OR web_port <> frontend_port)
                AND (web_port IS NULL OR db_port IS NULL OR web_port <> db_port)
            """,
            name="ck_projects_ports_distinct",
        ),
        # DEV-160: a Web project has its web's port, any other has none.
        CheckConstraint("(type = 'web') = (web_port IS NOT NULL)", name="ck_projects_web_port"),
    )

    # Inverse side of Version.project (defined in backend/db/models/versions.py).
    # Deleting a Project cascades to its Versions via the FK ondelete='CASCADE'.
    versions = relationship(
        "Version",
        back_populates="project",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
