// DedoBriefBar — zadanie od Deda pre prácu, ktorá sa ešte NEZAČALA (ICCINT-152).
//
// Dvojička k DedoProposalBar, ktorý to isté robí na obrazovke bežiacej stavby. Rozdiel je jediný a je to
// celý dôvod, prečo tento panel vznikol: tam už stavba beží, tu ešte nie — a práve vtedy je zadanie
// najpotrebnejšie.
//
// 25.09.2026 prestalo na MÁGERSTAVE fungovať spúšťanie NEX Inboxu z NEX Managera. Oprava patrila do
// NEX Inboxu a Director požiadal: „zapíš to zadanie do kokpitu ako návrh." Nešlo to — Dedove dvere vedia
// položiť návrh len na rozbehnutú stavbu, teda práve vtedy, keď už zadanie netreba. Text mu Dedo musel
// podať do ruky, aby ho pri spúšťaní rýchlej opravy vložil. Presne tomu mal ten mechanizmus zabrániť.
//
// ČO SA NEMENÍ: kto rozhoduje. Dedo text POLOŽÍ; verzia vzniká až kliknutím Manažéra, pod jeho účtom,
// tou istou cestou, akou by formulár vyplnil sám. Panel je preto editovateľný a má dve tlačidlá — spustiť
// alebo zamietnuť. „Manažér rozhoduje" a „Manažér prepisuje" nie je to isté; odpadá len to druhé.
//
// ČO VIDÍ, TO SA STANE: obe tlačidlá nesú identifikátor zadania, ktoré má na obrazovke. Keby Dedo medzitým
// napísal novšie, server odmietne (409) namiesto zámeny — a panel vtedy načíta to nové a povie prečo.

import { useCallback, useEffect, useState } from "react";
import { Lightbulb, Send, X } from "lucide-react";

import { useAutoGrowTextarea } from "@/hooks/useAutoGrowTextarea";
import { useDraft, draftKey } from "@/hooks/useDraft";
import { ApiError } from "@/services/api";
import {
  getGitStatusApi,
  getProjectDedoProposalApi,
  rejectProjectDedoProposalApi,
  sendProjectDedoProposalApi,
  type DedoProjectProposal,
} from "@/services/api/projects";
import { humanizeApiError, type HumanError } from "@/services/apiError";
import ErrorNote from "@/components/common/ErrorNote";
import LibraryUpgradeOffers from "@/components/controlCenter/LibraryUpgradeOffers";
import UnsavedWorkPanel from "@/components/controlCenter/UnsavedWorkPanel";
import { unsavedWorkOf, type UnsavedWorkRefusal } from "@/components/controlCenter/unsavedWork";
import { WARNING_CHROME } from "@/components/common/WarningActionBar";

// Čo tlačidlo spraví, povedané ako dôsledok — nie ako sloveso enginu. Manažér si akciu nevyberá; zadanie
// ju nesie a panel mu len povie, čo stlačenie znamená.
const ACTION_COPY: Record<string, { button: string; effect: string }> = {
  new_version: {
    button: "Založiť novú verziu",
    effect: "Verzia vznikne ako koncept s týmto zadaním v popise. Nič sa nerozbehne — spustíš ju, keď budeš chcieť.",
  },
};

/** DEV-206 — sent with the number of a version that has not started yet (a new project's 0.1.0), the brief fills it. */
function fillCopy(versionNumber: string): { button: string; effect: string } {
  return {
    button: `Doplniť verziu ${versionNumber}`,
    effect:
      `Zadanie sa zapíše do pripravenej verzie ${versionNumber}, ktorá sa ešte nezačala — nová verzia nevznikne. ` +
      "Nič sa nerozbehne — spustíš ju, keď budeš chcieť.",
  };
}

const FALLBACK_COPY = {
  button: "Použiť zadanie",
  effect: "Zo zadania vznikne nová verzia.",
};

/** DEV-492 — a fast fix brief written before the one way for every version; it is declined, not sent. */
const FAST_FIX_BEFORE =
  "Rýchla oprava sa už zo zadania nespúšťa — zakladá sa ako verzia a spúšťa sa z tiketov, ktoré do nej zaradíš. " +
  "Zadanie zamietni; Dedo z neho založí tiket.";

