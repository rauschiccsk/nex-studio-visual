// DEV-727 — which versions a deployment to PROD brings a customer: the changes tried at a deployment are offered for them.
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
