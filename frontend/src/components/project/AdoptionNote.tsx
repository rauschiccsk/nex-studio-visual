/**
 * Pri prevzatí projektu (DEV-493) — what the cockpit skipped on purpose when it took the project over, as information:
 * the project keeps its own CI, and the note names it. 23.11.2026 the Director asked what the yellow „Čo sa pri
 * zakladaní nedokončilo“ on NEX Inbox meant — nothing was unfinished, the steps were skipped by design, and the box
 * could not be dismissed. Here it can: „Beriem na vedomie“.
 */
import { useEffect, useState } from "react";
import { Info, Loader2 } from "lucide-react";

import ErrorNote from "@/components/common/ErrorNote";
import { humanizeApiError, type HumanError } from "@/services/apiError";
import { acknowledgeSetupApi, getOwnChecksApi } from "@/services/api/projectAdoption";

interface Props {
  projectId: string;
  sentences: string[];
  canEdit: boolean;
  onAcknowledged: () => void;
}

export default function AdoptionNote({ projectId, sentences, canEdit, onAcknowledged }: Props) {
  const [workflows, setWorkflows] = useState<string[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<HumanError | null>(null);

  useEffect(() => {
    let cancelled = false;
    getOwnChecksApi(projectId)
      .then((found) => !cancelled && setWorkflows(found.workflows))
      .catch(() => !cancelled && setWorkflows(null));
    return () => {
      cancelled = true;
    };
  }, [projectId]);

  const acknowledge = async () => {
    setBusy(true);
    setError(null);
    try {
      await acknowledgeSetupApi(projectId);
      onAcknowledged();
    } catch (exc) {
      setError(humanizeApiError(exc, "Záznam sa nepodarilo potvrdiť"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section
      aria-label="Pri prevzatí projektu"
      className="mb-6 rounded-lg border border-[var(--color-border-default)] bg-[var(--color-surface)] px-4 py-3"
    >
      <h2 className="flex items-center gap-2 text-sm font-medium text-[var(--color-text-primary)]">
        <Info className="h-4 w-4 text-[var(--color-text-muted)]" aria-hidden="true" /> Pri prevzatí projektu
      </h2>
      <ul className="mt-1 list-disc space-y-0.5 pl-5 text-[12px] text-[var(--color-text-secondary)]">
        {sentences.map((sentence) => (
          <li key={sentence}>{sentence}</li>
        ))}
      </ul>
      {workflows !== null && (
        <p className="mt-2 text-[12px] text-[var(--color-text-secondary)]">
          {workflows.length > 0
            ? `Vlastné kontroly projektu na GitHube: ${workflows.join(", ")}.`
            : "Projekt nemá vlastné kontroly na GitHube (.github/workflows)."}
        </p>
      )}
      {canEdit && (
        <button
          type="button"
          onClick={() => void acknowledge()}
          disabled={busy}
          className="mt-3 inline-flex items-center gap-1.5 rounded-lg border border-[var(--color-border-default)] px-3 py-1.5 text-xs font-medium text-[var(--color-text-primary)] hover:bg-[var(--color-surface-hover)] disabled:opacity-50"
        >
          {busy && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
          Beriem na vedomie
        </button>
      )}
      <ErrorNote error={error} className="mt-2" />
    </section>
  );
}
