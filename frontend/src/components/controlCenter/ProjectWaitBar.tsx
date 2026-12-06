// DEV-571 — the build stands on another project of the cockpit: the ticket Poradca prepared for it („Požiadať <projekt> o
// doplnenie“), then where the ticket stands in that project, then „Pokračovať“ once the project delivered (with the
// agreement of the Staviteľ and Poradca the build goes on by itself). The Manažér keeps the decision: a message typed in
// the conversation box answers the question instead of waiting.
// Director 01.12.2026: „Vznikol problém, že treba doplniť niečo di projektu NEX DualBook. Ako budeme riešiť takéto
// prípady?“ — „Áno súhlasím, presne takú predstavu som mal aj ja.“
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { ExternalLink, Hourglass, ListPlus, Play, TicketPlus } from "lucide-react";

import ErrorNote from "@/components/common/ErrorNote";
import { actionLabel } from "@/components/controlCenter/actionLabel";
import {
  postPipelineActionApi,
  type PipelineActionName,
  type PipelineBoard,
  type ProjectWait,
} from "@/services/api/pipeline";
import { humanizeApiError, type HumanError } from "@/services/apiError";

interface Props {
  board: PipelineBoard | null;
  versionId: string;
  onBoard: (board: PipelineBoard) => void;
}

/** What happens once the ticket's version is done — the Staviteľ by himself (the agreement), or the Manažér's button. */
const goesOn = (wait: ProjectWait) => (wait.by_itself ? "Staviteľ pokračuje sám" : "stlačíš „Pokračovať“");

const BUTTON =
  "flex shrink-0 items-center gap-1.5 rounded-lg bg-primary-600 px-4 py-1.5 text-xs font-medium text-white transition-colors hover:bg-primary-500 disabled:cursor-not-allowed disabled:opacity-50 pointer-coarse:min-h-11";

export default function ProjectWaitBar({ board, versionId, onBoard }: Props) {
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<HumanError | null>(null);
  const wait = board?.project_wait;
  if (!board || !wait) return null;
  const project = wait.project_name;
  const offers = (action: PipelineActionName) => !!board.available_actions?.includes(action);

  async function press(action: PipelineActionName, failed: string) {
    setError(null);
    setBusy(true);
    try {
      onBoard(await postPipelineActionApi(versionId, { action }));
    } catch (err: unknown) {
      setError(humanizeApiError(err, failed));
    } finally {
      setBusy(false);
    }
  }

  const after = `a potom ${goesOn(wait)}`;
  return (
    <section
      aria-label="Stavba čaká na iný projekt"
      className="border-t border-[var(--color-border-default)] bg-[var(--color-surface)]"
    >
      <div className="flex items-center gap-2 border-l-4 border-l-[var(--color-state-info-fg)] bg-[var(--color-state-info-bg)] px-4 py-2.5 text-sm font-semibold text-[var(--color-text-primary)]">
        <Hourglass className="h-4 w-4 flex-shrink-0 text-[var(--color-state-info-fg)]" aria-hidden="true" />
        <span>
          {wait.status === "delivered" ? `Projekt ${project} dodal, na čo stavba čakala` : `Stavba stojí na projekte ${project}`}
        </span>
      </div>
      <div className="flex flex-col gap-2 px-4 py-3">
        {wait.status === "proposed" && (
          <p className="text-xs text-[var(--color-text-secondary)]">
            Poradca pripravil tiket pre projekt {project}: „{wait.title}“. Tlačidlo ho založí v projekte {project};
            stavba potom počká, kým bude jeho verzia s týmto tiketom hotová, {after}.
          </p>
        )}
        {wait.status !== "proposed" && wait.identifier && (
          <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-[var(--color-text-secondary)]">
            <a
              href={wait.url ?? undefined}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 font-medium text-[var(--color-text-link)] hover:text-[var(--color-accent-primary-hover)] pointer-coarse:min-h-11"
            >
              Tiket {wait.identifier}
              <ExternalLink className="h-3 w-3" aria-hidden="true" />
            </a>
            <span>„{wait.title}“</span>
          </p>
        )}
        {wait.status === "waiting" && (
          <p data-testid="wait-where" className="text-xs text-[var(--color-text-secondary)]">
            {wait.in_version
              ? `Tiket je vo verzii ${wait.in_version} projektu ${project}. Keď bude hotová, ${goesOn(wait)}.`
              : `V projekte ${project} ho na karte „Plane tikety“ zaraď do verzie alebo rýchlej opravy. Keď bude tá verzia hotová, ${goesOn(wait)}.`}
          </p>
        )}
        {wait.status === "delivered" && (
          <p className="text-xs text-[var(--color-text-secondary)]">
            Verzia {wait.delivered_version} projektu {project} je hotová — Staviteľ dostane, čo pribudlo, ako odpoveď na
            svoju otázku.
          </p>
        )}
        <p className="text-[11px] text-[var(--color-text-muted)]">
          Keď nechceš čakať, napíš Staviteľovi v rozhovore nižšie, ako má pokračovať.
        </p>
        <div className="flex flex-wrap items-center justify-end gap-2">
          {wait.status !== "proposed" && (
            <button
              type="button"
              onClick={() => navigate(`/projects/${wait.project_slug}/plane-tikety`)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--color-border-strong)] px-3 py-1.5 text-xs font-medium text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)] pointer-coarse:min-h-11"
            >
              <ListPlus className="h-3.5 w-3.5" aria-hidden="true" />
              Plane tikety projektu {project}
            </button>
          )}
          {offers("poziadat_projekt") && (
            <button
              type="button"
              disabled={busy}
              onClick={() => void press("poziadat_projekt", "Tiket sa založiť nepodarilo")}
              className={BUTTON}
            >
              <TicketPlus className="h-3.5 w-3.5" aria-hidden="true" />
              {busy ? "Zakladám tiket…" : actionLabel(board, "poziadat_projekt")}
            </button>
          )}
          {offers("pokracovat") && (
            <button
              type="button"
              disabled={busy}
              onClick={() => void press("pokracovat", "Pokračovať sa nepodarilo")}
              className={BUTTON}
            >
              <Play className="h-3.5 w-3.5" aria-hidden="true" />
              {actionLabel(board, "pokracovat")}
            </button>
          )}
        </div>
        <ErrorNote error={error} />
      </div>
    </section>
  );
}
