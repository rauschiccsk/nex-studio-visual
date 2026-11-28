// DEV-540 — the agreement of the Staviteľ and Poradca: where the build stands in it, and the switch per account.
import api from "../api";
import type { components } from "./pipeline.generated";

export type Agreement = components["schemas"]["AgreementRead"];
export type AgreementProposal = components["schemas"]["AgreementProposal"];
export type AgreementAccount = components["schemas"]["AgreementAccount"];

/** The round where the build stands now — ``null`` when the agreement has nothing to say there (the switch is off,
 *  or the build stands where the Manažér decides anyway). */
export function getAgreementApi(versionId: string): Promise<Agreement | null> {
  return api.get<Agreement | null>(`/pipeline/${versionId}/agreement`);
}

export function listAgreementAccountsApi(): Promise<AgreementAccount[]> {
  return api.get<AgreementAccount[]>("/users/agreement");
}

export function setAgreementApi(
  userId: string,
  on: boolean,
): Promise<AgreementAccount> {
  return api.put<AgreementAccount>(`/users/${userId}/agreement`, { on });
}
