import api from "../api";
import type { ProjectBrand } from "@/lib/projectBrand";
import type { PaginatedResponse, ProjectCreate, ProjectRead, ProjectUpdate } from "../../types";
import type { components } from "@/services/api/pipeline.generated";

export interface ListProjectsParams {
  skip?: number;
  limit?: number;
  status?: string;
  type?: string;
  [key: string]: string | number | boolean | null | undefined;
}

export function listProjectsApi(
  params: ListProjectsParams = {},
): Promise<PaginatedResponse<ProjectRead>> {
  return api.get<PaginatedResponse<ProjectRead>>("/projects", { params });
}

export function createProjectApi(data: ProjectCreate): Promise<ProjectRead> {
  return api.post<ProjectRead>("/projects", data);
}

/** DEV-164: what switching the project to Web would give it — its frontends and the web's port — or why it cannot. */
export type WebSwitch = components["schemas"]["WebSwitchRead"];

export function getWebSwitchApi(projectId: string): Promise<WebSwitch> {
  return api.get<WebSwitch>(`/projects/${projectId}/web-switch`);
}

/** Add the web frontend (DEV-522: the admin account, before the first PROD deploy, with a reason that is kept): the
 *  workspace gets the public web (web/), its CI and checks. */
export function switchToWebApi(projectId: string, reason: string): Promise<WebSwitch> {
  return api.post<WebSwitch>(`/projects/${projectId}/web-switch`, { reason });
}

export function getProjectApi(projectId: string): Promise<ProjectRead> {
  return api.get<ProjectRead>(`/projects/${projectId}`);
}

/**
 * Patch a project's mutable fields (ICCINT-7).
 *
 * The backend has always accepted this; the cockpit never called it, so a value typed
 * at creation could not be corrected afterwards without going into the database — which
 * is what had to be done on 21.08.2026 when a project was recorded on another system's
 * reserved port block.
 *
 * Ports are validated exactly as on create (range, reserved blocks, other projects, what
 * Docker holds) and a change moves the block in the KB port registry. If that registry
 * write fails, the response carries ``setup_warnings`` — show them; the project is saved
 * either way, but an unrecorded block is how the next project gets handed this one.
 */
export function updateProjectApi(projectId: string, data: ProjectUpdate): Promise<ProjectRead> {
  return api.patch<ProjectRead>(`/projects/${projectId}`, data);
}

/** DEV-718 — the abbreviation and colour of every project the person sees. */
export function getProjectBrandsApi(): Promise<ProjectBrand[]> {
  return api.get<ProjectBrand[]>("/projects/brands");
}

/** DEV-703 — whether the project is archived, and why it cannot be archived now (null when it can). */
export interface ProjectArchiveState {
  archived: boolean;
  refusal: string | null;
}

export function getProjectArchiveApi(projectId: string): Promise<ProjectArchiveState> {
  return api.get<ProjectArchiveState>(`/projects/${projectId}/archive`);
}

export function archiveProjectApi(projectId: string): Promise<ProjectArchiveState> {
  return api.post<ProjectArchiveState>(`/projects/${projectId}/archive`, {});
}

export function restoreProjectApi(projectId: string): Promise<ProjectArchiveState> {
  return api.post<ProjectArchiveState>(`/projects/${projectId}/restore`, {});
}

/** One changelog section shown as "Čo prinesie" in the nex-shared upgrade prompt. */
interface NexsharedChangelogEntry {
  version: string;
  body: string;
}

/** One frontend's nex-shared — a Web project has two: Administrácia (frontend/) and Web (web/) (DEV-161). */
interface NexsharedFrontend {
  directory: string;
  label: string;
  current: string | null;
}

/** nex-shared upgrade status for the auto-notify prompt (#3). `current` is the oldest of `frontends`. */
export interface NexsharedStatus {
  current: string | null;
  latest: string | null;
  behind: number;
  up_to_date: boolean;
  changelog: NexsharedChangelogEntry[];
  frontends: NexsharedFrontend[];
}

/** The app's pinned nex-shared vs the latest published tag + the changelog delta. */
export function getNexsharedStatusApi(projectId: string): Promise<NexsharedStatus> {
  return api.get<NexsharedStatus>(`/projects/${projectId}/nexshared-status`);
}

/** Opt-in bump: rewrite the nex-shared pin of every frontend of the app to `targetVersion` + commit it. */
export function upgradeNexsharedApi(
  projectId: string,
  targetVersion: string,
): Promise<{ upgraded: boolean; target_version: string; committed: boolean }> {
  return api.post(`/projects/${projectId}/nexshared-upgrade`, {
    target_version: targetVersion,
  });
}

