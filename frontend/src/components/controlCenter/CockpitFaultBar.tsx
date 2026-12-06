// DEV-549 — the build stopped on a fault of the cockpit Poradca found: the ticket filed for our technical team, where it
// stands, and „Prečítaj odpoveď v tikete“ once the team closed it with its answer — Poradca reads it and the build goes
// on with it. Until then the button is greyed with the reason; the Manažér cannot release the build himself (ICCINT-13).
// Director 29.11.2026: „Na obrazovke v kokpite bude tlačidlo "Prečítaj odpoveď v tikete". … pri chybe kokpitu sa
// pozastaví vývoj, ide najprv oprava a potom pokračujeme.“
import { useCallback, useEffect, useState } from "react";
import { BookOpenCheck, CircleAlert, ExternalLink } from "lucide-react";

import ErrorNote from "@/components/common/ErrorNote";
import { actionLabel } from "@/components/controlCenter/actionLabel";
import {
  getCockpitTicketApi,
  postPipelineActionApi,
  type CockpitTicket,
  type PipelineBoard,
} from "@/services/api/pipeline";
import { humanizeApiError, type HumanError } from "@/services/apiError";

/** How often the bar asks Plane again whether the team answered. */
const TICKET_POLL_MS = 30_000;

interface Props {
  board: PipelineBoard | null;
  versionId: string;
  onBoard: (board: PipelineBoard) => void;
}

export default function CockpitFaultBar({ board, versionId, onBoard }: Props) {
  const offered = !!board?.available_actions?.includes("precitat_odpoved");
  const [ticket, setTicket] = useState<CockpitTicket | null>(null);
  const [reading, setReading] = useState(false);
  const [error, setError] = useState<HumanError | null>(null);

  const load = useCallback(async () => {
    try {
      setTicket(await getCockpitTicketApi(versionId));
    } catch {
      // the ticket's state is a help — without it the button still says what it needs when pressed
    }
  }, [versionId]);

  useEffect(() => {
    if (!offered) return;
    void load();
    const timer = window.setInterval(() => void load(), TICKET_POLL_MS);
    return () => window.clearInterval(timer);
  }, [offered, load]);

  if (!offered || !board) return null;

  async function read() {
    setError(null);
    setReading(true);
    try {
      onBoard(await postPipelineActionApi(versionId, { action: "precitat_odpoved" }));
    } catch (err: unknown) {
      setError(humanizeApiError(err, "Odpoveď sa prečítať nepodarilo"));
      void load();
    } finally {
      setReading(false);
    }
  }

  const answered = !!ticket?.answered;
  return (
    <section
      aria-label="Chyba NEX Studio Visual"
      className="border-t border-[var(--color-border-default)] bg-[var(--color-surface)]"
    >
      <div className="flex items-center gap-2 border-l-4 border-l-[var(--color-status-error)] bg-[var(--color-state-error-bg)] px-4 py-2.5 text-sm font-semibold text-[var(--color-state-error-fg)]">
        <CircleAlert className="h-4 w-4 flex-shrink-0" aria-hidden="true" />
        <span>Vývoj čaká na opravu NEX Studio Visual</span>
      </div>
      <div className="flex flex-col gap-2 px-4 py-3">
        <p className="text-xs text-[var(--color-text-muted)]">
          Poradca našiel chybu NEX Studio Visual, nie tvojej aplikácie, a založil tiket nášmu technickému tímu. Najprv oprava,
          potom pokračujeme — keď tím tiket uzavrie s odpoveďou, Poradca ju prečíta a Staviteľ pokračuje podľa nej.
        </p>
        {ticket && (
          <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-[var(--color-text-secondary)]">
            <a
              href={ticket.url}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 font-medium text-[var(--color-text-link)] hover:text-[var(--color-accent-primary-hover)] pointer-coarse:min-h-11"
            >
              Tiket {ticket.identifier}
              <ExternalLink className="h-3 w-3" aria-hidden="true" />
            </a>
            <span data-testid="ticket-state">
              {ticket.problem
                ? `stav sa nepodarilo zistiť: ${ticket.problem}`
                : `stojí v stĺpci „${ticket.state ?? ""}“${answered ? " — tím odpovedal" : ""}`}
            </span>
          </p>
        )}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <span className="text-[11px] text-[var(--color-text-muted)]">
            {answered ? "" : "Tlačidlo sa zapne, keď tím tiket uzavrie s odpoveďou."}
          </span>
          <button
            type="button"
            onClick={() => void read()}
            disabled={reading || !answered}
            className="flex shrink-0 items-center gap-1.5 rounded-lg bg-primary-600 px-4 py-1.5 text-xs font-medium text-white transition-colors hover:bg-primary-500 disabled:cursor-not-allowed disabled:opacity-50 pointer-coarse:min-h-11"
          >
            <BookOpenCheck className="h-3.5 w-3.5" aria-hidden="true" />
            {reading ? "Čítam odpoveď…" : actionLabel(board, "precitat_odpoved")}
          </button>
        </div>
        <ErrorNote error={error} />
      </div>
    </section>
  );
}
