import { useEffect, useRef, useState } from "react";
import { versionStatusCls, versionStatusLabel } from "@/components/cockpit/labels";
import { useNavigate, useParams } from "react-router-dom";
import { listProjectsApi } from "@/services/api/projects";
import { getVersion, writeZadanie, readZadanie } from "@/services/api/versions";
import { postPipelineActionApi } from "@/services/api/pipeline";
import { actionLabel } from "@/components/controlCenter/actionLabel";
import { humanizeApiError, type HumanError } from "@/services/apiError";
import ErrorNote from "@/components/common/ErrorNote";
import { RESTORED_DRAFT_LABEL, draftKey, useDraft } from "@/hooks/useDraft";
import BriefConflictPanel from "@/components/version/BriefConflictPanel";
import { appendBrief, briefClashOf, type BriefClash } from "@/components/version/briefClash";
import type { ProjectRead } from "@/types";
import type { Version } from "@/types/version";
import { useActiveContextSync } from "@/hooks/useActiveContextSync";
import { useAuthStore } from "@/store/authStore";
import { mayOperateProject } from "@/services/permissions";
import VersionSettingsSection from "@/components/version/VersionSettingsSection";
import FastFixTickets from "@/components/version/FastFixTickets";
import PlannedVersionTickets from "@/components/version/PlannedVersionTickets";
import ProjectReferences from "@/components/version/ProjectReferences";
import CancelVersion from "@/components/version/CancelVersion";
import ProposalOverrides from "@/components/version/ProposalOverrides";
import { useActiveContextStore } from "@/store/activeContextStore";

// ─── Status helpers ───────────────────────────────────────────────────────────

// The one reason string for both controls closed by an unreadable Zadanie (tooltip on Uložiť and Spustiť).
const ZADANIE_UNKNOWN_REASON =
  "Zadanie sa nepodarilo načítať — jeho obsah nepoznáme. Skús ho načítať znova.";

// ─── VersionDetailPage ────────────────────────────────────────────────────────

