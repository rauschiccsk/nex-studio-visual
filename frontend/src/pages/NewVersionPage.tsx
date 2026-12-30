import { useEffect, useRef, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import {
  listProjectsApi,
  getGitStatusApi,
  commitGitApi,
  discardGitApi,
  getUpgradeBriefApi,
  type GitStatus,
} from "@/services/api/projects";
import { isArchived } from "@/lib/projectArchive";
import LibraryUpgradeOffers from "@/components/controlCenter/LibraryUpgradeOffers";
import { AppTemplateConversionPrompt } from "@/components/controlCenter/AppTemplateConversionPrompt";
import { templateConversionApplies } from "@/components/controlCenter/templateConversion";
import { DirtyTreeGuard } from "@/components/controlCenter/DirtyTreeGuard";
import {
  listVersions,
  createVersion,
  writeZadanie,
  updateVersion,
  peekZadanieOnDisk,
  getNextVersionNumberApi,
} from "@/services/api/versions";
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
import WorkKindChoice from "@/components/common/WorkKindChoice";
import FastFixFounding from "@/components/version/FastFixFounding";
import TicketNotices from "@/components/version/TicketNotices";
import UnassignedTicketList from "@/components/version/UnassignedTicketList";
import { useUnassignedTickets } from "@/hooks/useUnassignedTickets";
import { FAST_FIX_PARAM } from "@/lib/projectLinks";
import { foundedNotices, type TicketNotice } from "@/lib/versionTickets";
import type { WorkKind } from "@/lib/workKind";
import type { ProjectRead } from "@/types";
import type { Version, VersionUpdate } from "@/types/version";

const ARCHIVED_NO_VERSION =
  "Projekt je archivovaný — nevyvíja sa, novú verziu na ňom nezaložíš. Vráť ho z archívu na stránke projektu (Projekty → projekt → Vrátiť z archívu).";

// ─── Helpers ──────────────────────────────────────────────────────────────────


// ─── Input style ──────────────────────────────────────────────────────────────

const FAST_FIX_NEEDS_A_FINISHED_VERSION = "Rýchla oprava opravuje hotovú verziu — projekt ešte žiadnu nemá.";

/** DEV-1109 — what the tickets picked on this page become in a new version. */
const PICKED_BECOME = "Príprava ich dostane v úvodnom zadaní a po nasadení do PROD ich NEX Studio Visual uzavrie.";

const inputCls =
  "w-full rounded-lg border border-[var(--color-border-strong)] bg-[var(--color-surface)] px-3 py-2 text-sm text-[var(--color-text-primary)] placeholder-[var(--color-text-muted)] focus:outline-none focus:border-primary-500 transition-colors";

// ─── NewVersionPage ───────────────────────────────────────────────────────────

export default function NewVersionPage() {
  const { slug } = useParams<{ slug: string }>();
  const navigate = useNavigate();
  const setSelectedProject = useActiveContextStore((s) => s.setSelectedProject);
  const setSelectedVersion = useActiveContextStore((s) => s.setSelectedVersion);

  const [project, setProject] = useState<ProjectRead | null>(null);
  // DEV-32: the Zadanie of a new version survives a trip to another screen — he goes to look at the project's
  // documents while writing it. One draft per project; a successful save forgets it.
  const zadanieDraft = useDraft(draftKey("zadanie-novej-verzie", project?.id));
  useEffect(() => {
    if (zadanieDraft.text) setZadanie((prev) => prev || zadanieDraft.text);
  }, [zadanieDraft.text]);
  const [prevVersions, setPrevVersions] = useState<Version[]>([]);
  const [loadError, setLoadError] = useState("");

  const [versionNumber, setVersionNumber] = useState("");
  const [versionManual, setVersionManual] = useState(false);
  const versionManualRef = useRef(false);
  const [name, setName] = useState("");
  const [targetDate, setTargetDate] = useState("");
  // DEV-50: a new version is new work unless the Manažér says it fixes an error in code we delivered.
  const [workKind, setWorkKind] = useState<WorkKind>("change");
  // DEV-492: one way for every version — a regular version or a fast fix is founded here and waits; a fast fix starts
  // from its page. `?rychla-oprava=1` arrives with the fast fix chosen.
  const [searchParams] = useSearchParams();
  const [kind, setKind] = useState<"version" | "fast_fix">(searchParams.has(FAST_FIX_PARAM) ? "fast_fix" : "version");
  // DEV-1109 — Director 30.12.2026: „Pri zakladaní novej verzie, je nepohodlné skákať z Verzie do Plane tiketov zaradiť
  // tam tikety a potom naspäť do Verzie.“ The open tickets no version solves yet, picked here, go in as the version is
  // founded (a fast fix picks its own in FastFixFounding); what the founding said about them stays on the page.
  const unassigned = useUnassignedTickets(kind === "version" ? (slug ?? "") : "");
  const [pickedTickets, setPickedTickets] = useState<string[]>([]);
  const [foundedTickets, setFoundedTickets] = useState<TicketNotice[]>([]);
  // The Zadanie — the free-text brief, the MAIN input (design §4.3). Persisted on save to
  // docs/specs/versions/v<N>/customer-requirements.md; the Príprava phase reads it.
  const [zadanie, setZadanie] = useState("");

  // Two-step flow (design §4.3, "no autopilot"): (1) "Uložiť Zadanie" creates the version row +
  // writes customer-requirements.md → reveals (2) "Spustiť tvorbu špecifikácie" which begins the
  // Príprava phase. ``savedVersion`` is the created row once step 1 succeeds.
  const [savedVersion, setSavedVersion] = useState<Version | null>(null);

  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<HumanError | null>(null);
  // ICCINT-71: čo už na disku je. Kým to Manažér nevidí, nemá sa ako rozhodnúť — a presne tak sa
  // 07.09.2026 stratila celá zákaznícka špecifikácia.
  //
  // ``origin`` hovorí, odkiaľ o ňom vieme: „clash" = narazili sme naň až pri ukladaní (ICCINT-71),
  // „peek" = videli sme ho ešte pred založením verzie (ICCINT-90). Ten rozdiel Manažér musí vidieť —
  // pri zrážke sa niečo NEuložilo, pri nahliadnutí sa nestalo nič a len sa mu to ukazuje.
  const [existingZadanie, setExistingZadanie] = useState<{
    text: string;
    origin: "clash" | "peek";
    message?: string;
  } | null>(null);
  // DEV-40: the disk text he took into the field — his save is then an EDIT of it, which the engine lets through
  // (``based_on``). Without it any change to a taken-over Zadanie was refused again with the same conflict.
  const [zadanieZDisku, setZadanieZDisku] = useState<string | null>(null);
  // ICCINT-71 (druhé kolo): verzia vzniká pred zápisom Zadania. Keď zápis odmietneme, verzia už existuje —
  // bez tejto pamäte by druhý pokus padol na „verzia už existuje" a formulár by sa zasekol.
  const [createdVersion, setCreatedVersion] = useState<Version | null>(null);
  const [saving, setSaving] = useState(false);
  const [starting, setStarting] = useState(false);

  // #3 / DEV-253: the opt-in upgrades of nex-shared and nex-app-kit live in LibraryUpgradeOffers (DEV-379 — the same
  // offer where a version is founded from the technical team's brief); a conversion onto a template re-reads them.
  const [upgradesKey, setUpgradesKey] = useState(0);
  // DEV-440: the Zadanie the cockpit wrote from the libraries upgraded since the previous version — the Manažér only
  // approves it. Kept to know whether the box still holds it (refreshed after another upgrade) or the person's text.
  const [writtenBrief, setWrittenBrief] = useState<string | null>(null);
  // Moves after every upgrade attempt — the brief is asked again then.
  const [upgradedKey, setUpgradedKey] = useState(0);
  // DEV-254: what the conversion onto the template did, said once it is done.
  const [converted, setConverted] = useState<string | null>(null);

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
    // The conversion moved nex-shared and added the kit — re-read both, and the tree it committed to.
    setUpgradesKey((k) => k + 1);
    await refreshGitStatus();
  }

  // v4.0.25 dirty-tree guard: block founding until the project's working tree is clean, so the
  // pipeline never starts from an uncommitted baseline it can't scope (Tibor/Nazar lens).
  const [gitStatus, setGitStatus] = useState<GitStatus | null>(null);
  const [gitBusy, setGitBusy] = useState(false);
  // The guard's own error slot. Commit / discard / re-check used to fail into an empty catch: the
  // button flipped back and the same warning card stayed, so a failure was indistinguishable from a
  // no-op click and the Manažér clicked forever. Every failure now renders.
  const [gitError, setGitError] = useState<HumanError | null>(null);

  const verRef = useRef<HTMLInputElement>(null);

  // Load project + existing versions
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
        // v4.0.25: preflight the working tree — a dirty tree blocks founding until resolved.
        // A failed preflight leaves the page unable to tell clean from dirty; say so instead of
        // silently reading "unknown" as "clean" and founding on an unseen baseline.
        getGitStatusApi(found.id)
          .then((gs) => { if (!cancelled) setGitStatus(gs); })
          .catch((err: unknown) => {
            if (!cancelled) setGitError(humanizeApiError(err, "Overenie neuložených zmien projektu zlyhalo"));
          });
        // DEV-149: the number comes from the cockpit's one rule — this screen used to compute it itself, and both
        // rolled 1.9.0 to 2.0.0. A number the Manažér already typed is kept (read through the ref: the answer
        // arrives after this effect ran).
        getNextVersionNumberApi(found.id)
          .then((next) => { if (!cancelled && !versionManualRef.current) setVersionNumber(next.version_number); })
          .catch(() => {});
        return listVersions(found.id).then((vs) => {
          if (cancelled) return;
          setPrevVersions(vs);
        });
      })
      .catch(() => { if (!cancelled) setLoadError("Nepodarilo sa načítať projekt."); });
    return () => { cancelled = true; };
  }, [slug]);

  useEffect(() => { verRef.current?.focus(); }, []);

  // ICCINT-90: keď pre toto číslo verzie na disku UŽ pripravené Zadanie je, povedz to HNEĎ — nie až
  // keď naň Manažér narazí pri ukladaní. Poistka proti prepísaniu (ICCINT-71) je správna a zostáva,
  // ale ozve sa až po tom, čo napíše vlastný text; dovtedy nemá ako tušiť, že tam niečo je, a to
  // pripravené prehliadne. Zmerané 09.09.2026 pri zakladaní NEX Manager 1.1.0.
  //
  // Iba UKAZUJE — do poľa nikdy nesiahne. Prevziať ho je rozhodnutie Manažéra, jedným kliknutím.
  useEffect(() => {
    const cislo = versionNumber.trim();
    if (!project || createdVersion || !/^\d+\.\d+\.\d+$/.test(cislo)) return;
    let cancelled = false;
    // Číslo sa píše po znakoch — bez odkladu by odišiel dotaz na každý stlačený kláves.
    const t = setTimeout(() => {
      peekZadanieOnDisk(project.id, cislo)
        .then((res) => {
          if (cancelled) return;
          if (res.content.trim()) {
            setExistingZadanie({ text: res.content, origin: "peek" });
          } else {
            // Číslo sa zmenilo na také, pre ktoré na disku nič nie je — starý panel musí zmiznúť,
            // inak ukazuje Zadanie patriace inej verzii. Zrážky sa nedotýkame: tá hovorí o tom, čo sa
            // práve NEuložilo, a musí zostať na obrazovke.
            setExistingZadanie((prev) => (prev?.origin === "peek" ? null : prev));
          }
        })
        .catch(() => {
          // Nahliadnutie je pomoc navyše, nie brána. Keď zlyhá, formulár funguje ako dosiaľ a poistka
          // proti prepísaniu (ICCINT-71) stále stráži — takže sa nič nestratí, len sa to Manažér
          // dozvie neskôr. Vlastnou hláškou by sme mu do cesty postavili chybu, ktorá ho nebrzdí.
        });
    }, 400);
    return () => { cancelled = true; clearTimeout(t); };
  }, [project, versionNumber, createdVersion]);


  const lastVersion = prevVersions.length > 0
    ? [...prevVersions].sort((a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime())[0]
    : null;

  // v4.0.25: a loaded-and-dirty tree blocks founding (null = not yet loaded → don't block).
  const isDirty = gitStatus !== null && !gitStatus.clean;
  // DEV-110: a fast fix patches a finished version — one the customer has.
  const hasFinished = prevVersions.some((v) => v.status === "done" || v.status === "released");
  // ...and so does a preflight that FAILED. Rendering the red "Overenie neuložených zmien zlyhalo"
  // note while leaving the founding button live meant the guard was decorative: on a 500 the status
  // stayed null, `isDirty` stayed false, and the Manager founded a version over a tree nobody had
  // checked — which is the exact loss the guard exists to prevent. Unknown is not clean.
  const treeUnverified = gitError !== null;

  async function refreshGitStatus(): Promise<GitStatus | null> {
    if (!project) return null;
    try {
      const gs = await getGitStatusApi(project.id);
      setGitStatus(gs);
      setGitError(null); // a successful read CLEARS the block — otherwise nothing outside DirtyTreeGuard could
      return gs;
    } catch (err: unknown) {
      setGitError(humanizeApiError(err, "Overenie neuložených zmien projektu zlyhalo"));
      return null;
    }
  }

  // DEV-440 — Director 20.11.2026: „keď robím len povýšenie a nič iné a schválim to tak aby som ešte nemusel niečo
  // dopisovať do zadania, veď úloha je jasná“. After an upgrade (the tree is re-read) the cockpit asks what rose since
  // the previous finished version and writes the Zadanie from the change notes — only into an empty box, or over its
  // own earlier text; what the person wrote is never replaced.
  // The box and the cockpit's last text, read by the asking below without asking again at every keystroke.
  const boxRef = useRef({ zadanie, writtenBrief });
  boxRef.current = { zadanie, writtenBrief };
  const projectId = project?.id ?? null;
  useEffect(() => {
    if (!projectId || savedVersion || !versionNumber.trim()) return;
    const holdsTheirs = () => boxRef.current.zadanie.trim() !== "" && boxRef.current.zadanie !== boxRef.current.writtenBrief;
    if (holdsTheirs()) return;
    let cancelled = false;
    getUpgradeBriefApi(projectId, versionNumber.trim())
      .then(({ text }) => {
        if (cancelled || !text || holdsTheirs()) return;
        setZadanie(text);
        setWrittenBrief(text);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [projectId, versionNumber, upgradedKey, upgradesKey, savedVersion]);

  // "Uložiť ich" — commit all pending changes (preserves work), then re-check the tree.
  async function handleCommitTree() {
    if (!project) return;
    setGitBusy(true);
    setGitError(null);
    try {
      const res = await commitGitApi(project.id);
      // The endpoint answers 400 on a failed commit, but its payload also carries an ``ok`` flag —
      // honour both shapes rather than assuming success from a 200.
      if (!res.ok) {
        setGitError({ message: "Uloženie zmien zlyhalo — zmeny zostali neuložené.", detail: res.error });
        return;
      }
      const gs = await refreshGitStatus();
      if (gs && !gs.clean) {
        setGitError({ message: "Uloženie prebehlo, ale projekt má stále neuložené zmeny." });
      }
    } catch (err: unknown) {
      setGitError(humanizeApiError(err, "Uloženie zmien zlyhalo"));
    } finally {
      setGitBusy(false);
    }
  }

  // "Zahodiť" — discard all pending changes (destructive; the guard confirms first).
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
      if (gs && !gs.clean) {
        setGitError({ message: "Zahodenie prebehlo, ale projekt má stále neuložené zmeny." });
      }
    } catch (err: unknown) {
      setGitError(humanizeApiError(err, "Zahodenie zmien zlyhalo"));
    } finally {
      setGitBusy(false);
    }
  }

  function validate(): boolean {
    const next: Record<string, string> = {};
    const v = versionNumber.trim();
    if (!v) {
      next.versionNumber = "Číslo verzie je povinné.";
    } else if (!/^\d+\.\d+\.\d+$/.test(v)) {
      // Audit Theme 5: without a format guard, "v1"/"verzia 1" passed and later silently broke the on-disk
      // spec path (docs/specs/versions/v<N>/…). Require bare semver so the version folder is always valid.
      next.versionNumber = 'Číslo verzie musí byť v tvare 1.2.3 (len čísla a bodky — bez písmena „v" a bez medzier).';
    }
    // STEP 2: Zadanie is OPTIONAL — a blank brief is valid; the Špecifikácia is then built from the
    // Riadiace-centrum conversation from scratch (no not-empty gate here).
    setErrors(next);
    return Object.keys(next).length === 0;
  }

  // Step 1 (design §4.3): create the version row + persist the Zadanie to customer-requirements.md.
  // Reveals the "Spustiť tvorbu špecifikácie" action; does NOT auto-start the build ("no autopilot").
  async function handleSaveZadanie(e: React.FormEvent) {
    e.preventDefault();
    await saveVersionAndZadanie(zadanie.trim(), zadanieZDisku !== null ? { basedOn: zadanieZDisku } : undefined);
  }

  // DEV-40: one path for „Uložiť Zadanie" and for the conflict choices (Nahradiť / Doplniť) — the header edits
  // (ICCINT-91) and the „version already created" memory (ICCINT-71) apply to all of them alike.
  async function saveVersionAndZadanie(
    content: string,
    writeOpts?: { basedOn?: string; replaceExisting?: boolean },
  ) {
    if (!project || !validate()) return;
    setFormError(null);
    setSaving(true);
    try {
      // ICCINT-71 (druhé kolo): verzia sa zakladá PRED zápisom Zadania, takže keď zápis odmietneme, verzia
      // už existuje — a ďalší pokus by padol na „verzia už existuje". Zmerané na 0.2.0 07.09.2026: formulár
      // sa zasekol. Keď je založená, druhý pokus ju len použije.
      //
      // ⚠️ ICCINT-91: „len ju použiť" znamenalo aj ZAHODIŤ všetko, čo Manažér medzitým v hlavičke prepísal.
      // Polia Číslo verzie, Názov a Cieľový dátum zostávajú po neúspechu zapisovateľné, ale ich obsah sa
      // už neposielal. Zmerané 09.09.2026 na NEX Manager 1.1.0: Director po prvom neúspechu prepísal názov
      // na „Inštalovateľná aplikácia PWA", uložil — a v evidencii zostal pôvodný. Nikde sa to nepovedalo.
      // Pole, ktoré sa dá písať a nič nerobí, je horšie než pole zamknuté.
      let v: Version;
      if (createdVersion) {
        const zmeny: VersionUpdate = {};
        if (versionNumber.trim() !== createdVersion.version_number) zmeny.version_number = versionNumber.trim();
        if (name.trim() !== (createdVersion.name ?? "")) zmeny.name = name.trim();
        if ((targetDate || "") !== (createdVersion.target_date ?? "")) zmeny.target_date = targetDate;
        if (zadanie.trim() !== (createdVersion.description ?? "")) zmeny.description = zadanie.trim();
        v = Object.keys(zmeny).length > 0 ? await updateVersion(createdVersion.id, zmeny) : createdVersion;
      } else {
        const founded = await createVersion(project.id, {
          version_number: versionNumber.trim(),
          name: name.trim() || undefined,
          // The version's free-text intent mirrors the Zadanie so the version list shows a summary.
          description: zadanie.trim() || undefined,
          target_date: targetDate || undefined,
          work_kind: workKind,
          // DEV-1109: the picked tickets the list still shows go in with it — a refused one founds nothing.
          ticket_ids: pickedTickets.filter((id) => unassigned.tickets?.some((t) => t.issue_id === id)),
        });
        setFoundedTickets(foundedNotices(founded.tickets, PICKED_BECOME));
        v = founded;
      }
      setCreatedVersion(v);
      // DEV-538: a version founded on a change Sprievodca leads — the idea's ticket goes into it.
      if (!createdVersion && project) void versionFoundedOnJourney(v.id, project.slug);
      // Persist the brief to the spec tree the Príprava phase reads — ONLY when non-empty. A blank Zadanie
      // writes NO customer-requirements.md (STEP 2): the directive's "read it IF EXISTS" stays a clean
      // present/absent test, never present-but-empty.
      if (content) await (writeOpts ? writeZadanie(v.id, content, writeOpts) : writeZadanie(v.id, content));
      if (content !== zadanie.trim()) setZadanie(content);
      setExistingZadanie(null);
      setSavedVersion(v);
      zadanieDraft.clear();
    } catch (err: unknown) {
      // ICCINT-71: „zadanie už existuje" NIE je chyba na zahodenie do všeobecnej hlášky. 07.09.2026 tento
      // formulár ticho zapísal jednu vetu cez 71-riadkovú zákaznícku špecifikáciu — Manažér videl prázdne
      // pole a nemal ako vedieť. Engine to teraz odmietne (409) a vráti, čo tam je; ukážeme mu to a nechá
      // rozhodnúť sa jeho. Hádať za neho je presne to, čo tú prácu zmazalo.
      const clash = briefClashOf(err);
      // DEV-175: the engine founds no version over unsaved work; when the tree got dirty after the page looked, its
      // answer carries what is unsaved — the guard above shows it with Uložiť / Zahodiť.
      const refusal = unsavedWorkOf(err);
      if (clash) {
        // DEV-40: the conflict panel says it, with the text and the three choices — not a second red line.
        setExistingZadanie({ text: clash.existing, origin: "clash", message: clash.message });
      } else if (refusal?.status) {
        setGitStatus(refusal.status);
      } else if (refusal) {
        setFormError({ message: refusal.message });
      } else {
        setFormError(humanizeApiError(err, "Uloženie Zadania zlyhalo"));
      }
    } finally {
      setSaving(false);
    }
  }

  // Step 2 (design §2.1 / §4.3): begin the Príprava phase — pin the project+version (the AI Agent
  // tab + Vývoj board are pin-scoped), trigger the engine ``start`` action (which injects the
  // Príprava init prompt "Načítaj zadanie a začni prípravu špecifikácie"), then open the AI Agent
  // tab so the Manažér watches the interactive spec dialogue live.
  async function handleStart() {
    if (!project || !savedVersion) return;
    setFormError(null);
    setStarting(true);
    try {
      await postPipelineActionApi(savedVersion.id, { action: "start" });
      setSelectedProject({ slug: project.slug, name: project.name });
      setSelectedVersion({ versionId: savedVersion.id, versionNumber: savedVersion.version_number });
      navigate("/ai-agent");
    } catch (err: unknown) {
      setFormError(humanizeApiError(err, "Spustenie tvorby špecifikácie zlyhalo"));
      setStarting(false);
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

  return (
    <div className="flex flex-col h-full">
      {/* Header */}
      <div className="flex-shrink-0 px-6 py-4 border-b border-[var(--color-border-default)] flex items-center gap-3 bg-[var(--color-canvas)]">
        <button
          onClick={() => navigate(`/projects/${slug}`)}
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

      {/* Scrollable form */}
      <div className="flex-1 overflow-y-auto px-6 py-6">
        {/* DEV-774 — the page uses the width beside the menu, as every page (DEV-332); no centred column */}
        <div>
          {/* v4.0.25 dirty-tree guard — blocks founding until the tree is clean; resolve it first.
              The error of a failed commit / discard / re-check renders right under the card: the
              guard has no error slot of its own, and a swallowed failure looked like a dead button. */}
          {!savedVersion && (isDirty || gitError) && (
            <div className="mb-5 space-y-2">
              {isDirty && gitStatus && (
                <DirtyTreeGuard
                  status={gitStatus}
                  busy={gitBusy}
                  onCommit={handleCommitTree}
                  onDiscard={handleDiscardTree}
                />
              )}
              {gitError && (
                <div className="rounded-lg bg-[var(--color-state-error-bg)] border border-[var(--color-state-error-bg)] p-3">
                  <ErrorNote error={gitError} />
                  {/* The way out. `treeUnverified` disables "Uložiť Zadanie", and the only controls that
                      cleared it lived in DirtyTreeGuard — which renders solely for a DIRTY tree, a state a
                      failed check can never reach (the status stays null). So a single failed preflight
                      disabled founding for good, greyed and unexplained, with nothing on screen to press. */}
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
          {/* DEV-492: what is founded — the same page, the same guard above; DEV-1109: its tickets picked on it too. */}
          {!savedVersion && (
            <fieldset className="mb-5">
              <legend className="mb-2 text-sm font-medium text-[var(--color-text-secondary)]">Čo zakladáš</legend>
              <div className="flex flex-wrap gap-4 text-sm text-[var(--color-text-primary)]">
                <label className="inline-flex items-center gap-2">
                  <input
                    type="radio"
                    name="version-or-fix"
                    checked={kind === "version"}
                    onChange={() => setKind("version")}
                  />
                  Riadna verzia
                </label>
                <label
                  className="inline-flex items-center gap-2"
                  title={hasFinished ? undefined : FAST_FIX_NEEDS_A_FINISHED_VERSION}
                >
                  <input
                    type="radio"
                    name="version-or-fix"
                    checked={kind === "fast_fix"}
                    disabled={!hasFinished}
                    onChange={() => setKind("fast_fix")}
                  />
                  Rýchla oprava
                </label>
              </div>
              {!hasFinished && (
                <p className="mt-1 text-[11px] text-[var(--color-text-muted)]">{FAST_FIX_NEEDS_A_FINISHED_VERSION}</p>
              )}
            </fieldset>
          )}
          {kind === "fast_fix" && hasFinished && project ? (
            <FastFixFounding
              projectId={project.id}
              blocked={isDirty || treeUnverified}
              slug={slug ?? ""}
              onFounded={(v) => navigate(`/projects/${slug}/versions/${v.id}`)}
              onUnsaved={(refusal) => (refusal.status ? setGitStatus(refusal.status) : setFormError({ message: refusal.message }))}
            />
          ) : (
          <>
          {/* DEV-254: a project built without a template may be put onto one — only once the tree is clean. */}
          {!isDirty && !savedVersion && project && templateConversionApplies(project) && (
            <div className="mb-5">
              <AppTemplateConversionPrompt projectId={project.id} onConverted={handleConverted} />
            </div>
          )}
          {converted && (
            <p className="mb-5 rounded-lg border border-[var(--color-border-default)] p-3 text-sm text-[var(--color-text-secondary)]">
              {converted}
            </p>
          )}
          {/* Upgrade offers — only once the tree is clean (resolve pending work first); DEV-379: the same component as the
              technical team's brief on the project's page. */}
          {project && (
            <LibraryUpgradeOffers
              projectId={project.id}
              hasTemplate={!!project.template}
              clean={!isDirty}
              hidden={!!savedVersion}
              reloadKey={upgradesKey}
              afterwards={async () => {
                await refreshGitStatus();
                setUpgradedKey((k) => k + 1);
              }}
            />
          )}
          <form onSubmit={handleSaveZadanie} noValidate className="space-y-5">

            {/* Version number + Name */}
            <div className="grid grid-cols-2 gap-3">
              <div>
                <div className="flex items-center gap-2 mb-1">
                  <label className="block text-sm font-medium text-[var(--color-text-secondary)]">
                    Číslo verzie *
                  </label>
                  {!versionManual && versionNumber && !savedVersion && (
                    <span className="text-[10px] text-[var(--color-text-link)] font-normal">automaticky navrhnuté</span>
                  )}
                </div>
                <input
                  ref={verRef}
                  type="text"
                  placeholder="0.1.0"
                  autoComplete="off"
                  spellCheck={false}
                  disabled={!!savedVersion}
                  value={versionNumber}
                  onChange={(e) => {
                    setVersionNumber(e.target.value);
                    setVersionManual(true);
                    versionManualRef.current = true;
                    if (errors.versionNumber) setErrors((er) => ({ ...er, versionNumber: "" }));
                  }}
                  className={`${inputCls} font-mono disabled:opacity-60 ${errors.versionNumber ? "border-[var(--color-state-error-bg)]" : ""}`}
                />
                {errors.versionNumber && (
                  <p className="mt-1 text-xs text-[var(--color-status-error)]">{errors.versionNumber}</p>
                )}
                <p className="mt-1 text-[11px] text-[var(--color-text-muted)]">Prvá verzia = 0.1.0 · 1.0.0 = prvé produkčné vydanie</p>
              </div>
              <div>
                <label className="block text-sm font-medium text-[var(--color-text-secondary)] mb-1">
                  Názov <span className="text-[var(--color-text-muted)] font-normal text-xs">(voliteľné)</span>
                </label>
                <input
                  lang="sk"
                  spellCheck={true}
                  type="text"
                  placeholder="napr. platobný modul"
                  value={name}
                  disabled={!!savedVersion}
                  onChange={(e) => setName(e.target.value)}
                  className={`${inputCls} disabled:opacity-60`}
                />
              </div>
            </div>

            {/* Target date */}
            <div>
              <label className="block text-sm font-medium text-[var(--color-text-secondary)] mb-1">
                Cieľový dátum <span className="text-[var(--color-text-muted)] font-normal text-xs">(voliteľné)</span>
              </label>
              <input
                type="date"
                value={targetDate}
                disabled={!!savedVersion}
                onChange={(e) => setTargetDate(e.target.value)}
                className={`${inputCls} disabled:opacity-60`}
              />
            </div>

            {/* DEV-50 — whether the delivered-token statement bills this version. */}
            <WorkKindChoice name="version-kind" value={workKind} onChange={setWorkKind} disabled={!!savedVersion} />

            {/* Zadanie — the free-text brief, the MAIN input (design §4.3). Saved to
                docs/specs/versions/v<N>/customer-requirements.md; the Príprava phase reads it. */}
            <div>
              <label className="block text-sm font-medium text-[var(--color-text-secondary)] mb-1">
                Zadanie{" "}
                <span className="ml-1 text-[var(--color-text-muted)] font-normal text-xs">(nepovinné — brief; voľný text)</span>
              </label>
              {zadanieDraft.restored && zadanie === zadanieDraft.text && !savedVersion && (
                <p className="text-[11px] text-[var(--color-text-muted)]">{RESTORED_DRAFT_LABEL}</p>
              )}
              <textarea
                data-draft="zadanie-novej-verzie"
                lang="sk"
                spellCheck={true}
                rows={8}
                placeholder="Opíš, čo má verzia priniesť. Napr.: Pridať platobný modul cez Tatra banku. Zákazník potrebuje automatické párovanie platieb s faktúrami a emailové notifikácie. Cieľ: funkčné platby pre pilotného zákazníka do konca mája. (Staviteľ zadanie systematizuje a v Príprave sa doptá na nejasnosti.)"
                value={zadanie}
                disabled={!!savedVersion}
                onChange={(e) => {
                  setZadanie(e.target.value);
                  zadanieDraft.setText(e.target.value);
                  if (errors.zadanie) setErrors((er) => ({ ...er, zadanie: "" }));
                }}
                className={`${inputCls} resize-none leading-relaxed disabled:opacity-60 ${errors.zadanie ? "border-[var(--color-state-error-bg)]" : ""}`}
              />
              {errors.zadanie ? (
                <p className="mt-1 text-xs text-[var(--color-status-error)]">{errors.zadanie}</p>
              ) : writtenBrief !== null && zadanie === writtenBrief ? (
                <p className="text-[11px] text-[var(--color-text-secondary)] mt-1.5">
                  Zadanie zostavilo NEX Studio Visual z povýšenia knižníc a ich zápisov zmien; tikety, ktoré do verzie zaradíš, sú
                  tiež jej súčasťou. Stačí ho uložiť; doplniť ho môžeš, nemusíš.
                </p>
              ) : (
                <p className="text-[11px] text-[var(--color-text-muted)] mt-1.5">
                  Nepovinné. Ak Zadanie vyplníš, uloží sa ako vstup pre Prípravu; ak ho necháš prázdne,
                  Špecifikáciu postavíte od nuly v rozhovore v Riadiacom centre.
                </p>
              )}
            </div>

            {/* DEV-1109: the open tickets no version solves yet — picked here, they go in as the version is founded; once
                it is, what went in (and what Plane did not follow) is said instead. */}
            {createdVersion ? (
              <TicketNotices notices={foundedTickets} />
            ) : (
              <UnassignedTicketList
                tickets={unassigned.tickets}
                error={unassigned.error}
                picked={pickedTickets}
                onPickedChange={setPickedTickets}
                hint={`Vybrané tikety sa zaradia do verzie pri uložení Zadania — tou istou cestou ako „Zaradiť do verzie“ na karte „Plane tikety“. ${PICKED_BECOME}`}
                disabled={saving}
              />
            )}

            {/* Error banner */}
            <ErrorNote
              error={formError}
              className="rounded-lg bg-[var(--color-state-error-bg)] border border-[var(--color-state-error-bg)] p-3"
            />
            {/* ICCINT-71: čo už na disku je — VIDITEĽNE, nie ako veta o tom, že tam čosi je. Manažér
                stratil 71-riadkovú špecifikáciu preto, že formulár mu ukázal prázdne pole; jediná
                skutočná náprava je, že to isté pole mu ukáže obsah a nechá ho rozhodnúť sa. */}
            {/* DEV-40: a clash at saving — the disk text with the three choices, nothing written without a click. */}
            {existingZadanie?.origin === "clash" && (
              <BriefConflictPanel
                clash={{
                  existing: existingZadanie.text,
                  message: existingZadanie.message ?? "Pre túto verziu už zadanie existuje.",
                }}
                busy={saving}
                onReplace={() => saveVersionAndZadanie(zadanie.trim(), { replaceExisting: true })}
                onAppend={() =>
                  saveVersionAndZadanie(appendBrief(existingZadanie.text, zadanie), { basedOn: existingZadanie.text })
                }
                onTakeOver={() => {
                  setZadanie(existingZadanie.text);
                  setZadanieZDisku(existingZadanie.text);
                  setExistingZadanie(null);
                  setFormError(null);
                }}
              />
            )}
            {existingZadanie?.origin === "peek" && (
              <div className="rounded-lg border border-[var(--color-border)] p-3 space-y-2">
                {/* ⚠️ Žiadne vlastné počítanie riadkov — počet povie engine v hláške; tu je samotný text. */}
                <p className="text-sm text-[var(--color-role-version,currentColor)]">{`Pre verziu ${versionNumber.trim()} už na disku pripravené zadanie leží:`}</p>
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
                  <span className="text-xs opacity-70">
                    Alebo ho nechaj tak a napíš vlastné — prepísať sa ti ho nepodarí omylom.
                  </span>
                </div>
              </div>
            )}



            {/* Saved confirmation — shown after step 1 succeeds. */}
            {savedVersion && (
              <div className="flex items-center gap-2 rounded-lg bg-[var(--color-state-success-bg)] border border-[var(--color-state-success-bg)] p-3 text-sm text-[var(--color-state-success-fg)]">
                <svg className="w-4 h-4 shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 13l4 4L19 7" />
                </svg>
                Zadanie uložené pre verziu <span className="font-mono text-[var(--color-role-version,currentColor)]">{savedVersion.version_number}</span>. Spusti tvorbu
                špecifikácie alebo otvor verziu.
              </div>
            )}

            {/* v4.0.25: while the tree is dirty, founding is blocked — resolve the guard above first. */}
            {isDirty && !savedVersion && (
              <p className="text-[12px] text-[var(--color-state-warning-fg)]">
                Najprv vyrieš neuložené zmeny hore, potom môžeš založiť verziu.
              </p>
            )}

            {/* Actions */}
            {!savedVersion ? (
              // Step 1 — save the Zadanie.
              <div className="flex gap-3 pt-1">
                <button
                  type="button"
                  onClick={() => navigate(`/projects/${slug}`)}
                  className="flex-1 px-4 py-2 text-sm text-[var(--color-text-secondary)] border border-[var(--color-border-default)] rounded-lg hover:bg-[var(--color-surface-hover)] transition-colors"
                >
                  Zrušiť
                </button>
                <button
                  type="submit"
                  disabled={saving || !project || isDirty || treeUnverified}
                  title={
                    treeUnverified
                      ? "Nepodarilo sa overiť, či projekt nemá neuložené zmeny — skús to znova."
                      : isDirty
                        ? "Projekt má neuložené zmeny — najprv ich ulož alebo zahoď."
                        : undefined
                  }
                  className="flex-1 flex items-center justify-center gap-2 px-4 py-2 text-sm font-medium text-white bg-primary-600 hover:bg-primary-500 disabled:opacity-50 disabled:cursor-not-allowed rounded-lg transition-colors"
                >
                  {saving ? (
                    <>
                      <svg className="w-4 h-4 animate-spin" fill="none" viewBox="0 0 24 24">
                        <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
                        <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z" />
                      </svg>
                      Ukladám…
                    </>
                  ) : (
                    <>
                      <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 13l4 4L19 7" />
                      </svg>
                      Uložiť Zadanie
                    </>
                  )}
                </button>
              </div>
            ) : (
              // Step 2 — begin Príprava (no autopilot — design §4.3).
              <div className="flex gap-3 pt-1">
                <button
                  type="button"
                  onClick={() => navigate(`/projects/${slug}/versions/${savedVersion.id}`)}
                  className="flex-1 px-4 py-2 text-sm text-[var(--color-text-secondary)] border border-[var(--color-border-default)] rounded-lg hover:bg-[var(--color-surface-hover)] transition-colors"
                >
                  Otvoriť verziu
                </button>
                <button
                  type="button"
                  onClick={handleStart}
                  disabled={starting}
                  className="flex-1 flex items-center justify-center gap-2 px-4 py-2 text-sm font-medium text-white bg-primary-600 hover:bg-primary-500 disabled:opacity-50 disabled:cursor-not-allowed rounded-lg transition-colors"
                >
                  {starting ? (
                    <>
                      <svg className="w-4 h-4 animate-spin" fill="none" viewBox="0 0 24 24">
                        <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
                        <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z" />
                      </svg>
                      Spúšťam…
                    </>
                  ) : (
                    <>
                      <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M14.752 11.168l-3.197-2.132A1 1 0 0010 9.87v4.263a1 1 0 001.555.832l3.197-2.132a1 1 0 000-1.664z" />
                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
                      </svg>
                      {actionLabel(null, "start")}
                    </>
                  )}
                </button>
              </div>
            )}

          </form>
          </>
          )}
        </div>
      </div>
    </div>
  );
}
