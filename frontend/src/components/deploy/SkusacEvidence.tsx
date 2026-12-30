// DEV-981 — what Tester UAT found for a card, where a person's record is shown: that Tester recorded it, the words on
// the screen, the screenshot on request and the ticket it filed. The screenshot is the Manažér's to see — a UAT tester
// does not get Tester's routes (DEV-769).
import { useEffect, useState } from "react";

import { fetchBlob } from "@/services/api";
import { humanizeApiError } from "@/services/apiError";
import { skusacScreenshotPath } from "@/services/api/skusac";

/** „Ukázať snímku“ — the screenshot of a result, loaded only when asked for. */
export function SkusacScreenshot({ resultId }: { resultId: string }) {
  const [url, setUrl] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => () => (url ? URL.revokeObjectURL(url) : undefined), [url]);
  if (url) return <img src={url} alt="Snímka obrazovky — dôkaz výsledku" className="mt-2 max-w-full rounded border" />;
  return (
    <>
      <button
        type="button"
        className="text-xs text-[var(--color-text-secondary)] underline"
        onClick={() =>
          fetchBlob(skusacScreenshotPath(resultId))
            .then((blob) => setUrl(URL.createObjectURL(blob)))
            .catch((e: unknown) => setError(humanizeApiError(e, "Snímku sa nepodarilo načítať").message))
        }
      >
        Ukázať snímku
      </button>
      {error && <span className="ml-2 text-xs text-[var(--color-text-muted)]">{error}</span>}
    </>
  );
}

/**
 * The ticket a broken card has — or why Tester could not file it (the Manažér then files it from the card). DEV-1129 —
 * also the ticket „Chýba príprava v UAT“ of a card Tester could not try for its missing data.
 */
export function SkusacTicket({ ticket, ticketError }: { ticket?: string | null; ticketError?: string | null }) {
  if (ticket)
    return (
      <p className="mt-1 text-xs text-[var(--color-text-secondary)]">Tiket {ticket} je v Plane tiketoch projektu.</p>
    );
  if (ticketError) return <p className="mt-1 text-xs text-[var(--color-state-warning-fg)]">{ticketError}</p>;
  return null;
}

interface Props {
  check: {
    skusac_result_id?: string | null;
    quote?: string | null;
    has_screenshot?: boolean | null;
    ticket?: string | null;
    ticket_error?: string | null;
  };
  tester: boolean;
}

/** Under a card whose record Tester made: who, what the screen showed, the screenshot and the ticket. */
export default function SkusacEvidence({ check, tester }: Props) {
  if (!check.skusac_result_id) return null;
  return (
    <div className="mt-1">
      <p className="text-xs text-[var(--color-text-muted)]">
        Zapísal Tester UAT{tester ? "" : " — Manažér výsledok môže zmeniť"}.
      </p>
      {check.quote && (
        <p className="mt-1 text-xs italic text-[var(--color-text-muted)]">Na obrazovke: „{check.quote}“</p>
      )}
      {check.has_screenshot && !tester && <SkusacScreenshot resultId={check.skusac_result_id} />}
      <SkusacTicket ticket={check.ticket} ticketError={check.ticket_error} />
    </div>
  );
}
