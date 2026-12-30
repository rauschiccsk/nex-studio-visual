import api from "../api";
import type { SkusacQueue, SkusacRun } from "../../types/deploy";

/**
 * API client of Tester UAT on the UAT page (DEV-980) — maps to `backend.api.routes.skusac`:
 *   - GET/POST /customers/{customerId}/skusac → getSkusacRun / startSkusac
 *   - POST /skusac/runs/{runId}/stop         → stopSkusac
 *   - GET  /skusac/results/{resultId}/screenshot (through `fetchBlob`) → skusacScreenshotPath
 *   - GET/PUT /skusac/queue                  → getSkusacQueue / reorderSkusacQueue (DEV-1112)
 */

/** DEV-980 — the latest run of Tester UAT over a version at one customer; `null` before the first. */
export function getSkusacRun(customerId: string, version: string): Promise<SkusacRun | null> {
  return api.get<SkusacRun | null>(`/customers/${customerId}/skusac?version=${encodeURIComponent(version)}`);
}

/** DEV-980 — start Tester UAT over the cards of a version in the customer's UAT. */
export function startSkusac(customerId: string, versionNumber: string): Promise<SkusacRun> {
  return api.post<SkusacRun>(`/customers/${customerId}/skusac`, {
    version_number: versionNumber,
  });
}

/** DEV-980 — stop a run; the card being tried ends unfinished. */
export function stopSkusac(runId: string): Promise<SkusacRun> {
  return api.post<SkusacRun>(`/skusac/runs/${runId}/stop`, {});
}

/** DEV-980 — the path of a card result's screenshot, for `fetchBlob`. */
export function skusacScreenshotPath(resultId: string): string {
  return `/skusac/results/${resultId}/screenshot`;
}

/** DEV-1112 — the runs of Tester UAT going and waiting in the whole NEX Studio Visual, the waiting in their order. */
export function getSkusacQueue(): Promise<SkusacQueue> {
  return api.get<SkusacQueue>("/skusac/queue");
}

/** DEV-1112 — the admin's new order of the waiting runs, the first first; the answer is the queue after it. */
export function reorderSkusacQueue(order: string[]): Promise<SkusacQueue> {
  return api.put<SkusacQueue>("/skusac/queue", { order });
}
