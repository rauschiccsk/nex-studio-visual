import { useOpenVersionCockpit } from "@/hooks/useOpenVersionCockpit";
import { tabLine } from "@/lib/stripTab";
import { useStripStore } from "@/store/stripStore";

interface Props {
  projectSlug: string;
  projectName: string;
  versionId: string;
  versionNumber: string;
}

/**
 * DEV-1100 — Riadiace centrum names the version it shows; when the project stands at another version — the one its tab
 * in the strip „Rozpracované“ leads to — it says which and at what step, as the tab says it, and opens it with one
 * click. The shown version keeps its own buttons, and the window keeps its own choice of version (DEV-537).
 *
 * 30.12.2026 the Director, the fast fix NEX Finance 0.7.2 at work while the window showed the finished 0.7.1 with
 * „Prejsť na nasadenie“: „Beží rýchla oprava 0.7.2 ale je tam aktívne tlačidlo Prejsť na nasadenie, v bočnom panely
 * ukazuje, že vybratá verzia je 0.7.1“.
 */
export default function ShownVersionBar({ projectSlug, projectName, versionId, versionNumber }: Props) {
  const tab = useStripStore((s) => s.tabs.find((t) => t.project_slug === projectSlug) ?? null);
  const openVersion = useOpenVersionCockpit();
  const elsewhere = tab !== null && tab.version_id !== versionId ? tab : null;

  return (
    <div className="border-b border-[var(--color-border-default)] px-4 py-1.5 text-xs">
      <p className="text-[var(--color-text-secondary)]">
        Verzia <span className="font-medium text-[var(--color-text-primary)]">{`${projectName} ${versionNumber}`}</span>
      </p>
      {elsewhere && (
        <div
          role="status"
          className="mt-1 flex flex-wrap items-center gap-2 rounded border border-[var(--color-state-warning-fg)]/40 bg-[var(--color-state-warning-bg)] px-2 py-1 text-[var(--color-state-warning-fg)]"
        >
          <span>{`Projekt práve stojí na verzii ${elsewhere.version_number} — ${tabLine(elsewhere)}.`}</span>
          <button
            type="button"
            onClick={() => void openVersion(elsewhere.version_id)}
            className="rounded bg-primary-600 px-2 py-0.5 font-medium text-white hover:bg-primary-500"
          >
            {`Otvoriť ${elsewhere.version_number}`}
          </button>
        </div>
      )}
    </div>
  );
}