export default function VersionDetailPage() {
  const { slug, versionId } = useParams<{ slug: string; versionId: string }>();
  const navigate = useNavigate();

  const [project, setProject] = useState<ProjectRead | null>(null);
  const [version, setVersion] = useState<Version | null>(null);
  const user = useAuthStore((s) => s.user);
  const selectedVersion = useActiveContextStore((s) => s.selectedVersion);
  const setSelectedVersion = useActiveContextStore((s) => s.setSelectedVersion);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  // Zadanie editor (Director: the Zadanie belongs on the version's page). For a not-yet-started
  // ("planned") version — incl. the auto-created v0.1.0 — enter the brief here → Uložiť → Spustiť.
  const [zadanie, setZadanie] = useState("");
  // Čo je na DISKU — teda to, čo si Príprava prečíta. Nie „stlačil v tomto okne Uložiť".
  //
  // ⚠️ Pôvodne tu stálo `zadanieSaved` s počiatočnou hodnotou `false`, a spustenie sa otváralo až po
  // stlačení Uložiť. Zadanie načítané z disku tak bolo pre stránku neuložené: 26.09.2026 Director prešiel
  // celú cestu od Deda až sem a tlačidlo „Spustiť tvorbu špecifikácie" ho nepustilo ďalej (ICCINT-152).
  // Netýkalo sa to len tej cesty — narazil na to každý, kto sa vrátil na verziu s uloženým zadaním.
  //
  // Otázka „líši sa obrazovka od disku?" má odpoveď v každom okamihu, aj hneď po načítaní. Otázka „stlačil
  // už niekto Uložiť?" ju po načítaní nemá — a `false` nie je „nie", je to „neviem".
  const [zadanieNaDisku, setZadanieNaDisku] = useState("");
  const [savingZadanie, setSavingZadanie] = useState(false);
  const [starting, setStarting] = useState(false);
  const [zadanieError, setZadanieError] = useState<HumanError | null>(null);
  // DEV-40: the disk holds a different Zadanie than the editor started from — shown with a choice, not an error.
  const [briefClash, setZadanieClash] = useState<BriefClash | null>(null);
  // The THIRD Zadanie state: not "empty", not "written" — UNKNOWN, because the read itself failed. Set → the
  // editor is locked and Uložiť/Spustiť are closed, so an empty editor can never truncate the saved file.
  const [zadanieUnreadable, setZadanieUnreadable] = useState<HumanError | null>(null);
  const [reloadingZadanie, setReloadingZadanie] = useState(false);

  // Líši sa obrazovka od disku? To je celá otázka — pre Uložiť aj pre Spustiť, len z opačnej strany.
  // Porovnáva sa orezane, lebo orezane sa aj ukladá; inak by pridaná medzera na konci vyzerala ako zmena.
  const zadanieNeulozene = zadanie.trim() !== zadanieNaDisku.trim();
  // DEV-32: an unsaved Zadanie survives a trip to another screen — 105 lines of a brief must not vanish because
  // he went to look something up. The draft holds only what differs from the disk; saving clears it.
  const zadanieDraft = useDraft(draftKey("zadanie-verzie", versionId));
  const zadanieDraftRef = useRef(zadanieDraft);
  zadanieDraftRef.current = zadanieDraft;

  useActiveContextSync(project, version);

  useEffect(() => {
    if (!slug || !versionId) return;
    let cancelled = false;

    Promise.all([
      listProjectsApi({ limit: 100 }).then((res) => res.items.find((p) => p.slug === slug) ?? null),
      getVersion(versionId),
      // Load the Zadanie from the SAVED FILE (source of truth), not version.description (2026-06-30 fix):
      // description was never written, so the editor showed empty on re-open + missed a directly-edited file.
      // A FAILED read is NOT an empty Zadanie: the backend already answers "" for a file that does not exist
      // yet, so anything thrown here (403 on someone else's project, 404, 500, network) means the real content
      // is unknown. Swallowing it into "" gave an editor indistinguishable from "nothing written yet" — and
      // Uložiť then overwrote the real file with nothing. Keep the failure; the UI shows it.
      readZadanie(versionId).then(
        (res) => ({ content: res.content ?? "", error: null as HumanError | null }),
        (e: unknown) => ({ content: "", error: humanizeApiError(e, "Načítanie Zadania zlyhalo") }),
      ),
    ])
      .then(([proj, ver, zad]) => {
        if (cancelled) return;
        if (!proj) { setError("Projekt nebol nájdený."); return; }
        setProject(proj);
        setVersion(ver);
        const rozpisane = zadanieDraftRef.current.text;
        setZadanie(rozpisane && rozpisane.trim() !== zad.content.trim() ? rozpisane : zad.content);
        setZadanieNaDisku(zad.content);
        setZadanieUnreadable(zad.error);
      })
      .catch(() => { if (!cancelled) setError("Nepodarilo sa načítať dáta."); })
      .finally(() => { if (!cancelled) setLoading(false); });

    return () => { cancelled = true; };
  }, [slug, versionId]);

  // Persist the Zadanie to docs/specs/versions/v<N>/customer-requirements.md (the file Príprava reads),
  // then reveal "Spustiť tvorbu špecifikácie". Two-step, no autopilot (design §4.3).
  const handleSaveZadanie = async () => {
    // Never write over a Zadanie we could not read — the editor is empty because the READ failed, not because
    // the file is. The disabled button is the visible guard; this is the one that cannot be raced.
    if (!versionId || zadanieUnreadable || !zadanieNeulozene) return;
    // DEV-40: say which text the editor started from — an edit of exactly what is on disk is saved; a disk
    // that changed meanwhile comes back as a conflict with its text. Without it every save after the first
    // was refused („Conflict") and a saved Zadanie could not be edited at all.
    await saveZadanie(zadanie.trim(), { basedOn: zadanieNaDisku });
  };

  async function saveZadanie(content: string, opts: { basedOn?: string; replaceExisting?: boolean }) {
    if (!versionId) return;
    setSavingZadanie(true);
    setZadanieError(null);
    try {
      await writeZadanie(versionId, content, opts);
      setZadanie(content);
      setZadanieNaDisku(content);
      setZadanieClash(null);
      zadanieDraft.clear();
    } catch (e: unknown) {
      const clash = briefClashOf(e);
      if (clash) setZadanieClash(clash);
      else setZadanieError(humanizeApiError(e, "Uloženie Zadania zlyhalo"));
    } finally {
      setSavingZadanie(false);
    }
  }

  // Re-read the Zadanie after a failed load (403 aside, these are usually transient). Only a SUCCESSFUL read
  // clears the locked state — that is the single place the content stops being unknown.
  const handleReloadZadanie = async () => {
    if (!versionId) return;
    setReloadingZadanie(true);
    try {
      const { content } = await readZadanie(versionId);
      setZadanie(content ?? "");
      setZadanieNaDisku(content ?? "");
      setZadanieUnreadable(null);
    } catch (e: unknown) {
      setZadanieUnreadable(humanizeApiError(e, "Načítanie Zadania zlyhalo"));
    } finally {
      setReloadingZadanie(false);
    }
  };

  // Begin the Príprava phase (engine ``start`` → injects the init prompt), then open the AI Agent tab
  // to watch the interactive spec dialogue. The active context (project+version) is already synced.
  const handleStart = async () => {
    // Same rule as Uložiť: Príprava reads the Zadanie file, so starting while its content is unknown would
    // launch the whole phase from a brief nobody on this screen has seen. A brief that DIFFERS from the file
    // is the same mistake with the opposite sign — the phase would run on a text the Manažér no longer sees.
    if (!versionId || zadanieUnreadable || zadanieNeulozene) return;
    setStarting(true);
    setZadanieError(null);
    try {
      await postPipelineActionApi(versionId, { action: "start" });
      navigate("/ai-agent");
    } catch (e: unknown) {
      setZadanieError(humanizeApiError(e, "Spustenie tvorby špecifikácie zlyhalo"));
      setStarting(false);
    }
  };

  if (loading) {
    return (
      <div className="flex items-center justify-center py-20 text-[var(--color-text-muted)] text-sm gap-2">
        <svg className="w-4 h-4 animate-spin" fill="none" viewBox="0 0 24 24">
          <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
          <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z" />
        </svg>
        Načítavam…
      </div>
    );
  }

  if (error || !project || !version) {
    return (
      <div className="p-6">
        <div className="rounded-lg bg-[var(--color-state-error-bg)] border border-[var(--color-state-error-bg)] p-4 text-sm text-[var(--color-state-error-fg)]">
          {error || "Verzia nebola nájdená."}
        </div>
      </div>
    );
  }

  const epicCount = version.epic_count ?? 0;
  const epicsDone = version.epics_done ?? 0;

  return (
    <div className="flex flex-col h-full">
      {/* ── Header ── */}
      <div className="border-b border-[var(--color-border-default)] bg-[var(--color-surface-hover)] shrink-0">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2 px-5 py-2.5">
          <button
            onClick={() => navigate(`/projects/${slug}`)}
            aria-label="Späť na projekt"
            title="Späť na projekt"
            className="flex items-center justify-center text-[var(--color-text-muted)] hover:text-[var(--color-text-secondary)] transition-colors"
          >
            <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 19l-7-7 7-7" />
            </svg>
          </button>
          <div className="flex min-w-0 flex-wrap items-center gap-2 text-xs">
            <span className="text-[var(--color-role-name,var(--color-text-secondary))] font-medium">{project.name}</span>
            <span className="text-[var(--color-text-muted)]">·</span>
            <span className="bg-[var(--color-surface)] text-[var(--color-role-version,var(--color-text-secondary))] font-mono px-2 py-0.5 rounded">
              {version.version_number}
            </span>
            {version.name && (
              <span className="text-[var(--color-text-secondary)]">{version.name}</span>
            )}
          </div>
          <span className={`text-[10px] px-2 py-0.5 rounded-full font-medium ${versionStatusCls(version.status)}`}>
            {versionStatusLabel(version.status)}
          </span>
          <div className="flex-1" />
          {/* Stats */}
          <div className="flex items-center gap-5 text-center">
            <div>
              <div className="text-sm font-bold text-[var(--color-text-primary)]">{epicsDone}/{epicCount}</div>
              <div className="text-[10px] text-[var(--color-text-secondary)]">celkov hotových</div>
            </div>
            <div>
              <div className="text-sm font-bold text-[var(--color-text-primary)]">{version.epic_count}</div>
              <div className="text-[10px] text-[var(--color-text-secondary)]">celky</div>
            </div>
          </div>
        </div>
      </div>

      {/* ── Body ── */}
      <div className="flex-1 overflow-y-auto p-4 md:p-6">
        <div className="">
          {/* DEV-1329: a field the person changed from the cockpit's proposal, with his reason. */}
          <ProposalOverrides versionId={version.id} />
          {/* DEV-492: a fast fix not started yet has no Zadanie — its tickets are its brief, and it starts here. */}
          {version.status === "planned" && version.fast_fix ? (
            <FastFixTickets slug={slug ?? ""} version={version} canStart={mayOperateProject(user, project.created_by)} />
          ) : version.status === "planned" ? (
            <div className="rounded-xl border border-[var(--color-border-default)] bg-[var(--color-surface)] p-5">
              <div className="text-sm font-semibold text-[var(--color-text-primary)] mb-1">
                Zadanie — <span className="text-[var(--color-role-version,currentColor)]">{version.version_number}</span>
              </div>
              {/* While the Zadanie is unknown this text instructs a sequence the manager cannot start
                  ("necháš prázdne … spustíš"), directly above the panel saying both actions are locked. */}
              {!zadanieUnreadable && (
                <div className="text-xs text-[var(--color-text-muted)] mb-3">
                  Voľný text — hlavný vstup pre Prípravu. Opíš, čo má aplikácia robiť (ciele, funkcie,
                  hraničné prípady). Po „Spustiť tvorbu špecifikácie" Staviteľ prečíta Zadanie, doplní
                  objasňujúce otázky a vytvorí Špecifikáciu. Zadanie je nepovinné — ak ho necháš prázdne,
                  dohodnete sa priamo v rozhovore.
                </div>
              )}
              {zadanieUnreadable ? (
                /* Locked state — an unreadable Zadanie must never look like an empty one. No textarea at all:
                   a disabled empty box still reads as "nothing written yet", which is exactly the lie. */
                <div className="rounded-lg border border-[var(--color-status-error)] bg-[var(--color-state-error-bg)] px-3 py-2">
                  <p className="text-xs font-medium text-[var(--color-state-error-fg)]">
                    Zadanie sa nepodarilo načítať, takže jeho obsah nepoznáme. Editor je zamknutý — inak by
                    uloženie prepísalo uložený súbor prázdnym textom.
                  </p>
                  <ErrorNote error={zadanieUnreadable} className="mt-1" />
                  <button
                    type="button"
                    onClick={handleReloadZadanie}
                    disabled={reloadingZadanie}
                    className="mt-2 rounded-lg border border-[var(--color-border-strong)] bg-[var(--color-surface)] px-3 py-1.5 text-xs font-medium text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)] disabled:opacity-50 transition-colors"
                  >
                    {reloadingZadanie ? "Načítavam…" : "Skúsiť znova"}
                  </button>
                </div>
              ) : (
                <>
                {zadanieDraft.restored && zadanie === zadanieDraft.text && (
                  <p className="mb-1 text-[11px] text-[var(--color-text-muted)]">{RESTORED_DRAFT_LABEL}</p>
                )}
                <textarea
                  data-draft="zadanie-verzie"
                  lang="sk"
                  spellCheck={true}
                  value={zadanie}
                  onChange={(e) => {
                    setZadanie(e.target.value);
                    zadanieDraft.setText(e.target.value.trim() === zadanieNaDisku.trim() ? "" : e.target.value);
                  }}
                  rows={14}
                  placeholder="Opíš, čo má aplikácia robiť…"
                  className="w-full resize-y rounded-lg border border-[var(--color-border-strong)] bg-[var(--color-canvas)] px-3 py-2 text-sm text-[var(--color-text-primary)] placeholder-[var(--color-text-muted)] transition-colors focus:border-primary-500 focus:outline-none"
                />
                </>
              )}
              {/* DEV-498: the tickets put into the version, right where it is started — no numbers in the Zadanie. */}
              <PlannedVersionTickets slug={slug ?? ""} versionId={version.id} />
              {/* DEV-511: the documents from the internet the cockpit downloaded for the project. */}
              <ProjectReferences projectId={version.project_id} canRetry={mayOperateProject(user, project.created_by)} />
              <ErrorNote error={zadanieError} className="mt-2" />
              {briefClash && (
                <BriefConflictPanel
                  clash={briefClash}
                  busy={savingZadanie}
                  onReplace={() => saveZadanie(zadanie.trim(), { replaceExisting: true })}
                  onAppend={() =>
                    saveZadanie(appendBrief(briefClash.existing, zadanie), { basedOn: briefClash.existing })
                  }
                  onTakeOver={() => {
                    setZadanie(briefClash.existing);
                    setZadanieNaDisku(briefClash.existing);
                    setZadanieClash(null);
                    zadanieDraft.clear();
                  }}
                />
              )}
              <div className="mt-3 flex items-center justify-end gap-2">
                <button
                  type="button"
                  onClick={handleSaveZadanie}
                  disabled={savingZadanie || !!zadanieUnreadable || !zadanieNeulozene}
                  title={zadanieUnreadable ? ZADANIE_UNKNOWN_REASON : undefined}
                  className="rounded-lg border border-[var(--color-border-strong)] px-3 py-1.5 text-xs font-medium text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)] disabled:opacity-50 transition-colors"
                >
                  {savingZadanie
                    ? "Ukladám…"
                    : !zadanieNeulozene && zadanie.trim()
                      ? "Zadanie uložené ✓"
                      : "Uložiť Zadanie"}
                </button>
                <button
                  type="button"
                  onClick={handleStart}
                  disabled={starting || !!zadanieUnreadable || zadanieNeulozene}
                  title={
                    zadanieUnreadable
                      ? ZADANIE_UNKNOWN_REASON
                      : zadanieNeulozene
                        ? "Zadanie na obrazovke sa líši od uloženého. Príprava číta to uložené — najprv ulož zmeny."
                        : undefined
                  }
                  className="rounded-lg bg-primary-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-primary-500 disabled:opacity-50 transition-colors"
                >
                  {starting ? "Spúšťam…" : actionLabel(null, "start")}
                </button>
              </div>
            </div>
          ) : (
            <div className="rounded-xl border border-[var(--color-border-default)] bg-[var(--color-surface)] p-5">
              <div className="text-sm font-semibold text-[var(--color-text-primary)] mb-1">
                <span className="text-[var(--color-role-version,currentColor)]">{version.version_number}</span>{version.name ? ` — ${version.name}` : ""}
              </div>
              <div className="text-xs text-[var(--color-text-muted)]">
                {epicCount} celkov · {epicsDone} hotových.
                Špecifikáciu, návrh a kód tejto verzie pripravuje Staviteľ; výsledok overuje Audítor.
                Fázy (Príprava → Návrh → Vizuál → Programovanie → Verifikácia) sleduješ v Riadiacom centre.
              </div>
              <button
                type="button"
                onClick={() => navigate("/riadiace-centrum")}
                className="mt-3 inline-flex items-center gap-1.5 rounded-lg bg-primary-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-primary-500 transition-colors"
              >
                <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15" />
                </svg>
                Otvoriť v Riadiacom centre
              </button>
            </div>
          )}

          {/* ICCINT-100: jediná cesta v produkte, ako opraviť názov, číslo alebo dátum zadaný pri
              zakladaní. Dovtedy sa hodnota, ktorú si človek raz pomýlil, nedala opraviť inak než
              zásahom do databázy — presne tá diera, ktorú pre projekty zavrel ICCINT-7. */}
          <VersionSettingsSection
            version={version}
            canEdit={mayOperateProject(user, project.created_by)}
            onSaved={setVersion}
          />
          {/* DEV-491, DEV-492: a version that did nothing yet is cancelled here — not in the Riadiace centrum. */}
          {mayOperateProject(user, project.created_by) && (
            <CancelVersion
              version={version}
              onCancelled={() => {
                if (selectedVersion?.versionId === version.id) setSelectedVersion(null);
                navigate(`/projects/${slug}`);
              }}
            />
          )}
        </div>
      </div>
    </div>
  );
}