/** DEV-254: may a project built without a template be put onto one now — and if not, why. */
export type AppTemplateConversionOffer = components["schemas"]["AppTemplateConversionOffer"];

export function getAppTemplateConversionApi(projectId: string): Promise<AppTemplateConversionOffer> {
  return api.get<AppTemplateConversionOffer>(`/projects/${projectId}/app-template-conversion`);
}

/** DEV-254: put the project onto the template — the cockpit adds the manifest and nex-app-kit in one commit. */
export function convertToAppTemplateApi(
  projectId: string,
  template: string,
  ai: boolean,
): Promise<components["schemas"]["AppTemplateConversionResult"]> {
  return api.post(`/projects/${projectId}/app-template-conversion`, { template, ai });
}

/** DEV-253: the nex-app-kit a project on an app template builds with (frame and server) vs the newest release. */
export type AppKitStatus = components["schemas"]["AppKitStatus"];

export function getAppKitStatusApi(projectId: string): Promise<AppKitStatus> {
  return api.get<AppKitStatus>(`/projects/${projectId}/app-kit-status`);
}

/** DEV-253: move the project's nex-app-kit — the frame and the server together — to `targetVersion`, one commit. */
export function upgradeAppKitApi(
  projectId: string,
  targetVersion: string,
): Promise<components["schemas"]["AppKitUpgradeResult"]> {
  return api.post(`/projects/${projectId}/app-kit-upgrade`, { target_version: targetVersion });
}

/** DEV-400: save in the project's git an upgrade of nex-app-kit its files already carry (its commit had failed). */
export function commitAppKitApi(projectId: string): Promise<components["schemas"]["AppKitUpgradeResult"]> {
  return api.post(`/projects/${projectId}/app-kit-commit`, {});
}

/** DEV-511: the documents from the internet the cockpit downloaded into the project's docs/reference/. */
export type ReferenceDocs = components["schemas"]["ReferenceDocsRead"];

export function getReferenceDocsApi(projectId: string): Promise<ReferenceDocs> {
  return api.get<ReferenceDocs>(`/projects/${projectId}/references`);
}

/** DEV-511: „Stiahnuť znova“ — download again what did not come; what came stays. */
export function retryReferenceDocsApi(projectId: string): Promise<ReferenceDocs> {
  return api.post<ReferenceDocs>(`/projects/${projectId}/references/retry`, {});
}

/** One uncommitted entry in the project's working tree (git status --porcelain). */
interface GitStatusFile {
  code: string;
  path: string;
}

/** Working-tree preflight (v4.0.25): is the project clean enough to found a version? */
export interface GitStatus {
  clean: boolean;
  dirty_count: number;
  files: GitStatusFile[];
  truncated: boolean;
}

/** Read the project's working-tree cleanliness — the dirty-tree guard gate. */
export function getGitStatusApi(projectId: string): Promise<GitStatus> {
  return api.get<GitStatus>(`/projects/${projectId}/git-status`);
}

/** "Uložiť ich" — commit ALL pending changes so the tree is clean (preserves work). */
export function commitGitApi(
  projectId: string,
  message?: string,
): Promise<{ ok: boolean; note?: string; error?: string }> {
  return api.post(`/projects/${projectId}/git-commit`, { message: message ?? null });
}

/** "Zahodiť" — discard ALL pending changes (destructive; FE gates behind a confirm). */
export function discardGitApi(projectId: string): Promise<{ ok: boolean }> {
  return api.post(`/projects/${projectId}/git-discard`, {});
}

/**
 * Hard-delete a project (CR-V2-027). Admin-only (role `ri`) and rejected with 409 once the project
 * has had a PROD deploy — both enforced by the backend. When `deleteGithub` is true the backing
 * GitHub repository is removed too; otherwise it is left in place.
 */
export function deleteProjectApi(projectId: string, deleteGithub: boolean): Promise<ProjectDeleted> {
  return api.delete<ProjectDeleted>(`/projects/${projectId}?delete_github=${deleteGithub}`);
}

/**
 * DEV-342 — what the delete did beyond the project itself, in sentences for the Manažér: `notes` what was done (the
 * ideas back in Nápady, the GitHub repository), `left_behind` what stayed and needs a hand.
 */
export interface ProjectDeleted {
  notes: string[];
  left_behind: string[];
}

export interface PortBlockSuggestion {
  base: number;
  block_size: number;
  /**
   * Slovak sentences the backend wrote FOR THE MANAGER — e.g. that no reserved port ranges are
   * configured, so the suggestion could not be checked against them. The route has always sent them;
   * this type omitted the field, so they were dropped at the seam and the form offered a port with a
   * caveat nobody ever saw.
   */
  warnings?: string[];
}

