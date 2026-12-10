/**
 * Rozpracované (DEV-537) — every open version of the person's projects in one strip above every screen, with a light
 * for its state; one click switches this window to that build. The ones waiting on the person are counted whichever
 * build the window shows. 28.11.2026 the Director ran builds side by side under three accounts, because the cockpit
 * showed one build and lit the „čaká na teba“ dot for that one alone: „…kokpit bude schopný robiť vývoj paralelne.
 * Chcel by som aby prepínanie medzi vetvami bolo jednoduché prehľadné a intuitívne.“
 */
import ProjectBadge from "@/components/project/ProjectBadge";
import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";

import { PHASE_LABELS, type BuildPhase } from "@/components/cockpit/labels";
import { useOpenVersionCockpit } from "@/hooks/useOpenVersionCockpit";
import { listJourneysApi, type Journey } from "@/services/api/journeys";
import { getStandingApi, type OpenVersionStanding, type ProjectStanding, type UatTestStanding } from "@/services/api/standing";
import { rememberWalkthrough } from "@/lib/uatWalkthroughMemory";
import { useActiveContextStore } from "@/store/activeContextStore";
import { useJourneyStore } from "@/store/journeyStore";

/** How often the strip asks where the builds stand — and at once when the window comes back to the front. */
const STRIP_POLL_MS = 15000;

type Light = { label: string; dot: string };
const LIGHTS: Record<string, Light> = {
  agent_working: { label: "agent pracuje", dot: "bg-[var(--color-status-success)]" },
  awaiting_manazer: { label: "čaká na teba", dot: "bg-[var(--color-status-warning)]" },
  blocked: { label: "zastavená", dot: "bg-[var(--color-status-error)]" },
  paused: { label: "pozastavená", dot: "bg-[var(--color-text-muted)]" },
};
/** DEV-571: a build waiting on another project's version — nothing for the person to press, so not „čaká na teba“. */
const waitsOn = (project: string): Light => ({ label: `čaká na ${project}`, dot: "bg-[var(--color-status-info)]" });
/** DEV-663: a build waiting for its checks on GitHub — the cockpit goes on by itself, so not „čaká na teba“ either. */
const WAITS_ON_CHECKS: Light = { label: "čaká na GitHub", dot: "bg-[var(--color-status-info)]" };
/** Whom the build waits on, when it is not a person. */
const waitsOnNoPerson = (version: OpenVersionStanding): Light | null =>
  version.waits_on ? waitsOn(version.waits_on) : version.waits_on_checks ? WAITS_ON_CHECKS : null;
/** The states in which the build waits on the person — counted in „čaká na teba“. */
const WAITS_ON_PERSON = new Set(["awaiting_manazer", "blocked"]);

interface Chip {
  project: ProjectStanding;
  version: OpenVersionStanding;
}

/** DEV-699: when the version was founded, as a number to sort by — unknown (an older server) sorts first. */
function foundedAt(version: OpenVersionStanding): number {
  return version.created_at ? Date.parse(version.created_at) : 0;
}

