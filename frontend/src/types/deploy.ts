/**
 * TypeScript type definitions for the per-customer Deploy subsystem (v2.0.0).
 *
 * Mirrors `backend/schemas/deploy.py` — the deploy/accept audit-log plus the
 * version × customer matrix that drives the UAT / PROD tabs (CR-V2-027, design
 * §3.3/§3.4/§3.5).
 *
 * Secret handling (CLAUDE.md §4/§5, OQ-5): NO type here carries secret material.
 * Per-customer secrets live only in the backend credentials store; the deploy
 * surface never echoes a secret into a request or a response.
 */

import type { components } from "@/services/api/pipeline.generated";

/** UAT or PROD — the two per-customer deploy environments (design §3.3). */
export type DeployEnvironment = "uat" | "prod";

/** A deploy or an acceptance event in the audit-log. */
type DeployEventType = "deploy" | "accept";

/** Per-deploy outcome (an `accept` event is always `ok`). `unverified` — the new version was started, a check after
 * it failed (DEV-68). */
type DeployStatus = "ok" | "failed" | "unverified";

/** Serialised deploy/accept audit-log row (who / when / version / customer). */
export interface DeployEventRead {
  id: string;
  seq: number;
  customer_id: string;
  project_id: string;
  version_number: string;
  environment: DeployEnvironment;
  event_type: DeployEventType;
  status: DeployStatus;
  actor_id: string | null;
  /** Non-secret human-readable summary only. */
  detail: string | null;
  /** DEV-129: the deploy's warnings, apart from `detail` (an event from before the field carries `[]`). */
  warnings: string[];
  created_at: string;
  updated_at: string;
}

/** Outcome of a Nasadiť (deploy) action. */
export interface DeployResult {
  ok: boolean;
  event: DeployEventRead;
  /** The deployed instance URL (null when no FE route / on failure). */
  url: string | null;
  /** Set when a first-PROD deploy bumped the project version (e.g. "1.0.0"). */
  bumped_to: string | null;
  /** What the Manažér has to do, or what does not work (⚠). */
  warnings: string[];
  /** DEV-992 — what NEX Studio Visual did by itself, or left out on purpose while the installation runs (ℹ). */
  information: string[];
}

/** One customer's row in the version × customer matrix (design §3.3). */
/** DEV-164: one frontend's link of an installation, by the name the Manažér knows it. */
interface FrontendLink {
  label: string;
  url: string;
}

/** DEV-584/585 — what the customer lacks before a deploy in one environment (never a value). */
export interface DeployMissing {
  /** Required settings the Manažér enters — `customer_secret` ones are entered hidden. DEV-873: `switched_off` — missing
   *  because switched off in PROD; what the row takes becomes the PROD value. */
  settings: { key: string; kind: "customer" | "customer_secret"; label: string; switched_off?: boolean }[];
  /** The app founds its admin from the customer's „Inicializačné heslo administrátora“ and there is none. */
  admin_password: boolean;
  /** Apps of NEX Studio Visual the deployed one needs at the same customer in the same environment. */
  apps: { slug: string; name: string }[];
  /** What the Manažér reads of it. */
  said: string[];
}

