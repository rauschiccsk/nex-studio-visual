// DEV-703 — a project that will not be developed for a long time is archived, and brought back with one click.
// 09.12.2026 the Director: „…aby sa dali označiť aplikácie, ktoré dlhšiu dobu nebudeme vyvíjať. … aby zbytočne
// neskomplikovali nás zoznam aplikácii…“ Archived = not developed, not switched off: the owner stays, the installations
// keep running; nothing is built on it until it is brought back. Greyed with the reason while an agent works on it or
// one of its installations is being deployed.
import { useEffect, useState } from "react";
import { Archive, ArchiveRestore } from "lucide-react";
import {
  archiveProjectApi,
  getProjectArchiveApi,
  restoreProjectApi,
  type ProjectArchiveState,
} from "@/services/api/projects";
import { humanizeApiError } from "@/services/apiError";
import { ARCHIVE_WHAT_HAPPENS, ARCHIVED_NOTE } from "@/lib/projectArchive";

interface Props {
  projectId: string;
  projectName: string;
  /** Called with the project's new status after it was archived or brought back. */
  onChanged: (status: "active" | "archived") => void;
}

export default function ProjectArchiveControl({ projectId, projectName, onChanged }: Props) {
  const [state, setState] = useState<ProjectArchiveState | null>(null);
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    getProjectArchiveApi(projectId)
      .then((found) => live && setState(found))
      .catch((e: unknown) => live && setError(humanizeApiError(e, "Stav archívu sa nepodarilo načítať").message));
    return () => {
      live = false;
    };
  }, [projectId]);

  const act = async (archive: boolean) => {
    setBusy(true);
    setError(null);
    try {
      const next = archive ? await archiveProjectApi(projectId) : await restoreProjectApi(projectId);
      setState(next);
      setAsking(false);
      onChanged(next.archived ? "archived" : "active");
    } catch (e: unknown) {
      setError(
        humanizeApiError(e, archive ? "Projekt sa nepodarilo archivovať" : "Projekt sa nepodarilo vrátiť").message,
      );
    } finally {
      setBusy(false);
    }
  };

  if (state === null) {
    return error ? <p className="text-xs text-[var(--color-state-error-fg)] mb-4">{error}</p> : null;
  }

  if (state.archived) {
    return (
      <section
        aria-label="Archív"
        className="mb-6 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[var(--color-border-default)] bg-[var(--color-surface)] p-4"
      >
        <p className="text-sm text-[var(--color-text-secondary)]">{ARCHIVED_NOTE}</p>
        <button
          type="button"
          disabled={busy}
          onClick={() => void act(false)}
          className="inline-flex items-center gap-1.5 rounded-lg bg-primary-600 px-3 py-1.5 text-sm font-medium text-white transition-colors hover:bg-primary-500 disabled:cursor-not-allowed disabled:opacity-50"
        >
          <ArchiveRestore className="h-4 w-4" aria-hidden="true" />
          Vrátiť z archívu
        </button>
        {error && <p className="w-full text-xs text-[var(--color-state-error-fg)]">{error}</p>}
      </section>
    );
  }

  return (
    <section aria-label="Archív" className="mb-6">
      {!asking && (
        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            disabled={busy || state.refusal !== null}
            title={state.refusal ?? undefined}
            onClick={() => setAsking(true)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--color-border-strong)] px-3 py-1.5 text-sm font-medium text-[var(--color-text-secondary)] transition-colors hover:text-[var(--color-text-primary)] disabled:cursor-not-allowed disabled:opacity-50"
          >
            <Archive className="h-4 w-4" aria-hidden="true" />
            Archivovať
          </button>
          {state.refusal && <p className="text-xs text-[var(--color-text-muted)]">{state.refusal}</p>}
        </div>
      )}
      {asking && (
        <div
          role="alertdialog"
          aria-label="Archivovať projekt"
          className="flex flex-col gap-3 rounded-xl border border-[var(--color-border-strong)] bg-[var(--color-surface)] p-4"
        >
          <p className="text-sm font-semibold text-[var(--color-text-primary)]">Archivovať projekt {projectName}?</p>
          <p className="text-sm text-[var(--color-text-secondary)]">{ARCHIVE_WHAT_HAPPENS}</p>
          <div className="flex gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={() => void act(true)}
              className="rounded-lg bg-primary-600 px-3 py-1.5 text-sm font-medium text-white transition-colors hover:bg-primary-500 disabled:cursor-not-allowed disabled:opacity-50"
            >
              Archivovať
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => setAsking(false)}
              className="rounded-lg border border-[var(--color-border-strong)] px-3 py-1.5 text-sm text-[var(--color-text-secondary)]"
            >
              Zrušiť
            </button>
          </div>
        </div>
      )}
      {error && <p className="mt-2 text-xs text-[var(--color-state-error-fg)]">{error}</p>}
    </section>
  );
}