/**
 * Ask the backend for the first free 10-port block in the ICC port
 * registry (DECISIONS.md D-020). The new-project form consumes this
 * to auto-fill the three port inputs from a single contiguous block.
 */
export function suggestPortBlockApi(): Promise<PortBlockSuggestion> {
  return api.get<PortBlockSuggestion>("/projects/ports/suggest-block");
}

/**
 * DEV-37: what the new-project form starts with — the backend's ProjectCreatePresets itself (DEV-160: a hand-kept copy
 * here missed every field the backend added, the first being whether „Web“ may be offered).
 */
export type ProjectCreatePresets = components["schemas"]["ProjectCreatePresets"];

/** The new-project form's preset options (DEV-37) — the backend is the one place they are decided. */
export function getProjectCreatePresetsApi(): Promise<ProjectCreatePresets> {
  return api.get<ProjectCreatePresets>("/projects/create-presets");
}

/**
 * Jeden riadok histórie presunov projektu (ICCINT-78).
 *
 * Ľudia prichádzajú zo servera už ako **Meno Priezvisko** (ICCINT-81) — nie prihlasovacie meno.
 * Skladá to backend, aby sa v histórii a v ponuke nečítal ten istý človek dvakrát inak.
 */
export interface ProjectAssignmentRead {
  from_person: string | null;
  to_person: string;
  assigned_by_person: string;
  note: string | null;
  created_at: string;
}

/**
 * Čo sa zverením stalo — vrátane toho, čo sa NEstalo (ICCINT-80).
 *
 * Zodpovednosť a upozornenia sú dva rôzne údaje. Keď nový manažér nemá zapísaný Telegram,
 * zodpovednosť sa presunie a upozornenia zostanú starému. Obrazovka to musí povedať nahlas —
 * ticho by tu znamenalo, že hlásenia chodia nesprávnemu človeku a nikto o tom nevie.
 */
export interface HandoverResult {
  project: ProjectRead;
  notifications_follow_manager: boolean;
  notifications_blocked_reason: string | null;
}

/**
 * Zver projekt inému pracovníkovi — jedine admin (ICCINT-78).
 *
 * Nie je to pohodlie: nahrádza zdieľané prihlasovacie údaje. Keď je niekto neprítomný, projekt sa zverí
 * zastupujúcemu, ktorý pracuje POD SEBOU — takže v zázname ostane pravda o tom, kto čo urobil (D-028).
 * Bežné konto dostane 403; kontrolu robí backend, obrazovka tú možnosť ani nezobrazí.
 */
export function reassignProjectApi(
  projectId: string,
  toUserId: string,
  note?: string,
): Promise<HandoverResult> {
  return api.post<HandoverResult>(`/projects/${projectId}/reassign`, {
    to_user_id: toUserId,
    note: note || null,
  });
}

/** Priečinok na disku, ktorý ešte nie je projektom v kokpite (ICCINT-85). */
export interface AdoptableCandidate {
  slug: string;
  source_path: string;
  name: string | null;
}

/**
 * Čo sa o projekte dalo prečítať z disku — a na čo sa treba opýtať (ICCINT-85).
 *
 * `unresolved` nie je zoznam chýb; sú to otázky, na ktoré disk odpoveď nemá. `notes` hovorí, odkiaľ
 * sa čo vzalo — prevzatie je zápis do evidencie, ktorý má sedieť s realitou, takže to musí byť vidieť
 * PRED potvrdením, nie sa to dozvedieť potom.
 */
export interface AdoptionPreview {
  slug: string;
  source_path: string;
  name: string | null;
  description: string | null;
  repo_url: string | null;
  /** Porty, ktoré sa pri prevzatí ZAPÍŠU — pridelený blok podľa štandardu D-020 (ICCINT-120). */
  backend_port: number | null;
  frontend_port: number | null;
  db_port: number | null;
  /**
   * Čo projekt používa DNES — informatívne. Prevzatie prideľuje podľa štandardu, nepreberá staré
   * čísla: tie polia nie sú záznam o tom, na čom aplikácia počúva, ale položky v evidencii pridelených
   * portov. Bežiacej aplikácie sa to nedotkne. Zahodený údaj sa ale nesmie zahodiť potichu.
   */
  found_backend_port: number | null;
  found_frontend_port: number | null;
  found_db_port: number | null;
  /**
   * ICCINT-89: posledná verzia, ktorú o sebe projekt hovorí (z `docs/specs/versions/`).
   *
   * Prevzatému projektu sa žiadna verzia nezakladá — vymyslená „0.1.0“ by prepisovala priečinok,
   * ktorý v projekte často UŽ JE a má vlastný obsah. Manažér preto musí pred prevzatím vidieť, na čo
   * nadväzuje, a prvú verziu si založí sám.
   */
  latest_version: string | null;
  unresolved: string[];
  notes: string[];
}

