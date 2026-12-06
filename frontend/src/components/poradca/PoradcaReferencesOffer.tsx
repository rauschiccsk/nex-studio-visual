// PoradcaReferencesOffer — the documents from the internet a project's Poradca offers to add (DEV-513), with
// „Stiahnuť do projektu“. 25.11.2026 NEX DualBook was founded without the bank's integration manual: the Projektant
// left it to the Manažér because the bank's site refused to show it to him, though the cockpit downloads it. The
// cockpit downloads into docs/reference/ of the project.
//
// DEV-514 — the answer says under itself what became of each document: „Sťahujem…“ while the download runs, then
// „stiahnuté (veľkosť)“ or „nestiahnuté: dôvod“ — read from the server, so it is there after a reload too. 25.11.2026
// the Director pressed the button and nothing under the answer said the manual came: „bolo by dobre ak po stiahnutí by
// som videl že sa to podarilo“.
import { useCallback, useEffect, useState } from "react";

import ErrorNote from "@/components/common/ErrorNote";
import {
  addPoradcaReferencesApi,
  getPoradcaReferencesStateApi,
  type PoradcaReferencesState,
} from "@/services/api/poradca";
import { humanizeApiError, type HumanError } from "@/services/apiError";
import type { PoradcaMessage } from "@/types/poradca";

interface Props {
  messageId: string;
  references: NonNullable<PoradcaMessage["references"]>;
  /** DEV-581 — a talk with Projektant that has no project yet: when its documents come, instead of a button the server
   *  must refuse. */
  waitsFor?: string | null;
}

/** How often the answer asks again while the project's download runs. @internal — exported for its test. */
export const POLL_MS = 3000;
const BUSY = "NEX Studio Visual práve sťahuje podklady projektu — keď skončí, stlač „Stiahnuť do projektu“ znova.";

function size(bytes: number | null | undefined): string {
  if (bytes == null) return "";
  if (bytes < 1024) return ` (${bytes} B)`;
  if (bytes < 1024 * 1024) return ` (${Math.round(bytes / 1024)} kB)`;
  return ` (${(bytes / (1024 * 1024)).toFixed(1).replace(".", ",")} MB)`;
}

export default function PoradcaReferencesOffer({ messageId, references, waitsFor = null }: Props) {
  const [state, setState] = useState<PoradcaReferencesState | null>(null);
  const [waiting, setWaiting] = useState(false);
  const [said, setSaid] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<HumanError | null>(null);

  const read = useCallback(async () => {
    try {
      const found = await getPoradcaReferencesStateApi(messageId);
      setState(found);
      return found;
    } catch {
      return null;
    }
  }, [messageId]);

  useEffect(() => {
    if (!waitsFor) void read();
  }, [read, waitsFor]);

  // While the download runs (or the click has just started it), the answer asks again until it is over.
  const running = waiting || state?.running === true;
  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => {
      void read().then((found) => {
        if (found && !found.running) setWaiting(false);
      });
    }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [running, read]);

  async function add() {
    setBusy(true);
    setSaid(null);
    try {
      const answer = await addPoradcaReferencesApi(messageId);
      if (answer.started) setWaiting(true);
      else setSaid(BUSY);
      setError(null);
    } catch (e) {
      setError(humanizeApiError(e, "Podklady sa nepodarilo stiahnuť do projektu"));
    } finally {
      setBusy(false);
    }
  }

  const byPath = new Map((state?.items ?? []).map((one) => [one.path, one]));
  const missing = references.some((one) => byPath.get(one.path)?.state !== "downloaded");

  return (
    <section aria-label="Podklady na stiahnutie" className="mt-2 text-xs">
      <ul className="space-y-0.5 text-[var(--color-text-secondary)]">
        {references.map((one) => {
          const now = byPath.get(one.path);
          return (
            <li key={one.path}>
              <a href={one.url} target="_blank" rel="noreferrer" className="underline">
                {one.description}
              </a>{" "}
              <span className="font-mono text-[var(--color-role-code,var(--color-text-muted))]">{one.path}</span>
              {running && now?.state !== "downloaded" && (
                <span className="ml-1 text-[var(--color-text-muted)]">— sťahujem…</span>
              )}
              {now?.state === "downloaded" && (
                <span className="ml-1 text-[var(--color-state-success-fg)]">— stiahnuté{size(now.size)}</span>
              )}
              {!running && now?.state === "failed" && (
                <span className="ml-1 text-[var(--color-state-error-fg)]">— nestiahnuté: {now.said}</span>
              )}
            </li>
          );
        })}
      </ul>
      {waitsFor && (
        <p role="status" className="mt-1 text-[var(--color-text-muted)]">
          {waitsFor}
        </p>
      )}
      {!waitsFor && missing && !running && (
        <button
          type="button"
          onClick={() => void add()}
          disabled={busy}
          className="mt-2 rounded-md border border-[var(--color-border-strong)] px-2 py-1 text-xs text-[var(--color-text-primary)] disabled:opacity-50"
        >
          Stiahnuť do projektu
        </button>
      )}
      {said && (
        <p role="status" className="mt-1 text-[var(--color-text-muted)]">
          {said}
        </p>
      )}
      <ErrorNote error={error} className="mt-2" />
    </section>
  );
}
