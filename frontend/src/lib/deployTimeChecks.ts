// DEV-727 — which versions a deployment to PROD brings a customer: the changes tried at a deployment are offered for them.
// DEV-941 — and which versions the last deployment brought: their changes are compared after it, so they stay offered.
import type { DeployMatrixRow } from "@/types/deploy";

/** The versions a deployment to PROD brings the customer: newer than its PROD, up to the newest it accepted. */
export function versionsBrought(row: Pick<DeployMatrixRow, "prod_version" | "accepted_versions">, verified: string[]) {
  const accepted = verified.filter((v) => row.accepted_versions.includes(v));
  if (accepted.length === 0) return [];
  const newest = verified.indexOf(accepted[0]!);
  const onProd = row.prod_version ? verified.indexOf(row.prod_version) : -1;
  const until = onProd === -1 ? verified.length : onProd;
  return verified.slice(newest, until).reverse();
}

/** DEV-941 — the versions the last deployment to PROD brought: after the version PROD ran before, up to the one it runs.
 *  A previous version the verified list no longer holds cannot be placed — then only the version PROD runs. */
export function versionsJustDeployed(
  row: Pick<DeployMatrixRow, "prod_version" | "prod_previous_version">,
  verified: string[],
) {
  const onProd = row.prod_version ? verified.indexOf(row.prod_version) : -1;
  if (onProd === -1) return [];
  const before = row.prod_previous_version ? verified.indexOf(row.prod_previous_version) : verified.length;
  const until = before === -1 ? onProd + 1 : before;
  return verified.slice(onProd, until).reverse();
}
