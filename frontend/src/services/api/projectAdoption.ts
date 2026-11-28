// DEV-493 — a project the cockpit took over: its own checks, and the Manažér's „Beriem na vedomie“ for what the
// takeover skipped on purpose. Apart from the projects client: the note asks for it whatever the page mocks.
import api from "../api";

export interface OwnChecks {
  workflows: string[];
}

export function getOwnChecksApi(projectId: string): Promise<OwnChecks> {
  return api.get<OwnChecks>(`/projects/${projectId}/own-checks`);
}

export function acknowledgeSetupApi(projectId: string): Promise<{ setup_warnings: string[] }> {
  return api.post<{ setup_warnings: string[] }>(`/projects/${projectId}/setup-warnings/acknowledge`, {});
}