export interface DeployMatrixRow {
  customer_id: string;
  customer_name: string;
  customer_slug: string;
  subdomain: string | null;
  /** DEV-584/585 — what the customer lacks before a deploy to UAT / PROD; the row asks for it. */
  uat_missing?: DeployMissing;
  prod_missing?: DeployMissing;
  /** Currently deployed UAT version (null = never deployed there). */
  uat_version: string | null;
  /** Currently deployed PROD version (null = never deployed there). */
  prod_version: string | null;
  /** DEV-274: the machine PROD is deployed to, as the screen names it (ANDROS, MAGER). */
  prod_machine?: string;
  /** True when the customer's NEWEST UAT deploy attempt failed — the cell shows the last-good version but the
   *  upgrade didn't land; surfaced so a failed deploy never reads as a green cell (audit #5). */
  uat_last_attempt_failed: boolean;
  /** True when the customer's NEWEST PROD deploy attempt failed — same honest flag as UAT (audit #5). */
  prod_last_attempt_failed: boolean;
  /** Kedy sa naposledy ÚSPEŠNE nasadilo na UAT (null = nikdy). ICCINT-117: zelené potvrdenie žilo iba
   *  v pamäti prehliadača, takže prvý F5 ho zmazal — stav, ktorý neprežije refresh, nie je stav. */
  uat_last_deploy_at: string | null;
  /** Čo to nasadenie ohlásilo, bez upozornení. Bez tajomstiev (§4). */
  uat_last_deploy_detail: string | null;
  /** DEV-129: upozornenia toho nasadenia, každé jednou vetou — jediné miesto, odkiaľ ich stránka číta. */
  uat_last_deploy_warnings: string[];
  /** DEV-992: vety toho nasadenia, ktoré sú len informácia — stránka ich kreslí s ℹ, oddelene od upozornení. */
  uat_last_deploy_information: string[];
  /** To isté pre PROD (null = nikdy tam nenasadené). */
  prod_last_deploy_at: string | null;
  /** To isté pre PROD. */
  prod_last_deploy_detail: string | null;
  /** To isté pre PROD. */
  prod_last_deploy_warnings: string[];
  /** To isté pre PROD. */
  prod_last_deploy_information: string[];
  /** DEV-644 — how long the newest successful UAT deploy took, said after its date and time; null before times were
   *  kept. */
  uat_last_deploy_seconds?: number | null;
  /** To isté pre PROD. */
  prod_last_deploy_seconds?: number | null;
  /**
   * Versions accepted-for-PROD for this customer — the ONLY versions whose PROD
   * Nasadiť is open (the never-bypassed acceptance gate, §3.5).
   */
  accepted_versions: string[];
  /** DEV-941: the version PROD ran before the current one (null before a second version) — the PROD page offers the
   *  changes tried at the deployment of the versions after it until their result is recorded. */
  prod_previous_version?: string | null;
  /** DEV-420: offered versions older than the one this UAT runs — only „Postaviť nanovo“, never preselected. */
  uat_older_versions?: string[];
  /** DEV-420: offered versions older than the one this PROD runs — never deployed there. */
  prod_older_versions?: string[];
  /** Link to the customer's live UAT instance (the UAT tab link, §3.5); null until a UAT deploy. */
  uat_url: string | null;
  /** Link to the customer's live PROD instance (the PROD tab link); null until a PROD deploy. */
  prod_url: string | null;
  /** DEV-728: a token app's customer's NEX Manager in UAT — where one signs in as another person; null otherwise. */
  manager_uat_url?: string | null;
  /** DEV-1068: why the customer's NEX Manager in UAT cannot open this app now and the click that puts it right; null when it does. */
  uat_launch_pairing?: string | null;
  /** DEV-164: a Web project's link for every frontend (Administrácia, Web); empty for one frontend. */
  uat_urls?: FrontendLink[];
  prod_urls?: FrontendLink[];
  /** DEV-247: the versions the customer's UAT carries that it has not accepted, oldest first — the UAT guide shows each. */
  uat_versions_to_test?: string[];
  /** DEV-1113: why a deploy to this UAT would cut off the run of Tester UAT going there now — the actions that restart
   *  the installation are greyed out with it; null when nothing would be cut off. */
  uat_tester_busy?: string | null;
  /** DEV-1130: why „Akceptovať“ of the version on this UAT waits — a card to try in UAT not „Vyskúšané“ yet, counted;
   *  the button is greyed with it and the acceptance route refuses by the same sentence. null when it may go. */
  acceptance_refusal?: string | null;
}

/**
 * WHY the Nasadiť button is closed (v4.0.54) — mirrors backend `DeployBlock`.
 *
 * `ok`               — a version is deployable, nothing to explain.
 * `drift`            — the version WAS finished, but the project's code moved past the point it was
 *                      checked at, so it auto-un-verified. Recoverable right here via "Over znova".
 * `reverify_running` — that re-verification is running now (the version leaves the finished state for the
 *                      whole run, so without this the screen would look identical to before the click).
 * `stale_signoff`    — later work outranked the sign-off; "Over znova" is NOT offered for this shape
 *                      anywhere (its handler rejects it) — route the manager to Riadiace centrum instead.
 * `none_finished`    — no version of this project was ever finished.
 * `ci_red`           — DEV-51: the version is finished, but the project's checks (CI) on the code that would be
 *                      deployed failed — also a run that started after the Verifikácia gate (the version tag's).
 * `ci_running`       — DEV-51: those checks are still running; the deploy unlocks when they pass.
 */
/**
 * Aliased from the GENERATED contract, never restated by hand: the backend declares the vocabulary as a
 * `Literal`, FastAPI emits it as an OpenAPI enum and `npm run codegen` carries it here. Adding a cause on
 * the backend therefore makes `DeployBlockNotice`'s switch fail type-check until it is handled — which is
 * the point (an unhandled cause used to render a confidently wrong explanation).
 * @internal — exported for its test (DEV-155).
 */
