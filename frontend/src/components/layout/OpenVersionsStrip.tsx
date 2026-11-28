/**
 * Rozpracované (DEV-537) — every open version of the person's projects in one strip above every screen, with a light
 * for its state; one click switches this window to that build. The ones waiting on the person are counted whichever
 * build the window shows. 28.11.2026 the Director ran builds side by side under three accounts, because the cockpit
 * showed one build and lit the „čaká na teba“ dot for that one alone: „…kokpit bude schopný robiť vývoj paralelne.
 * Chcel by som aby prepínanie medzi vetvami bolo jednoduché prehľadné a intuitívne.“
 */
import { useCallback, useEffect, useState } from "react";

import { PHASE_LABELS, type BuildPhase } from "@/components/cockpit/labels";
import { useOpenVersionCockpit } from "@/hooks/useOpenVersionCockpit";
import { getStandingApi, type OpenVersionStanding, type ProjectStanding } from "@/services/api/standing";
import { useActiveContextStore } from "@/store/activeContextStore";

/** How often the strip asks where the builds stand — and at once when the window comes back to the front. */
export const STRIP_POLL_MS = 15000;

type Light = { label: string; dot: string };
const LIGHTS: Record<string, Light> = {
  agent_working: { label: "agent pracuje", dot: "bg-green-600" },
  awaiting_manazer: { label: "čaká na teba", dot: "bg-amber-500" },
  blocked: { label: "zastavená", dot: "bg-red-600" },
  paused: { label: "pozastavená", dot: "bg-slate-400" },
};
/** The states in which the build waits on the person — counted in „čaká na teba“. */
const WAITS_ON_PERSON = new Set(["awaiting_manazer", "blocked"]);

interface Chip {
  project: ProjectStanding;
  version: OpenVersionStanding;
}

export default function OpenVersionsStrip() {
  const [chips, setChips] = useState<Chip[]>([]);
  const selectedVersion = useActiveContextStore((s) => s.selectedVersion);
  const openVersion = useOpenVersionCockpit();

  const read = useCallback(() => {
    getStandingApi()
      .then((standing) =>
        setChips(standing.projects.flatMap((project) => project.open_versions.map((version) => ({ project, version })))),
      )
      .catch(() => undefined);
  }, []);

  useEffect(() => {
    read();
    const timer = window.setInterval(read, STRIP_POLL_MS);
    window.addEventListener("focus", read);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("focus", read);
    };
  }, [read]);

  if (chips.length === 0) return null;
  const waiting = chips.filter((chip) => WAITS_ON_PERSON.has(chip.version.status)).length;

  return (
    <nav
      aria-label="Rozpracované verzie"
      className="sticky top-0 z-20 flex items-center gap-2 overflow-x-auto border-b border-[var(--color-border-default)] bg-[var(--color-surface)] px-4 py-2"
    >
      <span className="shrink-0 text-[11px] font-semibold uppercase tracking-widest text-[var(--color-text-muted)]">
        Rozpracované
      </span>
      {chips.map(({ project, version }) => {
        const light = LIGHTS[version.status] ?? { label: version.status, dot: "bg-slate-400" };
        const active = selectedVersion?.versionId === version.version_id;
        return (
          <button
            key={version.version_id}
            type="button"
            aria-current={active ? "true" : undefined}
            onClick={() => void openVersion(version.version_id, { slug: project.slug, name: project.name })}
            className={`flex shrink-0 items-center gap-2 rounded-lg border px-3 py-1.5 text-left ${
              active
                ? "border-primary-600 bg-primary-600/10"
                : "border-[var(--color-border-default)] bg-[var(--color-canvas)] hover:bg-[var(--color-surface-hover)]"
            }`}
          >
            <span className={`h-2.5 w-2.5 shrink-0 rounded-full ${light.dot}`} aria-hidden="true" />
            <span className="flex flex-col leading-tight">
              <span className="whitespace-nowrap text-xs font-semibold text-[var(--color-text-primary)]">
                {project.name} {version.version_number}
              </span>
              <span className="whitespace-nowrap text-[11px] text-[var(--color-text-secondary)]">
                {PHASE_LABELS[version.stage as BuildPhase] ?? version.stage} · {light.label}
              </span>
            </span>
          </button>
        );
      })}
      <span className="flex-1" />
      {waiting > 0 && (
        <span
          role="status"
          className="flex shrink-0 items-center gap-1.5 rounded-full bg-amber-500/15 px-2.5 py-1 text-xs font-semibold text-[var(--color-state-warning-fg)]"
        >
          <span className="h-2 w-2 rounded-full bg-amber-500" aria-hidden="true" />
          {waiting} čaká na teba
        </span>
      )}
    </nav>
  );
}
