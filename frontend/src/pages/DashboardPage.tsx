import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { listProjectsApi } from "@/services/api/projects";
import type { ProjectRead } from "@/types";
import ErrorNote from "@/components/common/ErrorNote";
import { InstallButton } from "@/pwa/InstallButton";
import { humanizeApiError, type HumanError } from "@/services/apiError";
import WhereWeStand from "@/components/dashboard/WhereWeStand";
import JourneyStart from "@/components/journey/JourneyStart";

const SLUG_COLORS = [
  "bg-primary-600/20 border-primary-600/30 text-primary-700 dark:text-primary-400",
  "bg-[var(--color-category-1-solid)]/20 border-[var(--color-category-1-solid)]/30 text-[var(--color-category-1)]",
  "bg-[var(--color-category-2-solid)]/20 border-[var(--color-category-2-solid)]/30 text-[var(--color-category-2)]",
  "bg-[var(--color-category-3-solid)]/20 border-[var(--color-category-3-solid)]/30 text-[var(--color-category-3)]",
  "bg-[var(--color-category-4-solid)]/20 border-[var(--color-category-4-solid)]/30 text-[var(--color-category-4)]",
  "bg-[var(--color-category-5-solid)]/20 border-[var(--color-category-5-solid)]/30 text-[var(--color-category-5)]",
];

function slugInitials(slug: string): string {
  return slug
    .split("-")
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0]?.toUpperCase() ?? "")
    .join("");
}

interface ProjectCardProps {
  project: ProjectRead;
  index: number;
  onOpen: () => void;
}

function ProjectCard({ project, index, onOpen }: ProjectCardProps) {
  const color = SLUG_COLORS[index % SLUG_COLORS.length];
  const initials = slugInitials(project.slug);

  return (
    <div className="rounded-xl border border-[var(--color-border-default)] bg-[var(--color-canvas)] p-4 hover:border-[var(--color-border-default)] transition-colors">
      <div className="flex items-start justify-between mb-3">
        <div>
          <div className="flex items-center gap-2">
            <span className="text-sm font-semibold text-[var(--color-role-name,var(--color-text-primary))]">{project.name}</span>
          </div>
          <div className="text-xs text-[var(--color-role-code,var(--color-text-muted))] font-mono mt-0.5">
            {project.repo_url || project.slug}
          </div>
        </div>
        <div className={`w-8 h-8 rounded-lg border flex items-center justify-center font-bold text-xs shrink-0 ${color}`}>
          {initials}
        </div>
      </div>

      {/* Audit Theme 6 (honesty): the fake "— · —" / "—%" progress bar + "— verzií" placeholders (never wired)
          read as broken data. Removed — an honest card shows the real name/repo + Otvoriť, nothing fabricated. */}
      <div className="flex items-center justify-end">
        <button
          onClick={onOpen}
          className="text-[10px] text-primary-700 dark:text-primary-400 hover:text-primary-300 transition-colors"
        >
          → Otvoriť
        </button>
      </div>
    </div>
  );
}

export default function DashboardPage() {
  const navigate = useNavigate();
  const [projects, setProjects] = useState<ProjectRead[]>([]);
  const [loading, setLoading] = useState(true);
  // A failed load is NOT an empty list. The catch was `() => {}`, so an unreachable backend, an
  // expired session or a 500 all rendered "Žiadne projekty — Vytvor prvý projekt" on the landing
  // page: the cockpit telling the Manager his projects do not exist.
  const [loadError, setLoadError] = useState<HumanError | null>(null);

  useEffect(() => {
    let cancelled = false;
    listProjectsApi({ limit: 6, status: "active" })
      .then((res) => { if (!cancelled) { setProjects(res.items); setLoadError(null); } })
      .catch((err: unknown) => { if (!cancelled) setLoadError(humanizeApiError(err, "Projekty sa nepodarilo načítať")); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, []);

  return (
    <div className="p-6">
      {/* DEV-21: the cockpit as an app in its own window — offered on the start page, the NEX Manager pattern. The
          button hides itself once the cockpit runs installed; its hint says why when the browser cannot install. */}
      <div className="mb-6 flex justify-end">
        <InstallButton appName="NEX Studio Visual" />
      </div>
      {/* DEV-538: the two journeys of Sprievodca — a new application, a change of one. */}
      <JourneyStart projects={projects} />
      {/* DEV-150: where every project's development stands and how to carry on — before the list of projects. */}
      <WhereWeStand />
      {/* My Projects */}
      <div className="mb-8">
        <div className="flex items-center justify-between mb-3">
          <h2 className="text-xs font-semibold text-[var(--color-role-heading,var(--color-text-muted))] uppercase tracking-widest">
            Moje projekty
          </h2>
          <button
            onClick={() => navigate("/projects/new")}
            className="flex items-center gap-1.5 text-xs text-primary-700 dark:text-primary-400 hover:text-primary-300 font-medium transition-colors"
          >
            <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 4v16m8-8H4" />
            </svg>
            Nový projekt
          </button>
        </div>

        {loading ? (
          <div className="flex justify-center py-10 text-[var(--color-text-muted)] text-sm">Načítavam…</div>
        ) : loadError ? (
          <div className="rounded-xl border border-dashed border-[var(--color-border-default)] p-10 text-center">
            <ErrorNote error={loadError} />
            <p className="mt-2 text-xs text-[var(--color-text-muted)]">
              Toto neznamená, že projekty neexistujú — nepodarilo sa ich načítať.
            </p>
          </div>
        ) : projects.length === 0 ? (
          <div className="rounded-xl border border-dashed border-[var(--color-border-default)] p-10 text-center">
            <div className="w-10 h-10 rounded-xl bg-[var(--color-surface)] flex items-center justify-center mx-auto mb-3">
              <svg className="w-5 h-5 text-[var(--color-text-muted)]" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M3 7v10a2 2 0 002 2h14a2 2 0 002-2V9a2 2 0 00-2-2h-6l-2-2H5a2 2 0 00-2 2z" />
              </svg>
            </div>
            <p className="text-sm text-[var(--color-text-muted)] mb-1">Žiadne projekty</p>
            <p className="text-xs text-[var(--color-text-muted)]">Vytvor prvý projekt a začni pracovať v NEX Studio Visual.</p>
            <button
              onClick={() => navigate("/projects/new")}
              className="mt-4 inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-white bg-primary-600 hover:bg-primary-500 rounded-lg transition-colors"
            >
              <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 4v16m8-8H4" />
              </svg>
              Nový projekt
            </button>
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
            {projects.map((p, i) => (
              <ProjectCard
                key={p.id}
                project={p}
                index={i}
                onOpen={() => navigate(`/projects/${p.slug}`)}
              />
            ))}
            {/* Add new card */}
            <button
              onClick={() => navigate("/projects/new")}
              className="rounded-xl border border-dashed border-[var(--color-border-default)] bg-transparent p-4 hover:border-primary-500/50 transition-all flex flex-col items-center justify-center min-h-[140px] gap-2"
            >
              <div className="w-9 h-9 rounded-full border-2 border-dashed border-[var(--color-border-strong)] flex items-center justify-center">
                <svg className="w-4 h-4 text-[var(--color-text-muted)]" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 4v16m8-8H4" />
                </svg>
              </div>
              <span className="text-xs text-[var(--color-text-muted)]">Nový projekt</span>
            </button>
          </div>
        )}
      </div>
      {/* Audit Theme 6: the permanent "Pokračuj v práci — Dostupné po pridaní verzie a spustení pipeline"
          placeholder (never wired, jargon "pipeline") is removed rather than shown as a dead coming-soon panel. */}
    </div>
  );
}
