import api, { downloadFile } from "../api";
import type {
  AcceptRequest,
  DeployEventRead,
  DeployMatrix,
  DeployRequest,
  DeployResult,
  UatCardGroupWrite,
  UatCheckWrite,
  UatGuide,
  UatProdMoveWrite,
  UatProgress,
} from "../../types/deploy";

/**
 * API client for the per-customer Deploy subsystem (v2.0.0, CR-V2-026/027).
 *
 * Maps to `backend.api.routes.deploy`:
 *   - GET  /projects/{slug}/deploy-matrix        → getDeployMatrix
 *   - GET  /projects/{slug}/uat-guide            → getUatGuide (DEV-90)
 *   - GET/PUT /customers/{customerId}/uat-checks → getUatChecks / setUatCheck (DEV-91)
 *   - GET  /projects/{slug}/deploy-events        → listProjectDeployEvents
 *   - GET  /customers/{customerId}/deploy-events → listCustomerDeployEvents
 *   - POST /customers/{customerId}/deploy        → deployCustomer (Nasadiť)
 *   - POST /customers/{customerId}/accept        → acceptCustomerUat (Akceptovať)
 *
 * Secret handling (CLAUDE.md §4/§5, OQ-5): no call here sends or receives secret
 * material; per-customer secrets live only in the backend credentials store.
 */

/** The version × customer matrix feeding the UAT / PROD tabs (design §3.3). */
export function getDeployMatrix(slug: string): Promise<DeployMatrix> {
  return api.get<DeployMatrix>(`/projects/${slug}/deploy-matrix`);
}

/** DEV-90 — what to try in UAT for one version: the agent's test guide, or an older version's release-note changes. */
export function getUatGuide(slug: string, version: string): Promise<UatGuide> {
  return api.get<UatGuide>(`/projects/${slug}/uat-guide?version=${encodeURIComponent(version)}`);
}

/** DEV-751 — one file of the version's test set a card names, downloaded under its own name. */
export function downloadUatTestFile(slug: string, version: string, path: string): Promise<void> {
  return downloadFile(
    `/projects/${slug}/uat-guide/file?version=${encodeURIComponent(version)}&path=${encodeURIComponent(path)}`,
    path.split("/").pop() ?? path,
  );
}

/** DEV-751 — the version's whole test set as one zip, prepared before the test. */
export function downloadUatTestSet(slug: string, version: string): Promise<void> {
  return downloadFile(
    `/projects/${slug}/uat-guide/files.zip?version=${encodeURIComponent(version)}`,
    `skuska-${slug}-${version}.zip`,
  );
}

/** DEV-91 — the changes to try in a version for one customer and what was recorded for each. */
export function getUatChecks(customerId: string, version: string): Promise<UatProgress> {
  return api.get<UatProgress>(`/customers/${customerId}/uat-checks?version=${encodeURIComponent(version)}`);
}

/** DEV-91 — record that a change was tried or does not work; `status: null` takes the record back. */
export function setUatCheck(customerId: string, body: UatCheckWrite): Promise<UatProgress> {
  return api.put<UatProgress>(`/customers/${customerId}/uat-checks`, body);
}

/** DEV-1331 — confirm the agent's group of a card (`group: null`) or choose another with why; answers the version on
 *  UAT with its cards in their groups. */
export function setUatCardGroup(customerId: string, body: UatCardGroupWrite): Promise<UatProgress> {
  return api.put<UatProgress>(`/customers/${customerId}/uat-checks/group`, body);
}

/** DEV-1331 — mark a card outside the app „Vyskúša sa v PROD“, with why; answers the version on UAT. */
export function markUatCardForProd(customerId: string, body: UatProdMoveWrite): Promise<UatProgress> {
  return api.put<UatProgress>(`/customers/${customerId}/uat-checks/to-prod`, body);
}

/** DEV-1331 — take „Vyskúša sa v PROD“ back before the acceptance; answers the version on UAT. */
export function takeBackUatCardFromProd(customerId: string, version: string, item: string): Promise<UatProgress> {
  return api.delete<UatProgress>(
    `/customers/${customerId}/uat-checks/to-prod?version=${encodeURIComponent(version)}&item=${encodeURIComponent(item)}`,
  );
}

/** Mint a short-lived UAT test launch URL for a token-launch app — open it to land LOGGED-IN in the
 * deployed app directly from the UAT tab, without going through NEX Manager (v4.0.30). UAT-only. */
export function uatLaunch(customerId: string, projectSlug: string): Promise<{ launch_url: string }> {
  return api.post(`/customers/${customerId}/uat-launch`, { project_slug: projectSlug });
}

/**
 * Nasadiť — deploy a verified version to a customer's UAT/PROD instance (§3.4).
 * `ri` role only. A PROD deploy is rejected (409) unless the customer's UAT of
 * that version was accepted (§3.5, the never-bypassed gate).
 */
export function deployCustomer(customerId: string, data: DeployRequest): Promise<DeployResult> {
  return api.post<DeployResult>(`/customers/${customerId}/deploy`, data);
}

/**
 * Akceptovať — record a Manažér's UAT acceptance, opening PROD (§3.5). `ri` role
 * only. Logs who/when/version/customer.
 */
export function acceptCustomerUat(customerId: string, data: AcceptRequest): Promise<DeployEventRead> {
  return api.post<DeployEventRead>(`/customers/${customerId}/accept`, data);
}

