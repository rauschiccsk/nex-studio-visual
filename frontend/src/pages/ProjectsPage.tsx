// DEV-716, DEV-717 — Projekty as a board of cards in columns of their real state, or a dense list; the search and the
// filters work on both and are remembered. 10.12.2026 the Director: „…všetko je vysypané do jedného zoznamu. … Mohli by
// sme mať projekty zobrazané ako karty v PLANE a mohli by sme mať stĺpce. … Karty projektu chcem mať farebné prehľadné…“
import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { HardDriveDownload, Lightbulb } from "lucide-react";
import { SETTINGS } from "@/config/settings";
import AdoptProjectDialog from "@/components/project/AdoptProjectDialog";
import DeletedProjectNotice from "@/components/project/DeletedProjectNotice";
import ProjectBoard from "@/components/projects/ProjectBoard";
import ProjectList from "@/components/projects/ProjectList";
import ProjectsToolbar from "@/components/projects/ProjectsToolbar";
import type { CardActions } from "@/components/projects/ProjectCard";
import { useInstallationStatuses } from "@/hooks/useInstallationStatuses";
import { useOpenVersionCockpit } from "@/hooks/useOpenVersionCockpit";
import { useProjectsView } from "@/hooks/useProjectsView";
import { ARCHIVE_WHAT_HAPPENS } from "@/lib/projectArchive";
import { choices, matches, waitsOnMe } from "@/lib/projectBoard";
import { archiveProjectApi, restoreProjectApi } from "@/services/api/projects";
import {
  getProjectBoardApi,
  getProjectBoardExtrasApi,
  type BoardCard,
  type BoardColumn,
} from "@/services/api/projectBoard";
import { humanizeApiError } from "@/services/apiError";
import { listVersions } from "@/services/api/versions";
import { useActiveContextStore } from "@/store/activeContextStore";
import type { Version } from "@/types/version";

/** Pick a sensible default verzia for a freshly pinned projekt (Director directive 2026-05-14): the active one, else
 *  the newest; none when the project has no versions yet. */
async function pickDefaultVersion(projectId: string): Promise<Version | null> {
  try {
    const versions = await listVersions(projectId);
    return versions.find((v) => v.status === "active") ?? versions[0] ?? null;
  } catch {
    return null;
  }
}