/** Priečinky, ktoré na disku sú, ale kokpit ich nepozná. */
export function listAdoptableApi(): Promise<AdoptableCandidate[]> {
  return api.get<AdoptableCandidate[]>("/projects/adoptable");
}

/** Prečítaj z disku všetko, čo sa o projekte prečítať dá. Nič nezakladá — je to prehliadka. */
export function previewAdoptionApi(slug: string): Promise<AdoptionPreview> {
  return api.get<AdoptionPreview>(`/projects/adoptable/${slug}`);
}

/** Komu projekt patril predtým — bez toho sa nedá rozoznať trvalé odovzdanie od týždňovej výpožičky. */
export function projectAssignmentsApi(projectId: string): Promise<ProjectAssignmentRead[]> {
  return api.get<ProjectAssignmentRead[]>(`/projects/${projectId}/assignments`);
}

// ── Dedovo zadanie pre prácu, ktorá sa ešte nezačala (ICCINT-152) ─────────────
//
// Dedo návrh len položí; všetko, čo niečo zakladá, sa deje až kliknutím Manažéra — pod jeho účtom.

export interface DedoProjectProposal {
  id: string;
  project_id: string;
  content: string;
  /** `new_version` founds a draft and starts nothing; `fast_fix` only on a brief from before DEV-492 (not sendable). */
  proposed_action: string;
  status: string;
  created_at: string;
  /** DEV-149 — the number Dedo proposed for a new version, if he did. */
  proposed_version_number: string | null;
  /** DEV-149 — the number the new version is founded with unless the Manažér changes it; `null` for a fast fix. */
  version_number: string | null;
  /** DEV-206 — versions that have not started yet; sent with one of these numbers, the brief fills that version. */
  unstarted_version_numbers: string[];
  /** DEV-623 — the DEV tickets the brief was written from; the version founded from it solves them. */
  tickets: DedoBriefTicket[];
}

/** DEV-623 — a ticket of Dedo's brief. */
interface DedoBriefTicket {
  identifier: string;
  title: string;
  url: string | null;
}

export interface DedoProjectProposalSent {
  version_id: string;
  /** DEV-623 — a ticket of the brief that did not go into the version, or that Plane did not move. */
  warnings: string[];
}

/** Zadanie, ktoré čaká na rozhodnutie — `null`, keď žiadne nie je. */
export function getProjectDedoProposalApi(projectId: string): Promise<DedoProjectProposal | null> {
  return api.get<DedoProjectProposal | null>(`/projects/${projectId}/dedo-proposal`);
}

/**
 * Manažér zadanie schválil. `text` je to, čo má na obrazovke — aj s jeho úpravami.
 *
 * `proposalId` cestuje s klikom zámerne: server koná nad návrhom, ktorý mal pred očami, nie nad „tým,
 * čo je otvorené teraz". Keby Dedo medzitým napísal novší, server odmietne (409) namiesto zámeny.
 */
export function sendProjectDedoProposalApi(
  projectId: string,
  proposalId: string,
  text: string,
  versionNumber: string | null = null,
): Promise<DedoProjectProposalSent> {
  // DEV-149: a new version is founded with the number he had on screen.
  return api.post<DedoProjectProposalSent>(`/projects/${projectId}/dedo-proposal/send`, {
    proposal_id: proposalId,
    text,
    ...(versionNumber ? { version_number: versionNumber } : {}),
  });
}

/** Manažér zadanie zamietol. Nevzniká z neho nič. */
export function rejectProjectDedoProposalApi(projectId: string, proposalId: string): Promise<{ status: string }> {
  return api.post<{ status: string }>(`/projects/${projectId}/dedo-proposal/reject`, {
    proposal_id: proposalId,
  });
}

/** DEV-440: the Zadanie the cockpit writes for a new version that only carries the libraries upgraded since the
 *  previous finished version — `text` is null without an upgrade. */
export function getUpgradeBriefApi(projectId: string, versionNumber: string): Promise<{ text?: string | null }> {
  return api.get(`/projects/${projectId}/upgrade-brief?version_number=${encodeURIComponent(versionNumber)}`);
}
