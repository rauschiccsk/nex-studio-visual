// NewVersionPage — „Nová verzia“: the person marks the tickets the version should solve and the upgrades it should take
// (DEV-1367) and, if he wants, writes the Zadanie; NEX Studio Visual proposes the kind, the number and the work kind
// with their reasons, and „Potvrdiť a založiť“ founds it with one click (DEV-1329).
//
// Director 01.01.2027: „Plánujeme robiť z NSV komerčný produkt. … Musíme otočiť pohľad. Používateľ označí čo chce urobiť
// a kokpit sám navrhne či to bude riadna alebo rýchla oprava.“ The rule is the backend's (version_proposal); a field
// the person changes needs his reason, and the version's page shows it. A regular version starts its Príprava right
// away (design §4.3 — as „Spustiť tvorbu špecifikácie“ did); a fast fix waits on its page for more tickets (DEV-492).
import { useEffect, useRef, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { listProjectsApi, getGitStatusApi, commitGitApi, discardGitApi, type GitStatus } from "@/services/api/projects";
import { isArchived } from "@/lib/projectArchive";
import { AppTemplateConversionPrompt } from "@/components/controlCenter/AppTemplateConversionPrompt";
import { templateConversionApplies } from "@/components/controlCenter/templateConversion";
import { DirtyTreeGuard } from "@/components/controlCenter/DirtyTreeGuard";
import {
  listVersions,
  peekZadanieOnDisk,
  proposeVersionApi,
  foundProposedVersionApi,
  type VersionFounded,
} from "@/services/api/versions";
import { SETTINGS } from "@/config/settings";
import { postPipelineActionApi } from "@/services/api/pipeline";
import { actionLabel } from "@/components/controlCenter/actionLabel";
import { useActiveContextStore } from "@/store/activeContextStore";
import { versionFoundedOnJourney } from "@/store/journeyStore";
import BriefConflictPanel from "@/components/version/BriefConflictPanel";
import { RESTORED_DRAFT_LABEL, draftKey, useDraft } from "@/hooks/useDraft";
import { appendBrief, briefClashOf } from "@/components/version/briefClash";
import { unsavedWorkOf } from "@/components/controlCenter/unsavedWork";
import { humanizeApiError, type HumanError } from "@/services/apiError";
import ErrorNote from "@/components/common/ErrorNote";
import TicketNotices from "@/components/version/TicketNotices";
import UnassignedTicketList from "@/components/version/UnassignedTicketList";
import VersionProposalCard from "@/components/version/VersionProposalCard";
import UpgradePicker from "@/components/version/UpgradePicker";
import { useUnassignedTickets } from "@/hooks/useUnassignedTickets";
import { ticketsAsked } from "@/lib/uatTriage";
import { foundedNotices, type TicketNotice } from "@/lib/versionTickets";
import {
  changedFields,
  chosenOf,
  FIELD_WORDS,
  type ChoiceEdits,
  type ProposalField,
  type VersionProposal,
} from "@/lib/versionProposal";
import type { ProjectRead } from "@/types";
import type { Version } from "@/types/version";

const ARCHIVED_NO_VERSION =
  "Projekt je archivovaný — nevyvíja sa, novú verziu na ňom nezaložíš. Vráť ho z archívu na stránke projektu (Projekty → projekt → Vrátiť z archívu).";

/** DEV-1109 — what the tickets picked on this page become. */
const PICKED_BECOME = "Príprava ich dostane v úvodnom zadaní a po nasadení do PROD ich NEX Studio Visual uzavrie.";
const FIX_PICKED_BECOME = "sú zadaním rýchlej opravy; po nasadení do PROD ich NEX Studio Visual uzavrie.";

const NUMBER_FORMAT = 'Číslo verzie musí byť v tvare 1.2.3 (len čísla a bodky — bez písmena „v" a bez medzier).';

const inputCls =
  "w-full rounded-lg border border-[var(--color-border-strong)] bg-[var(--color-surface)] px-3 py-2 text-sm text-[var(--color-text-primary)] placeholder-[var(--color-text-muted)] focus:outline-none focus:border-primary-500 transition-colors";

const buttonCls =
  "flex-1 flex items-center justify-center gap-2 px-4 py-2 text-sm font-medium text-white bg-primary-600 hover:bg-primary-500 disabled:opacity-50 disabled:cursor-not-allowed rounded-lg transition-colors";
const secondaryCls =
  "flex-1 px-4 py-2 text-sm text-[var(--color-text-secondary)] border border-[var(--color-border-default)] rounded-lg hover:bg-[var(--color-surface-hover)] transition-colors";

/** The founding is told as it went: a ticket Plane did not move, or a start that failed, keeps the page. */
interface Founded {
  version: VersionFounded;
  notices: TicketNotice[];
  startError: HumanError | null;
}

export default function NewVersionPage() {
  const { slug } = useParams<{ slug: string }>();
  const navigate = useNavigate();
  const setSelectedProject = useActiveContextStore((s) => s.setSelectedProject);
  const setSelectedVersion = useActiveContextStore((s) => s.setSelectedVersion);

  const [project, setProject] = useState<ProjectRead | null>(null);
  const [prevVersions, setPrevVersions] = useState<Version[]>([]);
  const [loadError, setLoadError] = useState("");

  // DEV-1109: the open tickets no version solves yet — marked here, they go in as the version is founded.
  const unassigned = useUnassignedTickets(slug ?? "");
  const [picked, setPicked] = useState<string[]>([]);
  const shownPicked = picked.filter((id) => unassigned.tickets?.some((t) => t.issue_id === id));
  // DEV-1331: opened from the UAT page („Založiť novú verziu“) — the tickets of the cards a new version fixes are marked
  // once, as the list arrives; the person may unmark any of them.
  const [search] = useSearchParams();
  const fromUat = ticketsAsked(search);
  const [fromUatMarked, setFromUatMarked] = useState(false);
  if (!fromUatMarked && fromUat.length > 0 && unassigned.tickets !== null) {
    setFromUatMarked(true);
    setPicked(unassigned.tickets.filter((t) => fromUat.includes(t.identifier)).map((t) => t.issue_id));
  }
  // The Zadanie — what the version brings beyond its tickets (design §4.3), saved for Príprava. DEV-32: a draft survives
  // a trip to another screen; a successful founding forgets it.
  const [zadanie, setZadanie] = useState("");
  const zadanieDraft = useDraft(draftKey("zadanie-novej-verzie", project?.id));
  useEffect(() => {
    if (zadanieDraft.text) setZadanie((prev) => prev || zadanieDraft.text);
  }, [zadanieDraft.text]);
  // „Výrazná zmena“ — the only way to a new major number; the cockpit never infers it.
  const [major, setMajor] = useState(false);
  const [name, setName] = useState("");
  const [targetDate, setTargetDate] = useState("");

  // DEV-1329: the proposal and what the person changed in it, each change with its reason.
  const [proposal, setProposal] = useState<VersionProposal | null>(null);
  const [proposalError, setProposalError] = useState<HumanError | null>(null);
  const [editing, setEditing] = useState(false);
  const [edits, setEdits] = useState<ChoiceEdits>({});
  // DEV-1367: the upgrades he marks for the version, as he marks the tickets — none is marked for him.
  const [markedUpgrades, setMarkedUpgrades] = useState<string[]>([]);
  const [reasons, setReasons] = useState<Partial<Record<ProposalField, string>>>({});

  const [founding, setFounding] = useState(false);
  const [founded, setFounded] = useState<Founded | null>(null);
  const [starting, setStarting] = useState(false);
  const [formError, setFormError] = useState<HumanError | null>(null);
  // ICCINT-71: what is on disk already — „clash“: met at founding (nothing was founded), „peek“: seen before (ICCINT-90).
  const [existingZadanie, setExistingZadanie] = useState<{ text: string; origin: "clash" | "peek"; message?: string } | null>(
    null,
  );
  // DEV-40: the disk text he took into the field — his founding is then an EDIT of it (``based_on``).
  const [zadanieZDisku, setZadanieZDisku] = useState<string | null>(null);
  // DEV-254: what the conversion onto the template did; it re-reads the upgrades the proposal offers.
  const [converted, setConverted] = useState<string | null>(null);
  const [upgradesKey, setUpgradesKey] = useState(0);

  // v4.0.25 dirty-tree guard: nothing is founded over unsaved work — and unknown is not clean.
  const [gitStatus, setGitStatus] = useState<GitStatus | null>(null);
  const [gitBusy, setGitBusy] = useState(false);
  const [gitError, setGitError] = useState<HumanError | null>(null);
  const isDirty = gitStatus !== null && !gitStatus.clean;
  const treeUnverified = gitError !== null;

  useEffect(() => {
    if (!slug) return;
    let cancelled = false;
    listProjectsApi({ limit: 100 })
      .then((res) => {
        if (cancelled) return;
        const found = res.items.find((p) => p.slug === slug);
        if (!found) { setLoadError("Projekt nebol nájdený."); return; }
        // DEV-703 — nothing is founded on an archived project (the server refuses it too).
        if (isArchived(found)) { setLoadError(ARCHIVED_NO_VERSION); return; }
        setProject(found);
        getGitStatusApi(found.id)
          .then((gs) => { if (!cancelled) setGitStatus(gs); })
          .catch((err: unknown) => {
            if (!cancelled) setGitError(humanizeApiError(err, "Overenie neuložených zmien projektu zlyhalo"));
          });
        return listVersions(found.id).then((vs) => { if (!cancelled) setPrevVersions(vs); });
      })
      .catch(() => { if (!cancelled) setLoadError("Nepodarilo sa načítať projekt."); });
    return () => { cancelled = true; };
  }, [slug]);

  // The proposal follows only what can change it: the tickets marked, „Výrazná zmena“, the upgrades he marks (one that
  // asks the app for work changes the kind) — asked at once — and whether the Zadanie has words at all (the rule reads nothing more
  // of it), asked after a pause in typing. Every other field of the page never asks (DEV-1329: each ask reads GitHub).
  const projectId = project?.id ?? null;
  const ticketsLoaded = unassigned.tickets !== null || unassigned.error !== null;
  const pickedKey = shownPicked.join(",");
  const markedKey = [...markedUpgrades].sort().join(",");
  const hasIntent = zadanie.trim() !== "";
  const askRef = useRef({ picked: shownPicked, zadanie, major, marked: markedUpgrades });
  askRef.current = { picked: shownPicked, zadanie, major, marked: markedUpgrades };
  // What the last ask carried: everything but the Zadanie, and whether the Zadanie had words. Only the newest ask's
  // answer is shown — an ask left behind is never cancelled by a keystroke that changed nothing.
  const asked = useRef<{ rest: string; hasIntent: boolean } | null>(null);
  const askSeq = useRef(0);
  useEffect(() => {
    if (!projectId || !ticketsLoaded || founded) return;
    const rest = [projectId, pickedKey, major, markedKey, upgradesKey].join("|");
    const last = asked.current;
    if (last && last.rest === rest && last.hasIntent === hasIntent) return; // nothing that changes the proposal
    const askNow = () => {
      const ask = askRef.current;
      asked.current = { rest, hasIntent: ask.zadanie.trim() !== "" };
      const seq = ++askSeq.current;
      proposeVersionApi(projectId, {
        ticket_ids: ask.picked,
        intent: ask.zadanie.trim(),
        major: ask.major,
        accepted_upgrades: ask.marked,
      })
        .then((p) => {
          if (seq !== askSeq.current) return;
          setProposal(p);
          setProposalError(null);
        })
        .catch((err: unknown) => {
          if (seq === askSeq.current) setProposalError(humanizeApiError(err, "Návrh verzie sa nepodarilo zostaviť"));
        });
    };
    // Only the Zadanie gained or lost its words since the last ask — wait for a pause in typing.
    if (last === null || last.rest !== rest) {
      askNow();
      return;
    }
    const t = setTimeout(askNow, SETTINGS.PROPOSAL_INTENT_PAUSE_MS);
    return () => clearTimeout(t);
  }, [projectId, ticketsLoaded, pickedKey, hasIntent, major, markedKey, upgradesKey, founded]);

  // An upgrade no longer offered (the template conversion re-read them) is no longer marked — the founding refuses it.
  useEffect(() => {
    if (!proposal) return;
    const offered = new Set(proposal.upgrades.map((u) => u.package));
    setMarkedUpgrades((m) => (m.every((p) => offered.has(p)) ? m : m.filter((p) => offered.has(p))));
  }, [proposal]);

  const chosen = proposal ? chosenOf(proposal, edits) : null;
  const changed = proposal && chosen ? changedFields(proposal, chosen) : [];
  const missingReason = changed.filter((f) => !(reasons[f] ?? "").trim());
  const numberInvalid = chosen?.kind === "version" && !/^\d+\.\d+\.\d+$/.test(chosen.version_number);

  // ICCINT-90: a Zadanie prepared on disk for the number of a regular version is said at once — never taken silently.
  const peekNumber = chosen?.kind === "version" && !numberInvalid ? chosen.version_number : null;
  useEffect(() => {
    if (!projectId || !peekNumber || founded) return;
    let cancelled = false;
    const t = setTimeout(() => {
      peekZadanieOnDisk(projectId, peekNumber)
        .then((res) => {
          if (cancelled) return;
          if (res.content.trim()) setExistingZadanie({ text: res.content, origin: "peek" });
          else setExistingZadanie((prev) => (prev?.origin === "peek" ? null : prev));
        })
        // The peek is a help, not a gate — the founding still refuses to overwrite (ICCINT-71).
        .catch(() => {});
    }, 400);
    return () => { cancelled = true; clearTimeout(t); };
  }, [projectId, peekNumber, founded]);

  async function refreshGitStatus(): Promise<GitStatus | null> {
    if (!project) return null;
    try {
      const gs = await getGitStatusApi(project.id);
      setGitStatus(gs);
      setGitError(null);
      return gs;
    } catch (err: unknown) {
      setGitError(humanizeApiError(err, "Overenie neuložených zmien projektu zlyhalo"));
      return null;
    }
  }

  async function handleCommitTree() {
    if (!project) return;
    setGitBusy(true);
    setGitError(null);
    try {
      const res = await commitGitApi(project.id);
      if (!res.ok) {
        setGitError({ message: "Uloženie zmien zlyhalo — zmeny zostali neuložené.", detail: res.error });
        return;
      }
      const gs = await refreshGitStatus();
      if (gs && !gs.clean) setGitError({ message: "Uloženie prebehlo, ale projekt má stále neuložené zmeny." });
    } catch (err: unknown) {
      setGitError(humanizeApiError(err, "Uloženie zmien zlyhalo"));
    } finally {
      setGitBusy(false);
    }
  }

  async function handleDiscardTree() {
    if (!project) return;
    setGitBusy(true);
    setGitError(null);
    try {
      const res = await discardGitApi(project.id);
      if (!res.ok) {
        setGitError({ message: "Zahodenie zmien zlyhalo — zmeny zostali v projekte." });
        return;
      }
      const gs = await refreshGitStatus();
      if (gs && !gs.clean) setGitError({ message: "Zahodenie prebehlo, ale projekt má stále neuložené zmeny." });
    } catch (err: unknown) {
      setGitError(humanizeApiError(err, "Zahodenie zmien zlyhalo"));
    } finally {
      setGitBusy(false);
    }
  }

  async function handleConverted(template: string, kitVersion: string, raised: string[]) {
    if (!project) return;
    setProject({ ...project, template });
    // DEV-504 — packages the kit cannot take were raised; the version adapts the code to them.
    const raisedNote = raised.length
      ? ` NEX Studio Visual pri prevode zdvihlo balíky, ktoré šablóna potrebuje: ${raised.join(", ")} — kód im prispôsobí ` +
        "Staviteľ v tejto verzii."
      : "";
    setConverted(
      `Projekt je na šablóne aplikácie (nex-app-kit v${kitVersion}). Obrazovky do rámu šablóny presunie Staviteľ ` +
        "v tejto verzii — Príprava to dostane ako riadnu položku rozsahu." +
        raisedNote,
    );
    setUpgradesKey((k) => k + 1);
    await refreshGitStatus();
  }

  // A regular version begins its Príprava at once (design §2.1) and the AI Agent tab opens on it.
  async function start(version: VersionFounded, notices: TicketNotice[]) {
    if (!project) return;
    setStarting(true);
    try {
      await postPipelineActionApi(version.id, { action: "start" });
      setSelectedProject({ slug: project.slug, name: project.name });
      setSelectedVersion({ versionId: version.id, versionNumber: version.version_number });
      navigate("/ai-agent");
    } catch (err: unknown) {
      setFounded({ version, notices, startError: humanizeApiError(err, "Spustenie tvorby špecifikácie zlyhalo") });
      setStarting(false);
    }
  }

  async function found(content: string, writeOpts?: { basedOn?: string; replaceExisting?: boolean }) {
    if (!project || !proposal || !chosen || founding) return;
    setFormError(null);
    setFounding(true);
    try {
      const version = await foundProposedVersionApi(project.id, {
        ticket_ids: shownPicked,
        intent: content,
        major,
        accepted_upgrades: markedUpgrades,
        chosen,
        reasons: Object.fromEntries(changed.map((f) => [f, (reasons[f] ?? "").trim()])),
        name: name.trim() || null,
        target_date: targetDate || null,
        replace_existing: writeOpts?.replaceExisting ?? false,
        based_on: writeOpts?.basedOn ?? zadanieZDisku,
      });
      zadanieDraft.clear();
      setExistingZadanie(null);
      const fastFix = chosen.kind === "fast_fix";
      const notices = foundedNotices(version.tickets, fastFix ? FIX_PICKED_BECOME : PICKED_BECOME);
      const warned = (version.tickets ?? []).some((t) => t.plane_warning);
      if (fastFix) {
        if (warned) setFounded({ version, notices, startError: null });
        else navigate(`/projects/${slug}/versions/${version.id}`);
        return;
      }
      // DEV-538: a version founded on a change Sprievodca leads — the idea's ticket goes into it.
      void versionFoundedOnJourney(version.id, project.slug);
      if (warned) setFounded({ version, notices, startError: null });
      else await start(version, notices);
    } catch (err: unknown) {
      const clash = briefClashOf(err);
      const refusal = unsavedWorkOf(err);
      if (clash) {
        setExistingZadanie({ text: clash.existing, origin: "clash", message: clash.message });
      } else if (refusal?.status) {
        setGitStatus(refusal.status);
      } else if (refusal) {
        setFormError({ message: refusal.message });
      } else {
        setFormError(humanizeApiError(err, "Založenie verzie zlyhalo"));
        // An upgrade may have moved files it could not save — the guard above says so.
        void refreshGitStatus();
      }
    } finally {
      setFounding(false);
    }
  }

  if (loadError) {
    return (
      <div className="p-6">
        <div className="rounded-lg bg-[var(--color-state-error-bg)] border border-[var(--color-state-error-bg)] p-4 text-sm text-[var(--color-state-error-fg)]">
          {loadError}
        </div>
      </div>
    );
  }

  const lastVersion = prevVersions.length > 0
    ? [...prevVersions].sort((a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime())[0]
    : null;
  const blocked = !project || isDirty || treeUnverified;
  const cannotFound = blocked || founding || !proposal || !chosen || numberInvalid || missingReason.length > 0;

  return (
    <div className="flex flex-col h-full">
      <div className="flex-shrink-0 px-6 py-4 border-b border-[var(--color-border-default)] flex items-center gap-3 bg-[var(--color-canvas)]">
        <button
          onClick={() => navigate(`/projects/${slug}`)}
          aria-label="Späť na projekt"
          className="text-[var(--color-text-muted)] hover:text-[var(--color-text-secondary)] transition-colors"
        >
          <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 19l-7-7 7-7" />
          </svg>
        </button>
        <div>
          <h1 className="text-base font-bold text-[var(--color-text-primary)]">Nová verzia</h1>
          {project && (
            <p className="text-xs text-[var(--color-text-muted)] mt-0.5">
              <span className="text-[var(--color-role-name,currentColor)]">{project.name}</span>
              {lastVersion && (
                <>
                  {" · nadväzuje na "}
                  <span className="text-[var(--color-role-version,var(--color-text-secondary))] font-mono">{lastVersion.version_number}</span>
                </>
              )}
            </p>
          )}
        </div>
      </div>

      <div className="flex-1 overflow-y-auto px-6 py-6">
        {founded ? (
          <div className="space-y-3">
            <p className="text-sm text-[var(--color-text-primary)]">
              {founded.version.fast_fix ? "Rýchla oprava" : "Verzia"}{" "}
              <span className="font-mono text-[var(--color-role-version,currentColor)]">{founded.version.version_number}</span> je
              založená.
            </p>
            <TicketNotices notices={founded.notices} />
            <ErrorNote
              error={founded.startError}
              className="rounded-lg bg-[var(--color-state-error-bg)] border border-[var(--color-state-error-bg)] p-3"
            />
            <div className="flex gap-3">
              <button
                type="button"
                onClick={() => navigate(`/projects/${slug}/versions/${founded.version.id}`)}
                className={founded.version.fast_fix ? buttonCls : secondaryCls}
              >
                {founded.version.fast_fix ? "Otvoriť rýchlu opravu" : "Otvoriť verziu"}
              </button>
              {!founded.version.fast_fix && (
                <button
                  type="button"
                  onClick={() => void start(founded.version, founded.notices)}
                  disabled={starting}
                  className={buttonCls}
                >
                  {starting ? "Spúšťam…" : actionLabel(null, "start")}
                </button>
              )}
            </div>
          </div>
        ) : (
          <div className="space-y-5">
            {(isDirty || gitError) && (
              <div className="space-y-2">
                {isDirty && gitStatus && (
                  <DirtyTreeGuard status={gitStatus} busy={gitBusy} onCommit={handleCommitTree} onDiscard={handleDiscardTree} />
                )}
                {gitError && (
                  <div className="rounded-lg bg-[var(--color-state-error-bg)] border border-[var(--color-state-error-bg)] p-3">
                    <ErrorNote error={gitError} />
                    {/* The way out of a failed check — nothing else on the screen clears it. */}
                    <button
                      type="button"
                      onClick={() => void refreshGitStatus()}
                      disabled={gitBusy}
                      className="mt-2 rounded-lg border border-[var(--color-border-default)] px-2.5 py-1 text-xs text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)] disabled:opacity-50"
                    >
                      Skúsiť znova
                    </button>
                  </div>
                )}
              </div>
            )}
            {/* DEV-254: a project built without a template may be put onto one — only once the tree is clean. */}
            {!isDirty && project && templateConversionApplies(project) && (
              <AppTemplateConversionPrompt projectId={project.id} onConverted={handleConverted} />
            )}
            {converted && (
              <p className="rounded-lg border border-[var(--color-border-default)] p-3 text-sm text-[var(--color-text-secondary)]">
                {converted}
              </p>
            )}

            <UnassignedTicketList
              tickets={unassigned.tickets}
              error={unassigned.error}
              picked={picked}
              onPickedChange={setPicked}
              hint={`Označ tikety, ktoré má nová verzia vyriešiť, a pod nimi povýšenia, ktoré má prevziať — NEX Studio Visual z označeného rozhodne, či pôjde o riadnu verziu alebo rýchlu opravu. ${PICKED_BECOME}`}
              disabled={founding}
            />

            {proposal && (
              <UpgradePicker
                upgrades={proposal.upgrades}
                marked={markedUpgrades}
                onMarkedChange={setMarkedUpgrades}
                disabled={founding}
              />
            )}

            <div>
              <label htmlFor="new-version-zadanie" className="block text-sm font-medium text-[var(--color-text-secondary)] mb-1">
                Zadanie <span className="ml-1 text-[var(--color-text-muted)] font-normal text-xs">(nepovinné)</span>
              </label>
              {zadanieDraft.restored && zadanie === zadanieDraft.text && (
                <p className="text-[11px] text-[var(--color-text-muted)]">{RESTORED_DRAFT_LABEL}</p>
              )}
              <textarea
                id="new-version-zadanie"
                data-draft="zadanie-novej-verzie"
                lang="sk"
                spellCheck={true}
                rows={6}
                placeholder="Čo má verzia priniesť navyše k označeným tiketom. Napr.: Pridať platobný modul cez Tatra banku s automatickým párovaním platieb."
                value={zadanie}
                disabled={founding}
                onChange={(e) => {
                  setZadanie(e.target.value);
                  zadanieDraft.setText(e.target.value);
                }}
                className={`${inputCls} resize-none leading-relaxed disabled:opacity-60`}
              />
              <p className="text-[11px] text-[var(--color-text-muted)] mt-1">
                Práca navyše je vždy riadna verzia — rýchla oprava robí len označené tikety. Ak zadanie necháš prázdne, Príprava
                vychádza z tiketov; pri povýšení knižníc ho napíše NEX Studio Visual.
              </p>
            </div>

            <label className="inline-flex items-center gap-2 text-sm text-[var(--color-text-primary)]">
              <input type="checkbox" checked={major} disabled={founding} onChange={(e) => setMajor(e.target.checked)} />
              Výrazná zmena aplikácie — nové hlavné číslo verzie
            </label>

            {existingZadanie?.origin === "peek" && (
              <div className="rounded-lg border border-[var(--color-border)] p-3 space-y-2">
                <p className="text-sm text-[var(--color-role-version,currentColor)]">{`Pre verziu ${peekNumber ?? ""} už na disku pripravené zadanie leží:`}</p>
                <pre className="max-h-64 overflow-auto whitespace-pre-wrap text-xs bg-[var(--color-surface-2)] p-2 rounded">
                  {existingZadanie.text}
                </pre>
                <div className="flex gap-2">
                  <button
                    type="button"
                    className="text-sm underline"
                    onClick={() => {
                      setZadanie(existingZadanie.text);
                      setZadanieZDisku(existingZadanie.text);
                      setExistingZadanie(null);
                      setFormError(null);
                    }}
                  >
                    Prevziať toto zadanie do poľa
                  </button>
                  <span className="text-xs opacity-70">Alebo ho nechaj tak a napíš vlastné — prepísať sa ti ho nepodarí omylom.</span>
                </div>
              </div>
            )}

            <ErrorNote error={proposalError} />
            {proposal && chosen ? (
              <VersionProposalCard
                proposal={proposal}
                chosen={chosen}
                changed={changed}
                reasons={reasons}
                editing={editing}
                disabled={founding}
                onKind={(kind) => setEdits((e) => ({ ...e, kind }))}
                onNumber={(regularNumber) => setEdits((e) => ({ ...e, regularNumber }))}
                onWorkKind={(workKind) => setEdits((e) => ({ ...e, workKind }))}
                onReason={(field, reason) => setReasons((r) => ({ ...r, [field]: reason }))}
              />
            ) : (
              !proposalError && <p className="text-xs text-[var(--color-text-muted)]">Zostavujem návrh verzie…</p>
            )}
            {numberInvalid && <p className="text-xs text-[var(--color-status-error)]">{NUMBER_FORMAT}</p>}

            {chosen?.kind === "version" && (
              <div className="grid grid-cols-2 gap-3">
                <label className="block text-sm font-medium text-[var(--color-text-secondary)]">
                  Názov <span className="text-[var(--color-text-muted)] font-normal text-xs">(voliteľné)</span>
                  <input
                    lang="sk"
                    spellCheck={true}
                    type="text"
                    placeholder="napr. platobný modul"
                    value={name}
                    disabled={founding}
                    onChange={(e) => setName(e.target.value)}
                    className={`${inputCls} mt-1 font-normal`}
                  />
                </label>
                <label className="block text-sm font-medium text-[var(--color-text-secondary)]">
                  Cieľový dátum <span className="text-[var(--color-text-muted)] font-normal text-xs">(voliteľné)</span>
                  <input
                    type="date"
                    value={targetDate}
                    disabled={founding}
                    onChange={(e) => setTargetDate(e.target.value)}
                    className={`${inputCls} mt-1 font-normal`}
                  />
                </label>
              </div>
            )}

            <ErrorNote
              error={formError}
              className="rounded-lg bg-[var(--color-state-error-bg)] border border-[var(--color-state-error-bg)] p-3"
            />
            {/* DEV-40: a clash at founding — the disk text with the three choices; nothing was founded. */}
            {existingZadanie?.origin === "clash" && (
              <BriefConflictPanel
                clash={{ existing: existingZadanie.text, message: existingZadanie.message ?? "Pre túto verziu už zadanie existuje." }}
                busy={founding}
                onReplace={() => void found(zadanie.trim(), { replaceExisting: true })}
                onAppend={() => void found(appendBrief(existingZadanie.text, zadanie), { basedOn: existingZadanie.text })}
                onTakeOver={() => {
                  setZadanie(existingZadanie.text);
                  setZadanieZDisku(existingZadanie.text);
                  setExistingZadanie(null);
                  setFormError(null);
                }}
              />
            )}
            {isDirty && (
              <p className="text-[12px] text-[var(--color-state-warning-fg)]">Najprv vyrieš neuložené zmeny hore, potom môžeš založiť verziu.</p>
            )}
            {missingReason.length > 0 && (
              <p className="text-[12px] text-[var(--color-state-warning-fg)]">
                {`Napíš dôvod zmeny: ${missingReason.map((f) => FIELD_WORDS[f].toLowerCase()).join(", ")}.`}
              </p>
            )}

            <div className="flex gap-3 pt-1">
              <button type="button" onClick={() => navigate(`/projects/${slug}`)} className={secondaryCls}>
                Zrušiť
              </button>
              {proposal && !editing && (
                <button type="button" onClick={() => setEditing(true)} disabled={founding} className={secondaryCls}>
                  Zmeniť
                </button>
              )}
              <button
                type="button"
                onClick={() => void found(zadanie.trim())}
                disabled={cannotFound}
                title={
                  treeUnverified
                    ? "Nepodarilo sa overiť, či projekt nemá neuložené zmeny — skús to znova."
                    : isDirty
                      ? "Projekt má neuložené zmeny — najprv ich ulož alebo zahoď."
                      : undefined
                }
                className={buttonCls}
              >
                {founding || starting ? "Zakladám…" : "Potvrdiť a založiť"}
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
