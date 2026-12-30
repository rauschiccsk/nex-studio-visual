/**
 * API client for the Version resource.
 *
 * Maps to the backend routes defined in ``backend.api.routes.versions``:
 *
 *   - ``GET    /projects/{projectId}/versions``        → listVersions
 *   - ``POST   /projects/{projectId}/versions``        → createVersion (DEV-1109: with the tickets picked there)
 *   - ``GET    /versions/{id}``                        → getVersion
 *   - ``GET    /projects/{projectId}/zadanie-na-disku`` → peekZadanieOnDisk
 *   - ``GET    /versions/{id}/nastavenia``             → getVersionSettings
 *   - ``PATCH  /versions/{id}``                        → updateVersion
 *   - ``POST   /projects/{projectId}/fast-fixes``      → foundFastFixApi (DEV-492)
 *   - ``GET    /versions/{id}/tickets``                → listVersionTicketsApi (DEV-492)
 *   - ``DELETE /versions/{id}``                        → cancelVersionApi (DEV-491, DEV-492)
 */

import api from "../api";
import type { Version, VersionCreate, VersionUpdate } from "../../types/version";
import type { TaskPlanResponse } from "../../types/task-plan";
import type { WorkKind } from "../../lib/workKind";
import type { components } from "./pipeline.generated";
import type { VersionTicket } from "./planeTickets";

export type VersionTicketItem = components["schemas"]["VersionTicketItem"];
/** DEV-1109 — a founded version with the tickets put into it, each with the sentence when Plane did not move it. */
export type VersionFounded = Version & { tickets?: VersionTicket[] };
export type VersionCancelled = components["schemas"]["VersionCancelled"];

/**
 * List every version belonging to a project, ordered by
 * ``version_number DESC``.
 */
export function listVersions(projectId: string): Promise<Version[]> {
  return api.get<Version[]>(`/projects/${projectId}/versions`);
}

/** DEV-149 — the number a new version of the project would get; the cockpit's one rule, asked rather than copied. */
export function getNextVersionNumberApi(projectId: string): Promise<{ version_number: string }> {
  return api.get<{ version_number: string }>(`/projects/${projectId}/versions/next-number`);
}

/** Fetch a single version by its UUID. */
export function getVersion(id: string): Promise<Version> {
  return api.get<Version>(`/versions/${id}`);
}

/** Create a new version scoped to the given project — DEV-1109: and put the picked tickets into it, or found nothing. */
export function createVersion(
  projectId: string,
  data: VersionCreate,
): Promise<VersionFounded> {
  return api.post<VersionFounded>(`/projects/${projectId}/versions`, data);
}

/** DEV-492 — „Nová verzia“ → „Rýchla oprava“: the next patch version, founded and waiting; nothing starts. DEV-1109: the
 * tickets picked on the same screen go in with it. */
export function foundFastFixApi(projectId: string, workKind: WorkKind, ticketIds: string[] = []): Promise<VersionFounded> {
  return api.post<VersionFounded>(`/projects/${projectId}/fast-fixes`, { work_kind: workKind, ticket_ids: ticketIds });
}

/** DEV-492 — the tickets the version solves, in the order they were put in (a fast fix starts from them). */
export function listVersionTicketsApi(versionId: string): Promise<VersionTicketItem[]> {
  return api.get<VersionTicketItem[]>(`/versions/${versionId}/tickets`);
}

/** DEV-491, DEV-492 — „Zrušiť verziu“: a version that did nothing yet goes away whole and frees its number. */
export function cancelVersionApi(versionId: string): Promise<VersionCancelled> {
  return api.delete<VersionCancelled>(`/versions/${versionId}`);
}

/**
 * Persist a version's free-text **Zadanie** (CR-V2-024, design §4.3).
 *
 * Saves the brief to ``docs/specs/versions/v<N>/customer-requirements.md``
 * in the project workspace — the exact file the Príprava phase reads when
 * the Manažér clicks "Spustiť tvorbu špecifikácie". Create-or-overwrite.
 */
export function writeZadanie(
  versionId: string,
  content: string,
  opts: { basedOn?: string; replaceExisting?: boolean } = {},
): Promise<{ relative_path: string; status: string }> {
  // DEV-40: `basedOn` — the text the editor started from; the engine saves an edit of exactly what is on disk and
  // refuses (409, with what is there) when the disk changed meanwhile. `replaceExisting` — his explicit decision.
  return api.put<{ relative_path: string; status: string }>(`/versions/${versionId}/zadanie`, {
    content,
    ...(opts.basedOn !== undefined ? { based_on: opts.basedOn } : {}),
    ...(opts.replaceExisting ? { replace_existing: true } : {}),
  });
}

/**
 * Read a version's saved Zadanie (customer-requirements.md content, "" if not yet created). The editor loads
 * from HERE — the saved file is the source of truth, NOT version.description (2026-06-30 fix).
 */
export function readZadanie(versionId: string): Promise<{ content: string }> {
  return api.get<{ content: string }>(`/versions/${versionId}/zadanie`);
}

/**
 * Čo pre toto číslo verzie na disku UŽ leží — ešte pred jej založením (ICCINT-90).
 *
 * `readZadanie` sa pýta cez `versionId`, takže odpovie až vtedy, keď verzia existuje. Pri zakladaní
 * verzie ešte žiadne `versionId` niet — a práve vtedy sa Manažér potrebuje dozvedieť, že v priečinku
 * pripravené Zadanie je. Bez toho ho prehliadne a napíše vlastné vedľa neho.
 *
 * `content` je `""`, keď súbor neexistuje — bežný prípad, nie chyba.
 */
export function peekZadanieOnDisk(
  projectId: string,
  versionNumber: string,
): Promise<{ content: string; relative_path: string }> {
  return api.get<{ content: string; relative_path: string }>(
    `/projects/${projectId}/zadanie-na-disku?version_number=${encodeURIComponent(versionNumber)}`,
  );
}

/**
 * Čo sa na verzii ešte dá meniť (ICCINT-100).
 *
 * Číslo verzie nesie priečinok s dokumentmi (`docs/specs/versions/v<číslo>/`), takže sa smie meniť
 * len dovtedy, kým podľa neho nič nevzniklo. Panel Nastavenia verzie sa pýta sem, aby vedel pole buď
 * povoliť, alebo ho **zamknúť s dôvodom** — zamknuté pole bez vysvetlenia je to isté ako pole, ktoré
 * ticho nefunguje.
 *
 * Zámok sám vynucuje engine v `PATCH`; toto je len to, čo o ňom obrazovka potrebuje vedieť dopredu.
 */
export function getVersionSettings(
  id: string,
): Promise<{ version_number_lock_reason: string | null }> {
  return api.get<{ version_number_lock_reason: string | null }>(`/versions/${id}/nastavenia`);
}

/** Partially update a version's mutable fields. */
export function updateVersion(
  id: string,
  data: VersionUpdate,
): Promise<Version> {
  return api.patch<Version>(`/versions/${id}`, data);
}

/**
 * Fetch the EPIC → FEAT → TASK task-plan tree (+ per-node status + counts) the
 * Designer materialized for a version (F-007 task-plan node, CR-NS-020 CR-5).
 * Drives the cockpit ``TaskPlanPanel``; reuses the existing backend endpoint.
 */
export function getTaskPlan(versionId: string): Promise<TaskPlanResponse> {
  return api.get<TaskPlanResponse>(`/versions/${versionId}/task-plan`);
}
