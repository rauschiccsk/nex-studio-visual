/**
 * TypeScript type definitions for the ``Project`` domain object.
 *
 * Mirrors ``backend.schemas.project`` — field names, max lengths and
 * nullability match the Pydantic schemas exactly.
 */

/**
 * Mirrors ``type IN ('standard', 'web')`` on the ``projects`` table
 * (CR-V2-005) — the project archetype, a preset surface composition
 * that replaces the retired v1 single/multi-module ``category``.
 */
export type ProjectType = "standard" | "web";

/**
 * Mirrors ``auth_mode IN ('password', 'token')`` on the ``projects``
 * table (CR-V2-005) — the login flavour wired onto every surface
 * (password-login like Studio / token-launch like Inbox). MANDATORY at
 * project creation; it shapes the BE login + FE login flow.
 */
export type ProjectAuthMode = "password" | "token";

/**
 * Mirrors ``status IN ('active', 'archived', 'paused')`` on the
 * ``projects`` table.
 */
type ProjectStatus = "active" | "archived" | "paused";

/** Payload for creating a new project (``POST /api/v1/projects``). */
export interface ProjectCreate {
  /** Human-readable project name — unique across the system. */
  name: string;
  /** URL-safe identifier — unique across the system. */
  slug: string;
  /** Project archetype (surface composition): ``standard`` | ``web``. */
  type: ProjectType;
  /** Login flavour wired onto every surface: ``password`` | ``token``. Required. */
  auth_mode: ProjectAuthMode;
  /** Project description. */
  description: string;
  /** Lifecycle status; server default ``active``. */
  status?: ProjectStatus;
  backend_port?: number | null;
  frontend_port?: number | null;
  db_port?: number | null;
  /** Git repository URL. Max 255 chars. */
  repo_url?: string | null;
  source_path?: string | null;
  kb_path?: string | null;
  /** Whether Guardian review is enabled for this project. */
  guardian_enabled?: boolean;
  /** User who created the project. */
  created_by: string;
  /** Notification owner (CR-NS-012). Their Telegram chat_id receives agent
   *  notifications. Optional — defaults to the creator server-side. */
  owner_id?: string | null;
  // F-004 setup flags
  /** F-004 K-005: copy github-actions-workflow.yml + commit + push. Default false. */
  enable_cicd?: boolean;
  /** F-004 K-004: full smoke (build + up + health) instead of minimal (build only). Default false. */
  full_smoke?: boolean;
  /** F-004 O-3: GitHub branch protection (require PR, no force push). Default false. */
  enable_branch_protection?: boolean;
  /** STEP 6 (R9): "Vývoj na zákazku" — the only switch that later permits deviating from the unified
   *  company design. Set at creation only (like ``type``/``auth_mode``), never in ProjectUpdate. Default false. */
  custom_development_enabled?: boolean;
  /** DEV-253: the app template (nex-app-kit) the project is founded on, e.g. ``nsv-standard``; ``null`` = none.
   *  Only for a ``standard`` project. */
  template?: string | null;
  /** DEV-253: the app runs AI agents (Nastavenia → Agenti); only together with a template. Default false. */
  ai?: boolean;
  /** DEV-395: the languages the app speaks, the main one first; more than Slovak only with a template. */
  languages?: string[];
  /** DEV-737: the app has Sprievodca — chosen once, at creation, like ``ai``; only with a template. Default true. */
  guide?: boolean;
}

/**
 * Partial update for an existing project.
 *
 * ``slug`` is auto-generated from ``name``; ``type`` and ``auth_mode``
 * are archetype/login presets fixed at creation — all three are excluded.
 * ``created_by`` is an audit column and must not be rewritten.
 */
export interface ProjectUpdate {
  name?: string;
  description?: string;
  status?: ProjectStatus;
  backend_port?: number | null;
  frontend_port?: number | null;
  db_port?: number | null;
  repo_url?: string | null;
  source_path?: string | null;
  kb_path?: string | null;
  /** DEV-718 — 2–5 capital letters or digits, unique among the projects. */
  abbreviation?: string;
  /** DEV-718 — a key of the project colours (lib/projectBrand.ts). */
  color?: string;
  guardian_enabled?: boolean;
  /** DEV-395: the languages the app speaks, the main one first; applies from the next build turn. */
  languages?: string[];
}

/** Serialised representation of a project row. */
export interface ProjectRead {
  id: string;
  name: string;
  slug: string;
  type: ProjectType;
  auth_mode: ProjectAuthMode;
  description: string;
  status: ProjectStatus;
  /** DEV-718 — the project's abbreviation and colour (a key of lib/projectBrand.ts). */
  abbreviation?: string | null;
  color?: string | null;
  backend_port: number | null;
  frontend_port: number | null;
  db_port: number | null;
  repo_url: string | null;
  source_path: string | null;
  kb_path: string | null;
  guardian_enabled: boolean;
  /**
   * Founding steps that did NOT finish — CI wiring, the CI runner, the smoke test, branch protection.
   * Populated only by `POST /projects`; empty everywhere else. These steps are best-effort by design and
   * never block a create, but the route used to discard their outcome and answer 201, so the cockpit drew
   * a finished project whose CI had never been wired.
   */
  setup_warnings: string[];
  /** DEV-493: taken over by the cockpit rather than founded — what the takeover skipped is information, not a warning. */
  adopted?: boolean;
  /** STEP 6 (R9): "Vývoj na zákazku" — permits deviating from the unified company design. Fixed at creation. */
  custom_development_enabled: boolean;
  /** DEV-253: the app template (nex-app-kit) the project was founded on; ``null`` = none. */
  template?: string | null;
  /** DEV-395: the languages the app speaks, the main one first. */
  languages?: string[];
  created_by: string;
  /** Notification owner (CR-NS-012), nullable. */
  owner_id: string | null;
  /** ISO-8601 timestamp. */
  created_at: string;
  /** ISO-8601 timestamp. */
  updated_at: string;
  /**
   * True iff the project has ever had a successful PROD deploy (CR-V2-027). Computed only on the
   * detail endpoint (GET /projects/{id}); `false` on list responses. Gates the delete control:
   * a PROD-graduated project can only be archived, never hard-deleted.
   */
  has_prod_deploy: boolean;
}