export default function ProjectsPage() {
  const navigate = useNavigate();
  const openVersion = useOpenVersionCockpit();
  const [cards, setCards] = useState<BoardCard[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [adoptOpen, setAdoptOpen] = useState(false);
  const [view, setView] = useProjectsView();
  const [asking, setAsking] = useState<BoardCard | null>(null);
  const [archiveError, setArchiveError] = useState("");
  const selectedProject = useActiveContextStore((s) => s.selectedProject);
  const setSelectedProject = useActiveContextStore((s) => s.setSelectedProject);
  const setSelectedVersion = useActiveContextStore((s) => s.setSelectedVersion);

  const load = useCallback(() => {
    return getProjectBoardApi()
      .then((found) => {
        setCards(found);
        setError("");
        // DEV-724: the cards are on the screen at once; what only GitHub and Plane know fills in when they answer —
        // the board waited 9.8 s for Plane before. Silent services leave the cards as they are.
        getProjectBoardExtrasApi()
          .then((extras) => {
            const by = new Map(extras.map((e) => [e.project_id, e]));
            setCards((now) =>
              now.map((c) => {
                const extra = by.get(c.project_id);
                return extra ? { ...c, kit_latest: extra.kit_latest, tickets: extra.tickets } : c;
              }),
            );
          })
          .catch(() => undefined);
      })
      .catch(() => setError("Nepodarilo sa načítať projekty."))
      .finally(() => setLoading(false));
  }, []);
  useEffect(() => {
    void load();
  }, [load]);

  const shown = cards.filter((c) => matches(c, view.filters));
  const targets = shown.flatMap((c) => (c.installations ?? []).map((i) => [i.customer_id, i.environment] as const));
  const statuses = useInstallationStatuses(loading ? null : targets, SETTINGS.INSTALLATION_STATUS_CONCURRENCY);

  const pin = (card: BoardCard) => {
    if (selectedProject?.slug === card.slug) {
      setSelectedProject(null);
      return;
    }
    setSelectedProject({ slug: card.slug, name: card.name });
    void pickDefaultVersion(card.project_id).then((v) => {
      if (v) setSelectedVersion({ versionId: v.id, versionNumber: v.version_number });
    });
  };

  const archiveOrRestore = async (card: BoardCard, archive: boolean) => {
    setArchiveError("");
    try {
      if (archive) await archiveProjectApi(card.project_id);
      else await restoreProjectApi(card.project_id);
      setAsking(null);
      await load();
    } catch (e: unknown) {
      setArchiveError(humanizeApiError(e, archive ? "Projekt sa nepodarilo archivovať" : "Projekt sa nepodarilo vrátiť").message);
    }
  };
  // Into the archive the person is asked once more; back from it at once.
  const moveToArchive = (card: BoardCard, archive: boolean) => {
    if (archive) setAsking(card);
    else void archiveOrRestore(card, false);
  };

  const actionsOf = (card: BoardCard): CardActions => {
    const build = card.open_versions?.[0];
    const hasUat = (card.installations ?? []).some((i) => i.environment === "uat");
    return {
      onOpen: () => navigate(`/projects/${card.slug}`),
      onControlCenter: build ? () => void openVersion(build.version_id, { slug: card.slug, name: card.name }) : undefined,
      onNewVersion: card.column === "archived" ? undefined : () => navigate(`/projects/${card.slug}/versions/new`),
      onUat: hasUat
        ? () => {
            setSelectedProject({ slug: card.slug, name: card.name });
            navigate("/uat");
          }
        : undefined,
      onPin: () => pin(card),
      pinned: selectedProject?.slug === card.slug,
      onArchive: () => moveToArchive(card, card.column !== "archived"),
    };
  };

  const fold = (column: BoardColumn) =>
    setView({ folded: view.folded.includes(column) ? view.folded.filter((c) => c !== column) : [...view.folded, column] });

  return (
    <div className="p-6">
      {/* DEV-342: what deleting a project did — the idea back in Nápady, the GitHub repository, what stayed. */}
      <DeletedProjectNotice />
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-2 mb-6">
        <h1 className="text-lg font-bold text-[var(--color-text-primary)]">Projekty</h1>
        <div className="flex flex-wrap items-center justify-end gap-2">
        {/* ICCINT-85: prevzatie existujúceho projektu je INÁ úloha než zakladanie nového, a preto má
            vlastné tlačidlo. Robiť ho formulárom pre zakladanie znamenalo ručne prepisovať porty,
            repozitár a typ — a keď sa manažér pomýlil, evidencia začala tvrdiť niečo iné než disk. */}
        <button
          aria-haspopup="dialog"
          onClick={() => setAdoptOpen(true)}
          className="flex items-center gap-1.5 border border-[var(--color-border-strong)] text-[var(--color-text-secondary)] hover:text-[var(--color-text-primary)] text-sm font-medium px-3 py-1.5 rounded-lg transition-colors"
        >
          <HardDriveDownload className="w-4 h-4" aria-hidden="true" />
          Prevziať existujúci
        </button>
        {/* DEV-318: a new idea is talked over with the Projektant first (DEV-343) — its brief prefills Nový projekt. */}
        <button
          onClick={() => navigate("/projektant")}
          className="flex items-center gap-1.5 border border-[var(--color-border-strong)] text-[var(--color-text-secondary)] hover:text-[var(--color-text-primary)] text-sm font-medium px-3 py-1.5 rounded-lg transition-colors"
        >
          <Lightbulb className="w-4 h-4" aria-hidden="true" />
          Navrhnúť s Projektantom
        </button>
        <button
          onClick={() => navigate("/projects/new")}
          className="flex items-center gap-1.5 bg-primary-600 hover:bg-primary-500 text-white text-sm font-medium px-3 py-1.5 rounded-lg transition-colors"
        >
          <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 4v16m8-8H4" />
          </svg>
          Nový projekt
        </button>
        </div>
      </div>

      <AdoptProjectDialog
        open={adoptOpen}
        onClose={() => setAdoptOpen(false)}
        onAdopted={(slug) => {
          setAdoptOpen(false);
          navigate(`/projects/${slug}`);
        }}
      />

      {/* States */}
      {loading && (
        <div className="flex items-center justify-center py-16 text-[var(--color-text-muted)] text-sm gap-2">
          <svg className="w-4 h-4 animate-spin" fill="none" viewBox="0 0 24 24">
            <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
            <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z" />
          </svg>
          Načítavam…
        </div>
      )}

      {error && !loading && (
        <div className="rounded-lg bg-[var(--color-state-error-bg)] border border-[var(--color-state-error-bg)] p-4 text-sm text-[var(--color-state-error-fg)]">
          {error}
        </div>
      )}

      {!loading && !error && cards.length === 0 && (
        <div className="rounded-xl border border-dashed border-[var(--color-border-default)] p-10 text-center">
          <div className="w-10 h-10 rounded-xl bg-[var(--color-surface)] flex items-center justify-center mx-auto mb-3">
            <svg className="w-5 h-5 text-[var(--color-text-muted)]" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M3 7v10a2 2 0 002 2h14a2 2 0 002-2V9a2 2 0 00-2-2h-6l-2-2H5a2 2 0 00-2 2z" />
            </svg>
          </div>
          <p className="text-sm text-[var(--color-text-muted)] mb-1">Žiadne projekty</p>
          <p className="text-xs text-[var(--color-text-muted)]">Vytvor prvý projekt a začni pracovať v NEX Studio Visual.</p>
          <button
            onClick={() => navigate("/projektant")}
            className="mt-4 mr-2 inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-[var(--color-text-secondary)] border border-[var(--color-border-strong)] rounded-lg transition-colors"
          >
            <Lightbulb className="w-3.5 h-3.5" aria-hidden="true" />
            Navrhnúť s Projektantom
          </button>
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
      )}

      {!loading && !error && cards.length > 0 && (
        <>
          <ProjectsToolbar
            mode={view.mode}
            onMode={(mode) => setView({ mode })}
            filters={view.filters}
            onFilters={(filters) => setView({ filters })}
            choices={choices(cards)}
            waiting={cards.filter(waitsOnMe).length}
          />
          {archiveError && (
            <p role="alert" className="mb-3 text-xs text-[var(--color-state-error-fg)]">
              {archiveError}
            </p>
          )}
          {view.mode === "board" ? (
            <ProjectBoard
              cards={shown}
              statuses={statuses}
              folded={view.folded}
              onFold={fold}
              actionsOf={actionsOf}
              onMoveToArchive={moveToArchive}
            />
          ) : (
            <ProjectList
              cards={shown}
              sort={view.sort}
              onSort={(sort) => setView({ sort })}
              onOpen={(card) => navigate(`/projects/${card.slug}`)}
              pinnedSlug={selectedProject?.slug ?? null}
              onPin={pin}
            />
          )}
          {shown.length === 0 && (
            <p className="mt-4 text-sm text-[var(--color-text-muted)]">Filtrom nezodpovedá žiadny projekt.</p>
          )}
        </>
      )}

      {asking && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
          <div
            role="alertdialog"
            aria-label="Archivovať projekt"
            className="flex w-full max-w-md flex-col gap-3 rounded-xl border border-[var(--color-border-strong)] bg-[var(--color-surface)] p-4 shadow-xl"
          >
            <p className="text-sm font-semibold text-[var(--color-text-primary)]">Archivovať projekt {asking.name}?</p>
            <p className="text-sm text-[var(--color-text-secondary)]">{ARCHIVE_WHAT_HAPPENS}</p>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => void archiveOrRestore(asking, true)}
                className="rounded-lg bg-primary-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-primary-500"
              >
                Archivovať
              </button>
              <button
                type="button"
                onClick={() => setAsking(null)}
                className="rounded-lg border border-[var(--color-border-strong)] px-3 py-1.5 text-sm text-[var(--color-text-secondary)]"
              >
                Zrušiť
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
