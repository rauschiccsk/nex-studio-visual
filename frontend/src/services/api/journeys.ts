// DEV-538 — Sprievodca's journeys in the cockpit: a new application or a change of one, from Nápady to PROD.
import type { components } from "@/services/api/pipeline.generated";
import api from "../api";

export type Journey = components["schemas"]["JourneyRead"];
export type JourneyKind = "new_app" | "change_app";

export function listJourneysApi(): Promise<Journey[]> {
  return api.get<Journey[]>("/journeys");
}

export function startJourneyApi(kind: JourneyKind, projectId?: string): Promise<Journey> {
  return api.post<Journey>("/journeys", { kind, project_id: projectId ?? null });
}

/** `quiet` — DEV-618: a read in the background never signs the person out; a real end of the session is answered by
 *  the requests the person makes. */
export function getJourneyApi(id: string, { quiet = false }: { quiet?: boolean } = {}): Promise<Journey> {
  return api.get<Journey>(`/journeys/${id}`, quiet ? { skipAuthRedirect: true } : undefined);
}

export function linkJourneyIdeaApi(id: string, ideaId: string): Promise<Journey> {
  return api.post<Journey>(`/journeys/${id}/idea`, { idea_id: ideaId });
}

export function linkJourneyVersionApi(id: string, versionId: string): Promise<Journey> {
  return api.post<Journey>(`/journeys/${id}/version`, { version_id: versionId });
}

export function cancelJourneyApi(id: string): Promise<void> {
  return api.post<void>(`/journeys/${id}/cancel`, {});
}
