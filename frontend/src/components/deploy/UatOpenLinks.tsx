// DEV-728 — how the UAT page and its walkthrough open the customer's app: a button that names the app, and for an app
// launched from NEX Manager also the customer's NEX Manager in UAT, where one signs in as another person — with the
// sentence saying so. 11.12.2026 the Director at NEX Inbox's change 7: „Ak kliknem na URL automaticky otvorí znova NEX
// Inbox s prihlásením Administrátora. … toto sa robí v NEX Managere ale tu nie je odkaz na túto aplikáciu. Navrhujem, aby
// tlačídlo "Otvoriť v UAT" napísal aj to čo otvoriť a v tomto prípade tam majú byť 2 tlačidlá…“
import { ExternalLink } from "lucide-react";

import UatAppLink, { type UatOpening } from "@/components/deploy/UatAppLink";
import type { DeployMatrixRow } from "@/types/deploy";

/** The name of the app the customer launches token apps from (the backend's ``launch_pairing.MANAGER_PROJECT``). */
const MANAGER_NAME = "NEX Manager";

interface Props {
  appName: string;
  row: Pick<DeployMatrixRow, "uat_url" | "manager_uat_url">;
  opening: UatOpening;
  className: string;
}

/** „Otvoriť <aplikácia> v UAT“ and, for a token app whose customer has NEX Manager in UAT, „Otvoriť NEX Manager v UAT“. */
export function UatOpenButtons({ appName, row, opening, className }: Props) {
  return (
    <>
      {row.uat_url && (
        <UatAppLink url={row.uat_url} opening={opening} className={className}>
          <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" /> Otvoriť {appName} v UAT
        </UatAppLink>
      )}
      {opening.byTicket && row.manager_uat_url && (
        <UatAppLink url={row.manager_uat_url} opening={{ ...opening, byTicket: false }} className={className}>
          <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" /> Otvoriť {MANAGER_NAME} v UAT
        </UatAppLink>
      )}
    </>
  );
}

/** For a token app: the links open it in the name of who clicks; as another person it opens from NEX Manager. */
export function AsAnotherPerson({ appName, row, byTicket }: { appName: string; row: Props["row"]; byTicket: boolean }) {
  if (!byTicket) return null;
  return (
    <p data-as-another-person className="text-xs text-[var(--color-text-secondary)]">
      {row.manager_uat_url
        ? `Odkazy otvárajú ${appName} na tvoje meno. Ako iný používateľ ho otvor z ${MANAGER_NAME}a: tlačidlom „Otvoriť ${MANAGER_NAME} v UAT“ sa prihlás ako ten používateľ a spusti ${appName} odtiaľ.`
        : `Odkazy otvárajú ${appName} na tvoje meno. ${MANAGER_NAME} tohto zákazníka v UAT nie je, preto sa ako iný používateľ otvoriť nedá.`}
    </p>
  );
}
