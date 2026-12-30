// FastFixFounding — „Nová verzia“ → „Rýchla oprava“ (DEV-492): the fast fix is founded and waits; nothing starts.
//
// 22.11.2026 the Director founded a fast fix of Orthodox Hermenia from the project page only to have a version for a
// ticket, and it started at once with one sentence for its brief: „Kokpit robí zmätky … Treba mať jednotný postup a to
// najprv verzia a potom priradzovanie tiketov.“ A fast fix is now founded like any version and started on its page —
// the tickets are its brief. DEV-1109 (Director 30.12.2026: „…kokpit na obrazovke, kde zakladáme novú verziu ponúkne
// nezaradené tikety, ktoré je možné zaradiť do danej verzie“): its tickets are picked right here and go in as it is
// founded; more are put in on its page.
import { useState } from "react";
import { Loader2, Zap } from "lucide-react";

import WorkKindChoice from "@/components/common/WorkKindChoice";
import ErrorNote from "@/components/common/ErrorNote";
import { unsavedWorkOf, type UnsavedWorkRefusal } from "@/components/controlCenter/unsavedWork";
import TicketNotices from "@/components/version/TicketNotices";
import UnassignedTicketList from "@/components/version/UnassignedTicketList";
import { useUnassignedTickets } from "@/hooks/useUnassignedTickets";
import { foundFastFixApi, type VersionFounded } from "@/services/api/versions";
import { humanizeApiError, type HumanError } from "@/services/apiError";
import { foundedNotices, type TicketNotice } from "@/lib/versionTickets";
import type { WorkKind } from "@/lib/workKind";
import type { Version } from "@/types/version";

interface Props {
  slug: string;
  projectId: string;
  /** The tree has unsaved work or could not be checked — the page's guard above says what to do. */
  blocked: boolean;
  onFounded: (version: Version) => void;
  /** The engine found unsaved work after the page looked — the page's guard shows it. */
  onUnsaved: (refusal: UnsavedWorkRefusal) => void;
}

/** What the tickets picked here become — said under the list and after the founding. */
const PICKED_BECOME = "sú zadaním rýchlej opravy; po nasadení do PROD ich NEX Studio Visual uzavrie.";

export default function FastFixFounding({ slug, projectId, blocked, onFounded, onUnsaved }: Props) {
  const [workKind, setWorkKind] = useState<WorkKind | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<HumanError | null>(null);
  const { tickets, error: ticketsError } = useUnassignedTickets(slug);
  const [picked, setPicked] = useState<string[]>([]);
  // DEV-1109: a ticket Plane did not move is said before the page of the fix opens — leaving at once would lose it.
  const [founded, setFounded] = useState<{ version: VersionFounded; notices: TicketNotice[] } | null>(null);

  async function found() {
    if (!workKind || blocked || busy) return;
    setBusy(true);
    setError(null);
    try {
      const shown = picked.filter((id) => tickets?.some((t) => t.issue_id === id));
      const version = await foundFastFixApi(projectId, workKind, shown);
      if (version.tickets?.some((t) => t.plane_warning)) {
        setFounded({ version, notices: foundedNotices(version.tickets, PICKED_BECOME) });
        setBusy(false);
      } else {
        onFounded(version);
      }
    } catch (err: unknown) {
      const refusal = unsavedWorkOf(err);
      if (refusal) onUnsaved(refusal);
      else setError(humanizeApiError(err, "Založenie rýchlej opravy zlyhalo"));
      setBusy(false);
    }
  }

  if (founded) {
    return (
      <div className="space-y-3">
        <p className="text-sm text-[var(--color-text-primary)]">
          Rýchla oprava{" "}
          <span className="font-mono text-[var(--color-role-version,currentColor)]">{founded.version.version_number}</span> je
          založená.
        </p>
        <TicketNotices notices={founded.notices} />
        <button
          type="button"
          onClick={() => onFounded(founded.version)}
          className="flex w-full items-center justify-center gap-2 rounded-lg bg-primary-600 px-4 py-2 text-sm font-medium text-white hover:bg-primary-500"
        >
          Otvoriť rýchlu opravu
        </button>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <p className="text-sm text-[var(--color-text-secondary)]">
        Rýchla oprava dostane číslo ďalšej opravnej verzie — určí ho NEX Studio Visual. Tikety, ktoré opraví, vyber nižšie —
        zaradia sa pri založení; ďalšie zaradíš na jej stránke, kde ju aj spustíš. Zadaním rýchlej opravy sú zaradené
        tikety; bez tiketu sa nespustí.
      </p>
      <WorkKindChoice name="fast-fix-kind" value={workKind} onChange={setWorkKind} disabled={busy} />
      <UnassignedTicketList
        tickets={tickets}
        error={ticketsError}
        picked={picked}
        onPickedChange={setPicked}
        hint={`Vybrané tikety sa zaradia do rýchlej opravy pri jej založení — ${PICKED_BECOME}`}
        disabled={busy}
      />
      <ErrorNote
        error={error}
        className="rounded-lg border border-[var(--color-state-error-bg)] bg-[var(--color-state-error-bg)] p-3"
      />
      <button
        type="button"
        onClick={found}
        disabled={!workKind || blocked || busy}
        title={
          blocked
            ? "Projekt má neuložené zmeny — najprv ich ulož alebo zahoď."
            : workKind
              ? undefined
              : "Najprv zvoľ druh práce — oprava chyby, zmena alebo dar"
        }
        className="flex w-full items-center justify-center gap-2 rounded-lg bg-primary-600 px-4 py-2 text-sm font-medium text-white hover:bg-primary-500 disabled:cursor-not-allowed disabled:opacity-50"
      >
        {busy ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <Zap className="h-4 w-4" aria-hidden="true" />}
        Založiť rýchlu opravu
      </button>
    </div>
  );
}
