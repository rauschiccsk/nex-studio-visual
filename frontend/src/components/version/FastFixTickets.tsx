// FastFixTickets — the page of a fast fix that has not started (DEV-492): the tickets put into it and „Spustiť rýchlu
// opravu“.
//
// One way for every version (Director 22.11.2026: „Treba mať jednotný postup a to najprv verzia a potom priradzovanie
// tiketov.“): a fast fix is founded first, takes its tickets and starts here. Its brief is the text of those tickets — it
// has no Zadanie of its own, and without a ticket it does not start. DEV-1109: the open tickets no version solves yet are
// offered right above „Spustiť rýchlu opravu“ with „Zaradiť“ — the fix is assembled and started on one screen, while it
// takes tickets at all (the backend's open versions: a running fix takes none, DEV-455).
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { ListPlus, Zap } from "lucide-react";

import ErrorNote from "@/components/common/ErrorNote";
import TicketNotices from "@/components/version/TicketNotices";
import UnassignedTicketList from "@/components/version/UnassignedTicketList";
import VersionTicketList from "@/components/version/VersionTicketList";
import { useUnassignedTickets } from "@/hooks/useUnassignedTickets";
import { useVersionTickets } from "@/hooks/useVersionTickets";
import type { TicketNotice } from "@/lib/versionTickets";
import { postPipelineActionApi } from "@/services/api/pipeline";
import { putTicketIntoVersionApi } from "@/services/api/planeTickets";
import { humanizeApiError, type HumanError } from "@/services/apiError";
import type { Version } from "@/types/version";

interface Props {
  slug: string;
  version: Version;
  /** May operate the project — start the fix and put tickets into it. */
  canStart: boolean;
}

/** Why „Spustiť rýchlu opravu“ waits — said on the disabled button and under the empty list. */
const NO_TICKET_YET =
  "Rýchla oprava ešte nemá zaradený žiadny tiket — zaraď ho na karte „Plane tikety“ tlačidlom „Zaradiť do verzie“.";
/** The same, when the open tickets are offered right below. */
const NO_TICKET_YET_PICK_BELOW =
  "Rýchla oprava ešte nemá zaradený žiadny tiket — vyber ho nižšie medzi nezaradenými tiketmi a stlač „Zaradiť“.";

export default function FastFixTickets({ slug, version, canStart }: Props) {
  const navigate = useNavigate();
  const [reload, setReload] = useState(0);
  const { tickets, error } = useVersionTickets(version.id, reload);
  const unassigned = useUnassignedTickets(slug, reload);
  const [picked, setPicked] = useState<string[]>([]);
  const [putting, setPutting] = useState(false);
  const [notices, setNotices] = useState<TicketNotice[]>([]);
  const [startError, setStartError] = useState<HumanError | null>(null);
  const [starting, setStarting] = useState(false);

  // Offered only where „Zaradiť“ is taken: by someone who may operate the project, into a fix the backend still names
  // among the versions a ticket may go into. Until Plane answered, the list says it loads (or why it did not).
  const offered =
    canStart && (unassigned.tickets === null || unassigned.openVersions.some((v) => v.id === version.id));
  const toPut = picked.filter((id) => unassigned.tickets?.some((t) => t.issue_id === id));

  async function start() {
    if (!tickets?.length || starting || putting) return;
    setStarting(true);
    setStartError(null);
    try {
      await postPipelineActionApi(version.id, { action: "start" });
      navigate("/riadiace-centrum");
    } catch (e: unknown) {
      setStartError(humanizeApiError(e, "Spustenie rýchlej opravy zlyhalo"));
      setStarting(false);
    }
  }

  // DEV-1109: each picked ticket by the path of „Zaradiť do verzie“ (DEV-455) — what each one said stays on the page.
  async function putIn() {
    if (!toPut.length || putting) return;
    setPutting(true);
    const said: TicketNotice[] = [];
    for (const issueId of toPut) {
      const identifier = unassigned.tickets?.find((t) => t.issue_id === issueId)?.identifier ?? issueId;
      try {
        const res = await putTicketIntoVersionApi(slug, issueId, version.id);
        said.push({ text: `Tiket ${res.identifier} je zaradený do rýchlej opravy v${res.version_number}.`, warning: false });
        if (res.plane_warning) said.push({ text: res.plane_warning, warning: true });
      } catch (e: unknown) {
        said.push({ text: humanizeApiError(e, `Zaradenie tiketu ${identifier} zlyhalo`).message, warning: true });
      }
    }
    setNotices(said);
    setPicked([]);
    setReload((r) => r + 1);
    setPutting(false);
  }

  const empty = tickets !== null && tickets.length === 0;
  const waiting = offered ? NO_TICKET_YET_PICK_BELOW : NO_TICKET_YET;
  return (
    <section
      aria-label="Tikety rýchlej opravy"
      className="rounded-xl border border-[var(--color-border-default)] bg-[var(--color-surface)] p-5"
    >
      <div className="mb-1 text-sm font-semibold text-[var(--color-text-primary)]">
        Rýchla oprava <span className="text-[var(--color-role-version,currentColor)]">{version.version_number}</span> — tikety
      </div>
      <p className="mb-3 text-xs text-[var(--color-text-muted)]">
        Zadaním rýchlej opravy sú tikety, ktoré do nej zaradíš. Po spustení ich Staviteľ dostane celé a po nasadení do
        PROD ich NEX Studio Visual uzavrie.
      </p>
      <ErrorNote error={startError} className="mb-2" />
      <VersionTicketList
        slug={slug}
        tickets={tickets}
        error={error}
        empty={waiting}
        emptyTone="warning"
        toPlaneTab={!offered}
        beforeActions={
          <div className="mb-3 space-y-2 empty:hidden">
            {offered && (
              <UnassignedTicketList
                tickets={unassigned.tickets}
                error={unassigned.error}
                picked={picked}
                onPickedChange={setPicked}
                hint="Vybrané tikety zaradí „Zaradiť“ do tejto rýchlej opravy — tou istou cestou ako „Zaradiť do verzie“ na karte „Plane tikety“."
                disabled={putting || starting}
              >
                <div className="flex justify-end">
                  <button
                    type="button"
                    onClick={putIn}
                    disabled={!toPut.length || putting || starting}
                    title={toPut.length ? undefined : "Najprv vyber tikety, ktoré rýchla oprava opraví."}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--color-border-strong)] px-3 py-1.5 text-xs font-medium text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)] disabled:opacity-50"
                  >
                    <ListPlus className="h-3.5 w-3.5" aria-hidden="true" />
                    {putting ? "Zaraďujem…" : "Zaradiť"}
                  </button>
                </div>
              </UnassignedTicketList>
            )}
            <TicketNotices notices={notices} />
          </div>
        }
      >
        {canStart && (
          <button
            type="button"
            onClick={start}
            disabled={!tickets?.length || starting || putting}
            title={empty ? waiting : undefined}
            className="inline-flex items-center gap-1.5 rounded-lg bg-primary-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-primary-500 disabled:opacity-50"
          >
            <Zap className="h-3.5 w-3.5" aria-hidden="true" />
            {starting ? "Spúšťam…" : "Spustiť rýchlu opravu"}
          </button>
        )}
      </VersionTicketList>
    </section>
  );
}
