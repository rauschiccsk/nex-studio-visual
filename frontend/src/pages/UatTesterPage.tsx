import { useEffect, useState } from "react";

import DeployMatrixPage from "@/components/deploy/DeployMatrixPage";
import ErrorNote from "@/components/common/ErrorNote";
import { listProjectsApi } from "@/services/api/projects";
import { humanizeApiError, type HumanError } from "@/services/apiError";
import { useActiveContextStore } from "@/store/activeContextStore";
import type { ProjectRead } from "@/types";

/** DEV-769 — what a tester reads when no project runs in UAT. @internal — exported for its test. */
export const NOTHING_ON_UAT = "Teraz v UAT nebeží žiadny projekt — nie je čo skúšať.";

/**
 * DEV-769 — the one page of a „UAT tester“ account: the projects running in UAT, and the UAT tab of the one picked.
 *
 * The list is what the backend gives a tester — the projects with an installation running in UAT, not archived. The
 * pick is the same pinned project the cockpit's pages use, so the UAT tab opens on it as it does for the Manažér.
 */
export default function UatTesterPage() {
  const selected = useActiveContextStore((s) => s.selectedProject);
  const setSelected = useActiveContextStore((s) => s.setSelectedProject);
  const [projects, setProjects] = useState<ProjectRead[] | null>(null);
  const [error, setError] = useState<HumanError | null>(null);

  useEffect(() => {
    let live = true;
    listProjectsApi({ limit: 100 })
      .then((page) => live && setProjects(page.items))
      .catch((e) => live && setError(humanizeApiError(e, "Projekty v UAT sa nepodarilo načítať")));
    return () => {
      live = false;
    };
  }, []);

  // A project pinned earlier that no longer runs in UAT is not offered — the tab would only say it may not see it.
  const current = projects?.find((p) => p.slug === selected?.slug) ?? null;

  return (
    <div className="flex flex-col">
      <div className="flex flex-wrap items-center gap-2 border-b border-[var(--color-border-default)] px-6 py-3">
        <span className="text-xs font-medium text-[var(--color-text-secondary)]">Projekt v UAT</span>
        {projects?.map((p) => (
          <button
            key={p.slug}
            type="button"
            aria-pressed={current?.slug === p.slug}
            onClick={() => setSelected({ slug: p.slug, name: p.name })}
            className={`rounded-lg border px-3 py-1 text-xs font-medium ${
              current?.slug === p.slug
                ? "border-primary-600 bg-primary-600 text-white"
                : "border-[var(--color-border-default)] text-[var(--color-text-secondary)] hover:text-[var(--color-text-primary)]"
            }`}
          >
            {p.name}
          </button>
        ))}
        {projects === null && !error && <span className="text-xs text-[var(--color-text-muted)]">Načítavam…</span>}
        {projects?.length === 0 && <span className="text-xs text-[var(--color-text-muted)]">{NOTHING_ON_UAT}</span>}
      </div>
      <ErrorNote error={error} />
      {current ? (
        <DeployMatrixPage environment="uat" />
      ) : (
        projects &&
        projects.length > 0 && (
          <p className="px-6 py-4 text-sm text-[var(--color-text-secondary)]">Vyber projekt, ktorý ideš skúšať.</p>
        )
      )}
    </div>
  );
}
