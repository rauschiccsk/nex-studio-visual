import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { FolderOpen, Loader2, RefreshCw } from "lucide-react";

import { fmtDeployTime } from "@/components/deploy/version";
import CiRunCard from "@/components/repository/CiRunCard";
import CiRunnerPanel from "@/components/repository/CiRunnerPanel";
import { choices, filterRuns, NO_FILTER, shownCount, type RunFilter } from "@/lib/ciRuns";
import { humanizeApiError, type HumanError } from "@/services/apiError";
import { getCiRuns, type CiRuns } from "@/services/api/ciRuns";
import { useActiveContextStore } from "@/store/activeContextStore";

/**
 * DEV-84 — the repository tab: the selected project's CI runs as GitHub's Actions page lists them, so the manager does not keep
 * GitHub open on another monitor. Adds what only the cockpit knows: the task a commit belongs to (a link into the
 * task plan) and the customers whose UAT or PROD runs the commit. Read-only; the server asks GitHub for everybody.
 */

const STATES: { value: string; label: string }[] = [
  { value: "success", label: "Prešlo" },
  { value: "failure", label: "Zlyhalo" },
  { value: "running", label: "Beží" },
  { value: "waiting", label: "Čaká" },
  { value: "cancelled", label: "Zrušené" },
  { value: "other", label: "Bez výsledku" },
  // DEV-105: an agent's planned red proof on a side branch — red is the right result, green is the finding.
  { value: "proof", label: "Dôkaz — červené podľa plánu" },
  { value: "proof_passed", label: "Dôkaz prešiel — mal byť červený" },
  // DEV-626: a run of a proof branch in another check than the one the proof's guard is in — not the proof.
  { value: "proof_elsewhere", label: "Dôkaz — stráž je v inej kontrole" },
];

const FIELD =
  "rounded-lg border border-[var(--color-border-default)] bg-[var(--color-surface)] px-2 py-1.5 text-xs text-[var(--color-text-primary)] pointer-coarse:min-h-11";