export type DeployBlockCause = components["schemas"]["DeployBlock"]["cause"];

export interface DeployBlock {
  cause: DeployBlockCause;
  /** The implicated version (the one a manager would deploy); null when no version is implicated. */
  version_number: string | null;
  /** The implicated version's id — what "Over znova" is posted against. */
  version_id: string | null;
  /**
   * True iff THIS user may post `overit_znovu` for this version right now. Backend-computed: the matrix is
   * readable more widely than the pipeline action is writable, and only `drift` has a handler that accepts
   * the action — never re-derive this in the frontend.
   */
  can_reverify: boolean;
  /** For `ci_red` / `ci_running`: which check, which run, what it said (DEV-51). */
  ci_detail?: string | null;
  /** For `ci_red` / `ci_running`: the link to that run on GitHub (DEV-51). */
  ci_url?: string | null;
  /**
   * For `ci_red` (DEV-57): the fix already begun — the newest version started after the blocked one and not
   * finished. The notice leads there instead of offering a second fix.
   */
  next_version_id?: string | null;
  next_version_number?: string | null;
  /** For `ci_red` (DEV-57): the action of Dedo's brief waiting on the project; null when none waits. */
  dedo_brief?: string | null;
}

/** The full version × customer matrix payload for a project's UAT/PROD tabs. */
export interface DeployMatrix {
  project_slug: string;
  /** Launch mode ('token' | 'password') — drives the UAT 'Spustiť' vs 'Otvoriť aplikáciu' (v4.0.30). */
  auth_mode: string;
  /** Deployable (verified / Hotovo) version_numbers — the Nasadiť options. */
  verified_versions: string[];
  /** Why Nasadiť is closed when `verified_versions` is empty (v4.0.54). */
  deployability: DeployBlock;
  /**
   * Whether this user may record a UAT acceptance at all (v4.0.55). Acceptance OPENS PROD, so it is
   * ri-only (D3) — deliberately narrower than the owner-or-ri UAT deploy. Backend-computed; used to
   * disable "Akceptovať" WITH a reason instead of letting it look live and then 403.
   */
  can_accept: boolean;
  /**
   * Whether this user may deploy to PROD. Same ri-only Director gate as acceptance, while UAT deploy is
   * open to the project owner — so the PROD "Nasadiť" needs its own flag rather than a page-level role
   * check, or it looks live to a Junior/Medior and then 403s on click.
   */
  can_deploy_prod: boolean;
  /** First deploy gate — owner-or-ri, applies to BOTH environments. */
  can_deploy: boolean;
  rows: DeployMatrixRow[];
}

/** Payload for the Nasadiť action (deploy a verified version to a customer). */
export interface DeployRequest {
  version_number: string;
  environment: DeployEnvironment;
  /**
   * Opt-in: re-provision from scratch (rotate secrets, fresh data). Default
   * false — a redeploy PRESERVES data + secrets + extra_hosts (§3.7).
   */
  force_fresh?: boolean;
}

/** Payload for the Akceptovať action (record a Manažér's UAT acceptance). */
export interface AcceptRequest {
  version_number: string;
}

/** DEV-90 — what to try in UAT for one version (generated from the backend contract, so it cannot drift). */
export type UatGuide = components["schemas"]["UatGuideRead"];
/** DEV-91 — what was tried in UAT for one customer and version. */
export type UatProgress = components["schemas"]["UatProgressRead"];
export type UatCheckWrite = components["schemas"]["UatCheckWrite"];
/** DEV-1331 — after Tester UAT: every card that did not pass in its group, with why and its one step. */
export type UatTriage = components["schemas"]["UatTriageRead"];
export type UatSortedCard = components["schemas"]["UatSortedCardRead"];
export type UatCardGroupWrite = components["schemas"]["UatCardGroupWrite"];
/** DEV-1331 — a card outside the app the Manažér marked „Vyskúša sa v PROD“. */
export type UatMove = components["schemas"]["UatMoveRead"];
export type UatProdMoveWrite = components["schemas"]["UatProdMoveWrite"];
/** DEV-980 — a run of Tester UAT over a version's cards at one customer, and the result of each card. */
export type SkusacRun = components["schemas"]["SkusacRunRead"];
/** DEV-1112 — the runs of Tester UAT going and waiting, for the indicator in the top bar. */
export type SkusacQueue = components["schemas"]["SkusacQueueRead"];
export type SkusacQueueRun = components["schemas"]["SkusacQueueRunRead"];
export type SkusacResult = components["schemas"]["SkusacResultRead"];
export type SkusacComeBack = components["schemas"]["SkusacComeBackRead"];