/** DEV-149 — the shape a version number has (the same one the new-version screen asks for). */
const VERSION_NUMBER_RE = /^\d+\.\d+\.\d+$/;

interface Props {
  projectId: string;
  /** DEV-379: the project is on an app template — a new version founded here is offered the newer template too. */
  hasTemplate: boolean;
  proposal: DedoProjectProposal | null;
  /** Nahradí zadanie tým, čo hovorí server — alebo `null`, keď už žiadne nie je. */
  onProposal: (proposal: DedoProjectProposal | null) => void;
  /** Kam ísť, keď z zadania vznikla verzia — DEV-623: s vetami o tiketoch zadania, ktoré sa do nej nezaradili. */
  onVersion: (versionId: string, warnings: string[]) => void | Promise<void>;
  /** DEV-452: changes when the template was upgraded elsewhere on the page — the offers and the tree read again. */
  reloadKey?: number;
}

export default function DedoBriefBar({ projectId, hasTemplate, proposal, onProposal, onVersion, reloadKey }: Props) {
  const proposalId = proposal?.id ?? null;
  const tickets = proposal?.tickets ?? [];

  // Jeho úpravy prežijú odchod z obrazovky. Bez toho by sa vrátil k nedotknutému originálu a odoslal
  // znenie, proti ktorému sa už raz rozhodol, v presvedčení, že je jeho.
  const draft = useDraft(draftKey(`zadanie.${proposalId ?? "none"}`, projectId));
  const text = draft.text || (proposal?.content ?? "");
  const setText = draft.setText;
  const [busy, setBusy] = useState<"send" | "reject" | null>(null);
  const [error, setError] = useState<HumanError | null>(null);
  // Prečo sa obrazovka zmenila pod rukami. Držané oddelene od `error`: po odmietnutí nasleduje načítanie
  // nového zadania, ktoré `error` vyčistí — a vysvetlenie by zmizlo v tej istej chvíli ako dôvod.
  const [staleNotice, setStaleNotice] = useState<string | null>(null);
  // DEV-175: the engine founds no version over unsaved work — the Manažér saves or discards it here, then sends again.
  const [unsaved, setUnsaved] = useState<UnsavedWorkRefusal | null>(null);
  // DEV-56: a fast fix starts only with the Manažér's work kind, as in the „Rýchla oprava“ dialog — the
  // delivered-token statement bills by it, and the cockpit never guesses it.
  // DEV-149: the number a new version is founded with, shown before the click and his to change. On 19.10.2026 the
  // cockpit founded NEX Inbox 2.0.0 for a brief that proposed 1.10.0 — the Manažér never saw the number.
  const [versionNumber, setVersionNumber] = useState(proposal?.version_number ?? "");
  // Háčiky musia bežať PRED skorým návratom nižšie — háčik za podmieneným návratom React zakazuje.
  const growRef = useAutoGrowTextarea(text);
  // DEV-379: whether the project's working tree is clean — the upgrade offers of a new version wait until it is
  // (``null`` while unknown or unreadable: unknown is not clean).
  const [treeClean, setTreeClean] = useState<boolean | null>(null);
  const foundsVersion = proposal?.proposed_action === "new_version";
  const readTree = useCallback(async () => {
    try {
      setTreeClean((await getGitStatusApi(projectId)).clean);
    } catch {
      setTreeClean(null);
    }
  }, [projectId]);
  useEffect(() => {
    if (foundsVersion) void readTree();
  }, [foundsVersion, proposalId, readTree, reloadKey]);

  useEffect(() => {
    if (proposalId) {
      draft.clear();
      setError(null);
      setVersionNumber(proposal?.version_number ?? "");
    }
  }, [proposalId]); // eslint-disable-line react-hooks/exhaustive-deps

  // Poctivé už z konštrukcie: keď zadanie nie je, panel sa NEVYKRESLÍ. Stránka projektu potom vyzerá
  // presne tak, ako vyzerala doteraz — a väčšinu času Dedo nič nenavrhuje.
  if (!proposal) return null;

  const decidingAbout = proposal.id;
  // DEV-492: a fast fix brief from before — a fast fix is founded as a version and started from its tickets now.
  const fastFixBefore = proposal.proposed_action === "fast_fix";
  const needsNumber = proposal.proposed_action === "new_version";
  const fills = needsNumber && proposal.unstarted_version_numbers.includes(versionNumber.trim());
  const copy = fills ? fillCopy(versionNumber.trim()) : (ACTION_COPY[proposal.proposed_action] ?? FALLBACK_COPY);
  const edited = text.trim() !== proposal.content.trim();
  const numberOk = !needsNumber || VERSION_NUMBER_RE.test(versionNumber.trim());
  const canSend = busy === null && text.trim().length > 0 && !fastFixBefore && numberOk;

  async function handleFailure(err: unknown, phrase: string): Promise<void> {
    // Before the „proposal changed“ 409 below: this one is about the project's work, and the brief stays open.
    const refusal = unsavedWorkOf(err);
    if (refusal) {
      setUnsaved(refusal);
      return;
    }
    if (err instanceof ApiError && err.status === 409) {
      setStaleNotice(err.message || "Zadanie sa medzitým zmenilo.");
      setError(null);
      try {
        onProposal(await getProjectDedoProposalApi(projectId));
      } catch {
        // Načítanie je zdvorilosť, nie záruka — nikdy nesmie prehltnúť vysvetlenie.
      }
      return;
    }
    setError(humanizeApiError(err, phrase));
  }

  async function send() {
    if (!canSend) return;
    setError(null);
    setStaleNotice(null);
    setUnsaved(null);
    setBusy("send");
    try {
      const vysledok = needsNumber
        ? await sendProjectDedoProposalApi(projectId, decidingAbout, text.trim(), versionNumber.trim())
        : await sendProjectDedoProposalApi(projectId, decidingAbout, text.trim());
      onProposal(null);
      await onVersion(vysledok.version_id, vysledok.warnings ?? []);
    } catch (err: unknown) {
      await handleFailure(err, "Spustenie zo zadania zlyhalo");
    } finally {
      setBusy(null);
    }
  }

  async function reject() {
    if (busy !== null) return;
    setError(null);
    setStaleNotice(null);
    setBusy("reject");
    try {
      await rejectProjectDedoProposalApi(projectId, decidingAbout);
      onProposal(null);
    } catch (err: unknown) {
      await handleFailure(err, "Zamietnutie zadania zlyhalo");
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="mb-6 rounded-xl border border-[var(--color-border-default)] bg-[var(--color-surface)] overflow-hidden">
      {/* OD KOHO to je — povedané prvé, lebo text nie je Manažérov a nikdy ho nesmie spustiť v domnení,
          že bol. Jantárová: niečo na zváženie, nie chyba a nie zelená. */}
      <div
        className={`flex items-center gap-2 ${WARNING_CHROME} px-4 py-2.5 text-sm font-semibold text-[var(--color-state-warning-fg)]`}
      >
        <Lightbulb className="h-4 w-4 flex-shrink-0" aria-hidden="true" />
        <span>Dedo (náš technický tím) pripravil zadanie pre tento projekt</span>
      </div>

      <div className="flex flex-col gap-2 px-4 py-3">
        {staleNotice && (
          <p
            role="status"
            className="rounded-md border-l-2 border-[var(--color-state-warning-fg)] bg-[var(--color-state-warning-bg)] px-3 py-2 text-xs text-[var(--color-text-secondary)]"
          >
            {staleNotice}
          </p>
        )}

        <p className="text-xs text-[var(--color-text-muted)]">
          Text napísal Dedo — zatiaľ sa NIČ nezačalo a Staviteľ o ňom nevie. Môžeš ho upraviť alebo doplniť;
          spustiť ho môžeš len ty. {copy.effect}
        </p>

        {/* DEV-623: the DEV tickets the brief was written from — the version founded from it solves them. */}
        {tickets.length > 0 && (
          <div className="text-xs text-[var(--color-text-secondary)]">
            <p>Zadanie rieši tieto tikety — zaradia sa do verzie spolu s ním:</p>
            <ul aria-label="Tikety zadania" className="mt-1 flex flex-col gap-0.5">
              {tickets.map((t) => (
                <li key={t.identifier}>
                  {t.url ? (
                    <a
                      href={t.url}
                      target="_blank"
                      rel="noreferrer"
                      className="font-mono text-[var(--color-accent-primary)] underline pointer-coarse:min-h-11"
                    >
                      {t.identifier}
                    </a>
                  ) : (
                    <span className="font-mono text-[var(--color-role-code,currentColor)]">{t.identifier}</span>
                  )}{" "}
                  — {t.title}
                </li>
              ))}
            </ul>
          </div>
        )}

        <textarea
          data-draft="zadanie-od-deda"
          lang="sk"
          spellCheck={true}
          ref={growRef}
          rows={3}
          value={text}
          onChange={(e) => setText(e.target.value)}
          disabled={busy !== null}
          aria-label="Zadanie od Deda"
          className="w-full resize-none rounded-lg border border-[var(--color-border-strong)] bg-[var(--color-canvas)] px-3 py-1.5 text-xs text-[var(--color-text-primary)] placeholder-[var(--color-text-muted)] focus:border-primary-500 focus:outline-none disabled:opacity-60"
        />

        {edited && (
          <p className="text-xs text-[var(--color-text-muted)]">
            Text si upravil — použije sa tvoje znenie. Pôvodný Dedov text zostáva zapísaný.
          </p>
        )}

        {needsNumber && (
          <label className="flex items-center gap-2 text-xs text-[var(--color-text-secondary)]">
            Číslo verzie
            <input
              type="text"
              value={versionNumber}
              onChange={(e) => setVersionNumber(e.target.value)}
              disabled={busy !== null}
              aria-label="Číslo verzie"
              aria-invalid={!numberOk}
              spellCheck={false}
              autoComplete="off"
              className="w-28 rounded-lg border border-[var(--color-border-strong)] bg-[var(--color-canvas)] px-2 py-1 font-mono text-xs text-[var(--color-text-primary)] focus:border-primary-500 focus:outline-none disabled:opacity-60"
            />
            {!numberOk && <span className="text-[var(--color-state-error-fg)]">v tvare 1.2.3</span>}
          </label>
        )}

        {/* DEV-379: a new version founded here is offered the same upgrades as on the „Nová verzia“ page. */}
        {needsNumber && (
          <LibraryUpgradeOffers
            projectId={projectId}
            hasTemplate={hasTemplate}
            clean={treeClean === true}
            reloadKey={reloadKey}
            afterwards={readTree}
          />
        )}

        {fastFixBefore && (
          <p className="text-xs text-[var(--color-state-warning-fg)]">{FAST_FIX_BEFORE}</p>
        )}

        <div className="flex items-center justify-end gap-2">
          <button
            type="button"
            onClick={reject}
            disabled={busy !== null}
            className="flex shrink-0 items-center gap-1.5 rounded-lg border border-[var(--color-border-strong)] px-3 py-1.5 text-xs font-medium text-[var(--color-text-secondary)] transition-colors hover:bg-[var(--color-surface-hover)] disabled:cursor-not-allowed disabled:opacity-50"
          >
            <X className="h-3.5 w-3.5" aria-hidden="true" />
            {busy === "reject" ? "Zamietam…" : "Zamietnuť zadanie"}
          </button>
          <button
            type="button"
            onClick={send}
            disabled={!canSend}
            className="flex shrink-0 items-center gap-1.5 rounded-lg bg-primary-600 px-4 py-1.5 text-xs font-medium text-white transition-colors hover:bg-primary-500 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <Send className="h-3.5 w-3.5" aria-hidden="true" />
            {busy === "send" ? "Spúšťam…" : copy.button}
          </button>
        </div>

        {unsaved && <UnsavedWorkPanel refusal={unsaved} />}
        <ErrorNote error={error} />
      </div>
    </div>
  );
}