export default function OpenVersionsStrip() {
  const [chips, setChips] = useState<Chip[]>([]);
  // DEV-694: the UAT tests begun and not finished — the strip leads back to them.
  const [tests, setTests] = useState<UatTestStanding[]>([]);
  // DEV-538: Sprievodca's journeys that are no version yet (an idea, a change before its new version).
  const [journeys, setJourneys] = useState<Journey[]>([]);
  const selectedVersion = useActiveContextStore((s) => s.selectedVersion);
  const setSelectedProject = useActiveContextStore((s) => s.setSelectedProject);
  const activeJourney = useJourneyStore((s) => s.activeId);
  const follow = useJourneyStore((s) => s.follow);
  const openVersion = useOpenVersionCockpit();
  const navigate = useNavigate();

  const read = useCallback(() => {
    getStandingApi()
      .then((standing) => {
        setTests(standing.uat_tests ?? []);
        setChips(
          standing.projects
            .flatMap((project) => project.open_versions.map((version) => ({ project, version })))
            // DEV-699: in the order the versions were founded — a change of state moves nothing (a stable sort keeps the
            // standing's order where the time is not known). Director: „…nech zostáva v takom poradí v akom boli vytvorené.“
            .sort((a, b) => foundedAt(a.version) - foundedAt(b.version)),
        );
      })
      .catch(() => undefined);
    listJourneysApi()
      .then(setJourneys)
      .catch(() => undefined);
  }, []);

  const openJourney = (journey: Journey) => {
    follow(journey);
    const target = journey.target;
    if (!target) return;
    if (target.project_slug && target.project_name) setSelectedProject({ slug: target.project_slug, name: target.project_name });
    navigate(target.path);
  };
  const ofVersion = (versionId: string) => journeys.find((journey) => journey.version_id === versionId);
  const early = journeys.filter((journey) => !journey.version_id);

  useEffect(() => {
    read();
    const timer = window.setInterval(read, STRIP_POLL_MS);
    window.addEventListener("focus", read);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("focus", read);
    };
  }, [read]);

  const openTest = (test: UatTestStanding) => {
    rememberWalkthrough(test.project_slug, test.customer_id);
    setSelectedProject({ slug: test.project_slug, name: test.project_name });
    navigate("/uat");
  };

  if (chips.length === 0 && early.length === 0 && tests.length === 0) return null;
  const waiting = chips.filter(
    (chip) => WAITS_ON_PERSON.has(chip.version.status) && !waitsOnNoPerson(chip.version),
  ).length;

  return (
    <nav
      aria-label="Rozpracované verzie"
      data-scroll-x
      className="sticky top-0 z-20 flex items-center gap-2 overflow-x-auto border-b border-[var(--color-border-default)] bg-[var(--color-surface)] px-4 py-2"
    >
      <span className="shrink-0 text-[11px] font-semibold uppercase tracking-widest text-[var(--color-role-heading,var(--color-text-muted))]">
        Rozpracované
      </span>
      {chips.map(({ project, version }) => {
        const light = waitsOnNoPerson(version) ?? LIGHTS[version.status] ?? { label: version.status, dot: "bg-[var(--color-text-muted)]" };
        const active = selectedVersion?.versionId === version.version_id;
        return (
          <button
            key={version.version_id}
            type="button"
            aria-current={active ? "true" : undefined}
            onClick={() => {
              const journey = ofVersion(version.version_id);
              if (journey) follow(journey);
              void openVersion(version.version_id, { slug: project.slug, name: project.name });
            }}
            className={`flex shrink-0 items-center gap-2 rounded-lg border px-3 py-1.5 text-left ${
              active
                ? "border-primary-600 bg-primary-600/10"
                : "border-[var(--color-border-default)] bg-[var(--color-canvas)] hover:bg-[var(--color-surface-hover)]"
            }`}
          >
            <span className={`h-2.5 w-2.5 shrink-0 rounded-full ${light.dot}`} aria-hidden="true" />
            <span className="flex flex-col leading-tight">
              <span className="whitespace-nowrap text-xs font-semibold text-[var(--color-text-primary)]">
                <ProjectBadge slug={project.slug} name={project.name} size="xs" className="mr-1 align-middle" />
                <span className="text-[var(--color-role-name,currentColor)]">{project.name}</span> <span className="text-[var(--color-role-version,currentColor)]">{version.version_number}</span>
              </span>
              <span className="whitespace-nowrap text-[11px] text-[var(--color-text-secondary)]">
                {PHASE_LABELS[version.stage as BuildPhase] ?? version.stage} · {light.label}
              </span>
            </span>
          </button>
        );
      })}
      {early.map((journey) => (
        <button
          key={journey.id}
          type="button"
          aria-current={activeJourney === journey.id ? "true" : undefined}
          onClick={() => openJourney(journey)}
          className={`flex shrink-0 items-center gap-2 rounded-lg border border-dashed px-3 py-1.5 text-left ${
            activeJourney === journey.id
              ? "border-primary-600 bg-primary-600/10"
              : "border-[var(--color-border-default)] bg-[var(--color-canvas)] hover:bg-[var(--color-surface-hover)]"
          }`}
        >
          <span className="h-2.5 w-2.5 shrink-0 rounded-full bg-[var(--color-text-muted)]" aria-hidden="true" />
          <span className="flex flex-col leading-tight">
            <span className="whitespace-nowrap text-xs font-semibold text-[var(--color-text-primary)]">{journey.title}</span>
            <span className="whitespace-nowrap text-[11px] text-[var(--color-text-secondary)]">
              {journey.steps.find((step) => step.state === "current")?.label ?? ""} · rozpracovaný
            </span>
          </span>
        </button>
      ))}
      {tests.map((test) => (
        <button
          key={`${test.project_slug}:${test.customer_id}`}
          type="button"
          onClick={() => openTest(test)}
          className="flex shrink-0 items-center gap-2 rounded-lg border border-dashed border-[var(--color-border-default)] bg-[var(--color-canvas)] px-3 py-1.5 text-left hover:bg-[var(--color-surface-hover)]"
        >
          <span className="h-2.5 w-2.5 shrink-0 rounded-full bg-[var(--color-status-info)]" aria-hidden="true" />
          <span className="flex flex-col leading-tight">
            <span className="whitespace-nowrap text-xs font-semibold text-[var(--color-text-primary)]">
              <ProjectBadge slug={test.project_slug} name={test.project_name} size="xs" className="mr-1 align-middle" />
              <span className="text-[var(--color-role-name,currentColor)]">{test.project_name}</span> <span className="text-[var(--color-role-version,currentColor)]">{test.version_number}</span>
            </span>
            <span className="whitespace-nowrap text-[11px] text-[var(--color-text-secondary)]">
              Skúška {test.customer_name} · otestované {test.tested} z {test.total}
            </span>
          </span>
        </button>
      ))}
      <span className="flex-1" />
      {waiting > 0 && (
        <span
          role="status"
          className="flex shrink-0 items-center gap-1.5 rounded-full bg-[var(--color-state-warning-bg)] px-2.5 py-1 text-xs font-semibold text-[var(--color-state-warning-fg)]"
        >
          <span className="h-2 w-2 rounded-full bg-[var(--color-status-warning)]" aria-hidden="true" />
          {waiting} čaká na teba
        </span>
      )}
    </nav>
  );
}