export default function RepositoryPage() {
  const navigate = useNavigate();
  const selectedProject = useActiveContextStore((s) => s.selectedProject);
  const setSelectedProject = useActiveContextStore((s) => s.setSelectedProject);
  // DEV-85 — a link from Telegram names the project (`?projekt=nex-inbox`): it opens even when another one is selected.
  const [params, setParams] = useSearchParams();
  const linked = params.get("projekt");
  const slug = linked ?? selectedProject?.slug;
  const [data, setData] = useState<CiRuns | null>(null);
  const [error, setError] = useState<HumanError | null>(null);
  const [filter, setFilter] = useState<RunFilter>(NO_FILTER);
  // DEV-158: „Obnoviť“ refreshes the runner panel too; the runs also refresh on their own schedule.
  const [refreshes, setRefreshes] = useState(0);

  const load = useCallback(() => {
    if (!slug) return Promise.resolve();
    // `Promise.resolve().then` — a missing function throws synchronously and would take the whole screen down.
    return Promise.resolve()
      .then(() => getCiRuns(slug))
      .then((d) => {
        setData(d);
        setError(null);
        if (linked) {
          // The link's project becomes the selected one — the other tabs follow it — and the address is plain again.
          setSelectedProject({ slug: linked, name: d.project_name });
          setParams({}, { replace: true });
        }
      })
      .catch((e: unknown) => setError(humanizeApiError(e, "Načítanie behov zlyhalo")));
  }, [slug, linked, setSelectedProject, setParams]);

  const refreshMs = (data?.refresh_seconds ?? 30) * 1000;
  useEffect(() => {
    setData(null);
    setFilter(NO_FILTER);
  }, [slug]);
  useEffect(() => {
    if (!slug) return;
    void load();
    const timer = setInterval(() => void load(), refreshMs);
    return () => clearInterval(timer);
  }, [slug, load, refreshMs]);

  const runs = useMemo(() => data?.runs ?? [], [data]);
  const shown = useMemo(() => filterRuns(runs, filter), [runs, filter]);
  const branches = useMemo(() => choices(runs, (r) => r.branch), [runs]);
  const actors = useMemo(() => choices(runs, (r) => r.actor), [runs]);

  if (!slug) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-4 p-6 text-center">
        <FolderOpen className="h-10 w-10 text-[var(--color-text-muted)]" />
        <h2 className="text-sm font-semibold text-[var(--color-text-secondary)]">Nemáš vybraný projekt</h2>
        <p className="max-w-md text-xs text-[var(--color-text-muted)]">
          Repozitár je viazaný na projekt. Otvor <span className="font-mono">Projekty</span> a pripni projekt.
        </p>
        <button
          onClick={() => navigate("/projects")}
          className="rounded-lg bg-primary-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-primary-500 pointer-coarse:min-h-11"
        >
          Otvoriť Projekty
        </button>
      </div>
    );
  }

  return (
    <div className="p-4 sm:p-6">
      <div className="mb-1 flex items-center justify-between gap-2">
        <h1 className="text-base font-bold text-[var(--color-text-primary)]">Repozitár</h1>
        <button
          onClick={() => {
            void load();
            setRefreshes((n) => n + 1);
          }}
          title="Obnoviť"
          className="flex items-center gap-1.5 rounded-lg border border-[var(--color-border-default)] px-3 py-1.5 text-xs text-[var(--color-text-secondary)] hover:text-[var(--color-text-primary)] pointer-coarse:min-h-11"
        >
          <RefreshCw className="h-3.5 w-3.5" /> Obnoviť
        </button>
      </div>
      <p className="mb-4 text-xs text-[var(--color-text-muted)]">
        Behy kontrol (CI) projektu{" "}
        <span className="text-[var(--color-role-name,var(--color-text-secondary))]">{data?.project_name ?? selectedProject?.name}</span> z
        GitHubu{data?.repo ? ` (${data.repo})` : ""}. Obnovujú sa samy každých {refreshMs / 1000} s
        {data?.fetched_at ? (
          <>
            , naposledy <span className="text-[var(--color-role-time,currentColor)]">{fmtDeployTime(data.fetched_at)}</span>
          </>
        ) : null}
        .
      </p>

      <CiRunnerPanel slug={slug} refreshKey={refreshes} />

      {error && (
        <p
          role="alert"
          className="mb-3 rounded-lg bg-[var(--color-state-error-bg)] px-3 py-2 text-xs text-[var(--color-state-error-fg)]"
        >
          {error.message}
        </p>
      )}
      {data?.error && (
        <p
          role="status"
          className={`mb-3 rounded-lg px-3 py-2 text-xs ${
            data.stale
              ? "bg-[var(--color-state-warning-bg)] text-[var(--color-state-warning-fg)]"
              : "bg-[var(--color-surface-hover)] text-[var(--color-text-secondary)]"
          }`}
        >
          {data.stale
            ? `GitHub sa teraz nedá opýtať (${data.error}) — zobrazené behy sú z ${fmtDeployTime(data.fetched_at)}.`
            : data.error}
        </p>
      )}

      {!data && !error ? (
        <p className="flex items-center gap-2 text-xs text-[var(--color-text-muted)]">
          <Loader2 className="h-3.5 w-3.5 animate-spin" /> Načítavam behy z GitHubu…
        </p>
      ) : (
        runs.length > 0 && (
          <>
            <div className="mb-2 grid grid-cols-1 gap-2 sm:grid-cols-4">
              <input
                type="search"
                value={filter.text}
                onChange={(e) => setFilter({ ...filter, text: e.target.value })}
                placeholder="Hľadať v behoch"
                aria-label="Hľadať v behoch"
                spellCheck={false}
                className={FIELD}
              />
              <select
                aria-label="Stav"
                value={filter.state}
                onChange={(e) => setFilter({ ...filter, state: e.target.value })}
                className={FIELD}
              >
                <option value="">Stav: všetky</option>
                {STATES.map((s) => (
                  <option key={s.value} value={s.value}>
                    {s.label}
                  </option>
                ))}
              </select>
              <select
                aria-label="Vetva"
                value={filter.branch}
                onChange={(e) => setFilter({ ...filter, branch: e.target.value })}
                className={FIELD}
              >
                <option value="">Vetva: všetky</option>
                {branches.map((b) => (
                  <option key={b} value={b}>
                    {b}
                  </option>
                ))}
              </select>
              <select
                aria-label="Kto"
                value={filter.actor}
                onChange={(e) => setFilter({ ...filter, actor: e.target.value })}
                className={FIELD}
              >
                <option value="">Kto: všetci</option>
                {actors.map((a) => (
                  <option key={a} value={a}>
                    {a}
                  </option>
                ))}
              </select>
            </div>
            <p className="mb-3 text-xs text-[var(--color-text-muted)]">
              Behy: {shownCount(shown.length, runs.length)} najnovších · GitHub ich má spolu {data?.total_count ?? 0}.{" "}
              {data?.actions_url && (
                <a
                  href={data.actions_url}
                  target="_blank"
                  rel="noreferrer"
                  className="text-[var(--color-text-link)] underline"
                >
                  Staršie behy na GitHube
                </a>
              )}
            </p>
            {shown.length === 0 ? (
              <p className="text-xs text-[var(--color-text-muted)]">Žiadny beh nezodpovedá výberu.</p>
            ) : (
              <ul className="flex flex-col gap-2" aria-label="Behy CI">
                {shown.map((run) => (
                  <CiRunCard key={run.id} run={run} />
                ))}
              </ul>
            )}
          </>
        )
      )}
    </div>
  );
}
