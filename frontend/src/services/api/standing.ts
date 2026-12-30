// DEV-150 — „Kde stojíme“ on the Prehľad: where every project's development stands.
import api from "../api";
import type { components } from "./pipeline.generated";

export type Standing = components["schemas"]["StandingRead"];
export type ProjectStanding = components["schemas"]["ProjectStanding"];
export type OpenVersionStanding = components["schemas"]["OpenVersionStanding"];
/** DEV-976 — one project in the strip „Rozpracované“, at the one step its newest version stands at. */
export type StripTab = components["schemas"]["StripTab"];

/** The projects the person works on — those waiting on a person first, the longest waiting at the top. */
export function getStandingApi(): Promise<Standing> {
  return api.get<Standing>("/standing");
}

/**
 * DEV-1090 — keep the order the person moved the strip's projects to (every tab, as the strip stands after the move) for
 * the account; answers the strip in that order.
 */
export function setStripOrderApi(projectIds: string[]): Promise<StripTab[]> {
  return api.put<StripTab[]>("/standing/strip-order", { project_ids: projectIds });
}