/** Čo by prevzatie ručne písanej inštalácie urobilo — VOPRED, bez zmeny (ICCINT-102). */
export interface AdoptionPreview {
  instance_dir: string;
  exists: boolean;
  already_ours: boolean;
  /** Dvojice (súbor, pod akým menom sa odloží). */
  set_aside: [string, string][];
  untouched: string[];
  running_containers: string[];
  /** ICCINT-130 — zákaznícke údaje, ktoré sa do vygenerovaného súboru prenesú (vety pre človeka). */
  carried_over: string[];
  /** Čo by sa prevzatím STRATILO. Neprázdne = prevzatie sa neponúkne. */
  blocking: string[];
  /** Text, ktorý musí Manažér odpísať, aby sa prevzatie vykonalo. */
  confirmation_phrase: string;
  /** Smie sa prevzatie vôbec ponúknuť (R16: akcia sa neponúka tam, kde nemôže uspieť). */
  can_adopt: boolean;
}

/** Kde nasadenie práve je — pre obrazovku, ktorá čaká (ICCINT-153). */
export interface DeployProgress {
  /** Beží pre túto inštaláciu nasadenie? */
  bezi: boolean;
  /** Čo sa práve robí — veta pre človeka. */
  krok: string | null;
  /** Ako dlho beží CELÉ nasadenie. */
  trva_sekund: number;
  /** Ako dlho beží tento krok. Dlho visiaci krok je iná informácia než dlho bežiace nasadenie. */
  krok_trva_sekund: number;
  /** DEV-644 — every step of the deploy in its order: done, running, to come. */
  kroky?: DeployStep[];
  /** DEV-644 — how long the rest takes by the usual times; null while a step to run has no history. */
  zostava_sekund?: number | null;
  /** DEV-644 — what the usual times come from: this app on this machine, or other apps there. */
  odhad_z?: "projekt" | "stroj" | null;
  /** DEV-644 — the running step takes clearly longer than usual. */
  dlhsie_ako_zvycajne?: boolean;
  /** DEV-644 — in how many seconds the cockpit's limit stops the deploy; null before the limit runs. */
  zastavi_za_sekund?: number | null;
  /** DEV-644 — where the build of the images is, while it runs. */
  stavba?: DeployBuild | null;
}

/** DEV-644 — one step of a running deploy. */
export interface DeployStep {
  kluc: string;
  text: string;
  stav: "hotovy" | "bezi" | "caka";
  /** How long it took (done) or runs (running); null for a step to come or one the deploy skipped. */
  trva_sekund: number | null;
  /** How long it usually takes; null without history. */
  obvykle_sekund: number | null;
}

/** DEV-644 — where the build of the images is, read from its output as it comes. */
interface DeployBuild {
  obrazov_hotovych: number;
  obrazov: number;
  krokov_hotovych: number;
  krokov: number;
}

export function getDeployProgress(customerId: string, environment: string): Promise<DeployProgress> {
  return api.get<DeployProgress>(
    `/customers/${customerId}/deploy-progress?environment=${encodeURIComponent(environment)}`,
  );
}

export function getAdoptionPreview(
  customerId: string,
  environment: string,
): Promise<AdoptionPreview> {
  return api.get<AdoptionPreview>(
    `/customers/${customerId}/adoption-preview?environment=${encodeURIComponent(environment)}`,
  );
}

/**
 * Prevziať ručne písanú inštaláciu pod správu NEX Studia a nasadiť do nej verziu (ICCINT-102).
 *
 * ⚠️ Toto NIE JE „Nasadiť“. Je to samostatné rozhodnutie: ručné súbory sa odložia ako
 * `.pre-nex-studio`, zapíše sa záznam kto/kedy/čo, a `confirm` musí byť odpísaná fráza z náhľadu.
 */
export function adoptInstance(
  customerId: string,
  data: { version_number: string; environment: string; confirm: string },
): Promise<DeployResult> {
  return api.post<DeployResult>(`/customers/${customerId}/adopt`, data);
}

/** DEV-955 — one service of the installation that differs from the version it runs; items by name, never a value. */
interface InstallationDriftService {
  service: string;
  /** What differs — the card's sentence. */
  said: string;
  /** What taking it changes — the preview's sentence. */
  preview: string;
}

/** DEV-955 — what the installation has otherwise than NEX Studio Visual writes the version it runs. */
export interface InstallationDrift {
  /** False — nothing to compare: no installation, or a hand-written one (that is „Prevziať inštaláciu…“). */
  compared: boolean;
  /** The version the installation runs, as its images say. */
  version: string | null;
  services: InstallationDriftService[];
  /** One sentence when it could not be compared (the project's git has no tag of the version …). */
  unreadable: string | null;
  /** Whether „Prevziať nastavenie verzie…“ is offered. */
  can_take: boolean;
  /** Why it is not, when something differs. */
  why_not: string | null;
  /** What the Manažér saw — the action takes it only while it is still the same. */
  fingerprint: string | null;
}

/** DEV-955 — how the installation differs from the version it runs; nothing is changed. */
export function getInstallationDrift(customerId: string, environment: string): Promise<InstallationDrift> {
  return api.get<InstallationDrift>(
    `/customers/${customerId}/installation-drift?environment=${encodeURIComponent(environment)}`,
  );
}

/** DEV-955 — take the difference the preview showed: a deploy of the version the installation runs, which restarts it. */
export function takeInstallationDrift(
  customerId: string,
  data: { environment: string; fingerprint: string },
): Promise<DeployResult> {
  return api.post<DeployResult>(`/customers/${customerId}/installation-drift`, data);
}
