// DEV-982 — the UAT test of a version at a customer, under the UAT table: one card per change of the version's test
// guide, each saying where it stands, opened by a click to the whole description and the result — who recorded it and
// when, Tester's evidence and ticket — and recorded right there by a person. 28.12.2026 the Director: „UAT stránka je
// absolútne neprehľadná … Treba jednotlivé karty testovania spraviť prehľadnejšie, Tie karty majú byť rozklikateľné a v
// nich má byť kompletný zrozumiteľný popis testu a výsledok, Dole jednotlivé vymenované testy s postupom už sú
// bezpredmetné, Taktiež na pravej strane Poradca tiež.“ The cards replace the list „Čo otestovať vo verzii“ (DEV-90) and
// the walkthrough „Skúška so Sprievodcom“ with Poradca (DEV-539); Tester UAT (DEV-980) is run from the top of them.
//
// What the replaced parts held stays: every version the customer's UAT carries and has not accepted, each under its
// number (DEV-247, DEV-693); the customer's address in the guide's sentences (DEV-340), opened as the app is entered
// (DEV-588); a change the same for all recorded at another customer (DEV-634); a change that waits for another app or
// that the Manažér postponed (DEV-690); what to prepare (DEV-749, DEV-751); where the customer's UAT stands with its next
// step (DEV-633); the customer the strip „Rozpracované“ leads back to (DEV-694); what a UAT tester may do (DEV-769); a
// broken change found working again (DEV-839); and the ticket „Nefunguje v UAT“ (DEV-492), not twice (DEV-981).
//
// DEV-1124 — the list holds only the cards to try now: a card a newer version replaced is not there (the card that
// replaced it says which), and a card tried at the deployment to PROD stands in a grey part at the end, not counted.
// 30.12.2026 the Director: „Ak neskúšajú a ani sa nedá potom aký zmyseľ je v tom, že dávame ich do zoznamu?“ — on the
// proposal: „Súhlasím“.
//
// DEV-1331 — after Tester UAT every card that did not pass says its group, why and its one step, and one sentence above
// the cards counts them per group with the first step (UatTriage); a card outside the app marked „Vyskúša sa v PROD“
// stands in the grey part with why, and the Manažér can take it back before the acceptance.
import { useEffect, useMemo, useState } from "react";
import { AlertTriangle, ChevronRight, ExternalLink, ListChecks } from "lucide-react";
import { onServerChange } from "nex-shared";

import ErrorNote from "@/components/common/ErrorNote";
import PreparedTicketDialog, { type PreparedText } from "@/components/planeTickets/PreparedTicketDialog";
import SkusacBar from "@/components/deploy/SkusacBar";
import SkusacEvidence, { SkusacScreenshot, SkusacTicket } from "@/components/deploy/SkusacEvidence";
import UatAppLink, { type UatOpening } from "@/components/deploy/UatAppLink";
import { Linked } from "@/components/deploy/UatLinked";
import { AsAnotherPerson, UatOpenButtons } from "@/components/deploy/UatOpenLinks";
import { CardPreparation, PreparationOverview } from "@/components/deploy/UatPreparation";
import { CardTriage, GroupChip, MovedNote, TriageSummary } from "@/components/deploy/UatTriage";
import {
  CARD_ICONS,
  CARD_LABELS,
  CARD_ROWS,
  CARD_TONES,
  againInRun,
  cardState,
  cockpitFixSaid,
  comeBackOf,
  laterSaid,
  skusacResultOf,
  stateCounts,
  type CardState,
} from "@/lib/uatCards";
import { rememberUatCustomer, rememberedUatCustomer } from "@/lib/uatCustomerMemory";
import { uatTicket } from "@/lib/preparedTicket";
import { addressesOf } from "@/lib/uatAddresses";
import { changesOf, combineProgress, replacesSaid, uatStanding, versionsToTry, type Change } from "@/lib/uatTesting";
import { moveOf, newVersionTickets, sortedCardOf } from "@/lib/uatTriage";
import {
  getUatChecks,
  getUatGuide,
  markUatCardForProd,
  setUatCardGroup,
  setUatCheck,
  takeBackUatCardFromProd,
} from "@/services/api/deploy";
import { humanizeApiError, type HumanError } from "@/services/apiError";
import { useAuthStore } from "@/store/authStore";
import { useSkusacRun } from "@/hooks/useSkusacRun";
import { useWhenVisibleAgain } from "@/hooks/useWhenVisibleAgain";
import type { DeployMatrixRow, UatGuide, UatProgress } from "@/types/deploy";
import { formatDateTime } from "@/utils/format";

interface Props {
  slug: string;
  rows: DeployMatrixRow[];
  /** DEV-588: the app signs in by a ticket from NEX Manager — its addresses open through the launch. */
  byTicket: boolean;
  /** DEV-728: the app's name — its buttons say what they open. */
  appName: string;
  /** DEV-769: a UAT tester records what it found under its own name; Tester, the postponement and the acceptance are the
   *  Manažér's. */
  tester?: boolean;
  /** DEV-633: the next step of a version tried through — the page asks for the acceptance. */
  onAccept: (row: DeployMatrixRow) => void;
  /** DEV-633: the next step of an accepted version — the page opens PROD. */
  onProd: () => void;
}

/** DEV-769 — what a tester reads on a change the Manažér postponed, instead of the buttons it may not use there.
 *  @internal — exported for its test. */
export const TESTER_LEAVES_POSTPONED = "Odložil Manažér — skúša sa, až keď ho uvoľní.";

/** DEV-1124 — what the grey part at the end of the list says about its cards.
 *  @internal — exported for its test. */
export const AT_DEPLOY_APART =
  "Tieto karty sa v UAT neskúšajú a do „všetko zelené“ sa nerátajú — kroky pred nasadením a po ňom sa urobiť dajú len " +
  "pri nasadení na PROD; stránka PROD ich ponúkne po akceptovaní.";

type Check = NonNullable<UatProgress["checks"]>[number];
type Outcome = "tested" | "broken" | "postponed" | null;

/** A card belongs to one change of one version — a title may repeat across versions. */
const cardKey = (version: string, title: string) => `${version}\u0000${title}`;

const isAccepted = (row: DeployMatrixRow) =>
  !!row.uat_version && (row.accepted_versions ?? []).includes(row.uat_version);

/** DEV-595 — only a version the customer's UAT carries and has not accepted is recorded; an accepted one is read. */
const triedOnUat = (row: DeployMatrixRow, version: string) => (row.uat_versions_to_test ?? []).includes(version);
/** DEV-1129 — „ — chýbajú údaje či súbor“: the kind of reason of a card left for a person, or nothing. */
const reasonOf = (result: { reason_said?: string | null }) => (result.reason_said ? ` — ${result.reason_said}` : "");

/** The states of a card Tester left without a record — for a person, for NEX Studio Visual, or not finished. */
const LEFT_BY_TESTER: CardState[] = ["human", "for_cockpit", "cockpit_fixed", "unfinished"];

/** What an opened card Tester left without a record says before what Tester wrote. */
function leftSaid(state: CardState, result: { reason_said?: string | null }): string {
  if (state === "human") return `Tester UAT ju vyskúšať nevie${reasonOf(result)}`;
  if (state === "for_cockpit") return `Tester UAT ju zatiaľ vyskúšať nevie${reasonOf(result)}`;
  if (state === "cockpit_fixed") return `Tester UAT ju v poslednom behu vyskúšať nevedel${reasonOf(result)}`;
  return "Tester UAT ju nedokončil";
}

const withoutStop = (text: string) => text.replace(/\.+$/, "");

const QUIET =
  "rounded border border-[var(--color-border-default)] px-2 py-1 text-[var(--color-text-secondary)] hover:text-[var(--color-text-primary)] disabled:opacity-50";
const PRIMARY = "rounded-lg bg-primary-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-primary-500";
const NOTE_BOX =
  "mt-1 w-full rounded border border-[var(--color-border-default)] bg-[var(--color-surface)] px-2 py-1 text-sm text-[var(--color-text-primary)]";

export default function UatCards({ slug, rows, byTicket, appName, tester = false, onAccept, onProd }: Props) {
  // DEV-839: its own record is known by the account — ``checked_by`` is the person's name, not the user name.
  const me = useAuthStore((s) => s.user?.id);
  const mine = (check?: Check) => me != null && check?.checked_by_id === me;
  const onUat = rows.filter((r) => r.uat_version);
  const [customerId, setCustomerId] = useState<string>(() => rememberedUatCustomer(slug) ?? "");
  const row = onUat.find((r) => r.customer_id === customerId) ?? onUat.find((r) => !isAccepted(r)) ?? onUat[0];
  const version = row?.uat_version ?? "";
  const toTry = row ? versionsToTry(row, version) : [];
  const toTryKey = toTry.join(" ");
  const loadKey = `${row?.customer_id ?? ""} ${toTryKey}`;

  const [guides, setGuides] = useState<{ key: string; all: Record<string, UatGuide> } | null>(null);
  const [known, setKnown] = useState<{ key: string; all: Record<string, UatProgress> } | null>(null);
  const [round, setRound] = useState(0);
  // What the Manažér's own step on a card could not do — said until the next step goes through.
  const [error, setError] = useState<HumanError | null>(null);
  // DEV-1041 — a load that failed belongs to what it asked for (its key): said while the page shows that, gone once a
  // load of it goes through or the page shows something else.
  const [guideFailed, setGuideFailed] = useState<{ key: string; error: HumanError } | null>(null);
  const [checksFailed, setChecksFailed] = useState<{ key: string; error: HumanError } | null>(null);
  const [busy, setBusy] = useState(false);
  const [opened, setOpened] = useState<Set<string>>(() => new Set());
  const [noting, setNoting] = useState<string | null>(null);
  const [postponing, setPostponing] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [filing, setFiling] = useState<PreparedText | null>(null);
  // DEV-588: what the launch said when it could not open the app.
  const [launchSaid, setLaunchSaid] = useState<string | null>(null);
  const skusac = useSkusacRun(tester ? null : (row?.customer_id ?? null), tester ? null : version || null);
  const run = skusac.run;

  const guideKey = `${slug} ${toTryKey}`;
  useEffect(() => {
    if (!toTryKey) return;
    let live = true;
    const versions = toTryKey.split(" ");
    Promise.all(versions.map((v) => getUatGuide(slug, v)))
      .then((all) => {
        if (!live) return;
        setGuides({ key: guideKey, all: Object.fromEntries(versions.map((v, i) => [v, all[i]!])) });
        setGuideFailed(null);
      })
      .catch(
        (e: unknown) =>
          live && setGuideFailed({ key: guideKey, error: humanizeApiError(e, "Návod na skúšku sa nepodarilo načítať") }),
      );
    return () => {
      live = false;
    };
  }, [slug, toTryKey, guideKey]);

  // What was tried — read again when a record of the customer is written anywhere on the screen (DEV-633) and when
  // Tester records a card or ends (DEV-981 writes its result where a person's is).
  const customer = row?.customer_id ?? "";
  useEffect(() => {
    if (!customer) return;
    return onServerChange(({ path }) => {
      if (path.startsWith(`/customers/${customer}/uat-checks`)) setRound((n) => n + 1);
    });
  }, [customer]);
  // DEV-1066 — and when the page is seen again: a tab frozen in the background shows the cards as they were.
  useWhenVisibleAgain(() => setRound((n) => n + 1));
  const runMark = run ? `${run.id} ${run.status} ${run.results.length}` : "";
  useEffect(() => {
    if (!customer || !toTryKey) return;
    let live = true;
    const versions = toTryKey.split(" ");
    Promise.all(versions.map((v) => getUatChecks(customer, v)))
      .then((all) => {
        if (!live) return;
        setKnown({ key: loadKey, all: Object.fromEntries(versions.map((v, i) => [v, all[i]!])) });
        setChecksFailed(null);
      })
      .catch(
        (e: unknown) =>
          live &&
          setChecksFailed({ key: loadKey, error: humanizeApiError(e, "Čo už je vyskúšané, sa nepodarilo načítať") }),
      );
    return () => {
      live = false;
    };
  }, [customer, toTryKey, loadKey, round, runMark]);

  const guideOf = guides?.key === guideKey ? guides.all : null;
  const guideError = guideFailed?.key === guideKey ? guideFailed.error : null;
  const shownError = error ?? guideError ?? (checksFailed?.key === loadKey ? checksFailed.error : null);
  const progresses = useMemo(() => (known?.key === loadKey ? known.all : {}), [known, loadKey]);
  // DEV-995 — the cards of the version on UAT, numbered from 1, then the cards of the earlier versions it carries that
  // were not green when it came (the server says which, ``items`` of their progress) — the others are done. 29.12.2026
  // the Director: „Vždy ukazáť len karty poslednej nasadenej verzie. Pre každú verziu chcem číslovať testovacie karty
  // od 1.“
  // DEV-1124 — of the version on UAT too only the cards to try in UAT (``items``): a replaced one is not there, one
  // tried at the deployment to PROD goes to the grey part; before its progress is read, the guide's own mark of a card
  // tried at the deployment keeps that one apart.
  const cards = useMemo(
    () => [
      ...changesOf(guideOf?.[version])
        .filter((change) => {
          const own = progresses[version];
          return own ? (own.items ?? []).includes(change.title) : !change.at_deploy;
        })
        .map((change) => ({ ...change, version })),
      ...toTry
        .filter((v) => v !== version)
        .flatMap((v) => {
          const carried = progresses[v]?.items ?? [];
          return changesOf(guideOf?.[v])
            .filter((change) => carried.includes(change.title))
            .map((change) => ({ ...change, version: v }));
        }),
    ],
    // toTryKey stands for toTry, which is built anew on every draw.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [guideOf, progresses, toTryKey, version],
  );
  // DEV-1124 — the cards tried at the deployment to PROD, apart at the end in grey (``at_deploy`` of each version).
  const atDeploy = useMemo(
    () =>
      toTry.flatMap((v) => {
        const apart = progresses[v]?.at_deploy;
        return changesOf(guideOf?.[v])
          .filter((change) => (apart ? apart.includes(change.title) : v === version && !!change.at_deploy))
          .map((change) => ({ ...change, version: v }));
      }),
    // toTryKey stands for toTry, which is built anew on every draw.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [guideOf, progresses, toTryKey, version],
  );

  if (!row) return null;
  const loaded = toTry.map((v) => progresses[v]).filter((p): p is UatProgress => p != null);
  const progress = loaded.length === toTry.length && loaded.length > 0 ? combineProgress(loaded) : null;
  const standing = uatStanding(row, progress);
  const checkOf = (v: string, title: string) => progresses[v]?.checks?.find((c) => c.item === title);
  const waitingOf = (v: string, title: string) => progresses[v]?.waiting?.[title];
  // Tester UAT runs the version on UAT — over its own cards and the carried ones (DEV-995).
  const stateOf = (v: string, title: string) => cardState(checkOf(v, title), waitingOf(v, title), run, version, title);
  const previousOf = (v: string, title: string) => progresses[v]?.previous?.find((c) => c.item === title);
  const counts = progress ? stateCounts(cards.map((c) => stateOf(c.version, c.title))) : "";
  const carriedCount = cards.filter((c) => c.version !== version).length;
  // DEV-1039 — the number a card has on this page (below, ``i + 1``), which the Tester bar names.
  const numberOf = (title: string) => {
    const at = cards.findIndex((c) => c.title === title);
    return at < 0 ? undefined : at + 1;
  };
  const own = guideOf?.[version];
  const login = guideOf?.[version]?.logins?.find((l) => l.customer_id === row.customer_id)?.login;
  const opening: UatOpening = { slug, customerId: row.customer_id, byTicket, onSaid: setLaunchSaid };
  const who = <span className="text-[var(--color-role-name,currentColor)]">{row.customer_name}</span>;
  // DEV-1331 — the cards of the acceptance in their groups ride on the progress of the version on UAT.
  const triage = progresses[version]?.triage;
  const sortedOf = (v: string, title: string) => sortedCardOf(triage, v, title);
  const fixTickets = newVersionTickets(triage);

  /** DEV-1331 — a decision on a card; the answer is the progress of the version on UAT (the page reads the rest again
   *  on the server change it announces). */
  async function decide(step: () => Promise<UatProgress>, failed: string): Promise<boolean> {
    setBusy(true);
    setError(null);
    try {
      const saved = await step();
      setKnown((k) => (k && k.key === loadKey ? { ...k, all: { ...k.all, [saved.version_number]: saved } } : k));
      return true;
    } catch (e) {
      setError(humanizeApiError(e, failed));
      return false;
    } finally {
      setBusy(false);
    }
  }

  const chooseGroup = (v: string, title: string, group: number | null, reason: string | null) =>
    decide(
      () => setUatCardGroup(row!.customer_id, { version_number: v, item: title, group, reason }),
      "Skupinu karty sa nepodarilo uložiť",
    );
  const markForProd = (v: string, title: string, reason: string) =>
    decide(
      () => markUatCardForProd(row!.customer_id, { version_number: v, item: title, reason }),
      "Kartu sa nepodarilo označiť „Vyskúša sa v PROD“",
    );
  const takeBack = (v: string, title: string) =>
    void decide(() => takeBackUatCardFromProd(row!.customer_id, v, title), "Kartu sa nepodarilo vrátiť do UAT");

  async function record(v: string, item: string, status: Outcome, text?: string): Promise<boolean> {
    setBusy(true);
    setError(null);
    try {
      const saved = await setUatCheck(row!.customer_id, { version_number: v, item, status, note: text ?? null });
      setKnown((k) => (k && k.key === loadKey ? { ...k, all: { ...k.all, [v]: saved } } : k));
      return true;
    } catch (e) {
      setError(humanizeApiError(e, "Záznam zo skúšky sa nepodarilo uložiť"));
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function prepareFix(v: string, change: Change, text: string) {
    if (!(await record(v, change.title, "broken", text))) return;
    setFiling(
      uatTicket({
        version: v,
        customerId: row!.customer_id,
        customer: row!.customer_name,
        title: change.title,
        steps: change.steps,
        expected: change.expected,
        note: text,
      }),
    );
    setNoting(null);
    setNote("");
  }

  async function postpone(v: string, title: string) {
    if (!(await record(v, title, "postponed", note.trim()))) return;
    setPostponing(null);
    setNote("");
  }

  const toggle = (k: string) =>
    setOpened((all) => {
      const next = new Set(all);
      if (!next.delete(k)) next.add(k);
      return next;
    });

  /** The result of a card: the record and who made it, Tester's evidence, or what Tester left without a record. */
  function result(v: string, change: Change, state: CardState, check: Check | undefined) {
    const result = skusacResultOf(run, version, change.title);
    const waiting = waitingOf(v, change.title);
    const by = check && !check.skusac_result_id && check.checked_by;
    const before = check ? undefined : previousOf(v, change.title);
    // DEV-1085 — the live run tries the card again: what it had is only its earlier result.
    if (check && againInRun(run, version, change.title)) {
      return (
        <div className="mt-3 space-y-1 border-t border-[var(--color-border-default)] pt-2 text-xs">
          <p className="text-[var(--color-text-secondary)]">
            Predošlý výsledok: {CARD_LABELS[check.status as CardState] ?? check.status}
            {check.note ? ` — ${withoutStop(check.note)}` : ""} (zapísal {check.checked_by ?? "neznámy"}
            {check.updated_at ? ` ${formatDateTime(check.updated_at)}` : ""}).
          </p>
          <p className="text-[var(--color-text-secondary)]">
            {state === "trying"
              ? "Tester UAT túto kartu práve skúša znova."
              : state === "later"
                ? laterSaid(comeBackOf(run, version, change.title))
                : "Tester UAT ju v tomto behu skúša znova — výsledok dostane z neho."}
          </p>
        </div>
      );
    }
    return (
      <div className="mt-3 space-y-1 border-t border-[var(--color-border-default)] pt-2 text-xs">
        {before && (
          <p className="text-[var(--color-text-secondary)]">
            Predošlý výsledok, pred nasadením verzie {version}: {CARD_LABELS[before.status as CardState] ?? before.status}
            {before.note ? ` — ${withoutStop(before.note)}` : ""}
            {before.checked_by ? ` (zapísal ${before.checked_by} ${formatDateTime(before.updated_at)})` : ""}. Nová verzia
            ju mohla zmeniť — skúša sa znova.
          </p>
        )}
        {check?.from_customer ? (
          <p
            className={
              check.status === "broken"
                ? "text-[var(--color-state-warning-fg)]"
                : "text-[var(--color-state-success-fg)]"
            }
          >
            {check.status === "broken"
              ? `Nefunguje — zistené u ${check.from_customer}${check.note ? `: ${withoutStop(check.note)}` : ""}. Rovnaké pre všetkých zákazníkov.`
              : `✓ Overené u ${check.from_customer} — rovnaké pre všetkých zákazníkov.`}
          </p>
        ) : (
          <>
            {check?.status === "tested" && <p className="text-[var(--color-state-success-fg)]">✓ Vyskúšané</p>}
            {check?.status === "broken" && (
              <p className="inline-flex items-center gap-1 text-[var(--color-state-warning-fg)]">
                <AlertTriangle className="h-3.5 w-3.5" aria-hidden /> Nefunguje{check.note ? `: ${check.note}` : ""}
              </p>
            )}
            {check?.status === "postponed" && (
              <p className="text-[var(--color-state-warning-fg)]">
                Odložené{check.note ? ` — ${withoutStop(check.note)}` : ""}.
              </p>
            )}
            {by && (
              <p className="text-[var(--color-text-muted)]">
                Zapísal {by}
                {check.updated_at ? ` ${formatDateTime(check.updated_at)}` : ""}.
              </p>
            )}
            {check && <SkusacEvidence check={check} tester={tester} />}
          </>
        )}
        {waiting && !check?.status && (
          <p className="text-[var(--color-state-warning-fg)]">{`Teraz sa nedá vyskúšať — ${waiting}.`}</p>
        )}
        {state === "trying" && <p className="text-[var(--color-text-secondary)]">Tester UAT túto kartu práve skúša.</p>}
        {LEFT_BY_TESTER.includes(state) && result && (
          <>
            {/* DEV-1129 — a card left for a person says the kind of its reason, in the backend's words; DEV-1385 — one
                for a new version of NEX Studio Visual says it is Tester's yet to learn. */}
            <p className="text-[var(--color-state-warning-fg)]">
              {leftSaid(state, result)}: {result.said}
            </p>
            {/* DEV-1395 — the version of NEX Studio Visual that fixes it, and whether it runs already. */}
            {(state === "for_cockpit" || state === "cockpit_fixed") && (
              <p className="text-[var(--color-text-secondary)]">{cockpitFixSaid(result)}</p>
            )}
            {result.quote && <p className="italic text-[var(--color-text-muted)]">Na obrazovke: „{result.quote}“</p>}
            {result.has_screenshot && <SkusacScreenshot resultId={result.id} />}
            {/* DEV-1129 — the ticket „Chýba príprava v UAT“ the missing data filed, or why there is none. */}
            {state === "human" && <SkusacTicket ticket={result.ticket} ticketError={result.ticket_error} />}
          </>
        )}
        {state === "open" && <p className="text-[var(--color-text-muted)]">Ešte nikto nevyskúšal.</p>}
      </div>
    );
  }

  /** What a person does on the card: Vyskúšané, Nefunguje with what happened, and for the Manažér the postponement. */
  function controls(v: string, change: Change, check: Check | undefined) {
    const k = cardKey(v, change.title);
    const broken = check?.status === "broken";
    const postponed = check?.status === "postponed";
    if (check?.from_customer || !progresses[v] || !triedOnUat(row!, v)) return null;
    if (tester && postponed)
      return <p className="mt-2 text-xs text-[var(--color-text-muted)]">{TESTER_LEAVES_POSTPONED}</p>;
    return (
      <>
        <div className="mt-2 flex flex-wrap items-center gap-3 text-xs">
          <label className="inline-flex cursor-pointer items-center gap-1.5 text-[var(--color-text-secondary)] pointer-coarse:min-h-6">
            <input
              type="checkbox"
              checked={check?.status === "tested"}
              // DEV-769: a tester takes back only what it recorded itself; DEV-839: a broken change found working again.
              disabled={busy || (tester && check?.status === "tested" && !mine(check))}
              onChange={(e) => void record(v, change.title, e.target.checked ? "tested" : null)}
            />
            Vyskúšané
          </label>
          {broken ? (
            // DEV-981: a change Tester UAT found broken has the ticket it filed — not a second one.
            !check?.ticket && (
              <button
                type="button"
                disabled={busy}
                onClick={() => void prepareFix(v, change, check?.note ?? "")}
                className={QUIET}
              >
                Pripraviť tiket
              </button>
            )
          ) : (
            <button
              type="button"
              aria-expanded={noting === k}
              disabled={busy}
              onClick={() => {
                setPostponing(null);
                setNoting(noting === k ? null : k);
                setNote("");
              }}
              className={QUIET}
            >
              Nefunguje
            </button>
          )}
          {!tester && !broken && !postponed && (
            <button
              type="button"
              aria-expanded={postponing === k}
              disabled={busy}
              onClick={() => {
                setNoting(null);
                setPostponing(postponing === k ? null : k);
                setNote("");
              }}
              className={QUIET}
            >
              Teraz sa nedá vyskúšať
            </button>
          )}
          {(broken || postponed) && (!tester || mine(check)) && (
            <button
              type="button"
              disabled={busy}
              onClick={() => void record(v, change.title, null)}
              className="rounded px-2 py-1 text-[var(--color-text-muted)] hover:text-[var(--color-text-primary)] disabled:opacity-50"
            >
              Zrušiť záznam
            </button>
          )}
        </div>
        {noting === k && !broken && (
          <div className="mt-2 space-y-2">
            <label className="block text-xs text-[var(--color-text-secondary)]">
              Čo sa stalo?
              <textarea
                data-no-draft="krátka poznámka ku skúške — hneď sa z nej stane text tiketu, ktorý sa už pamätá"
                lang="sk"
                spellCheck={true}
                rows={3}
                value={note}
                onChange={(e) => setNote(e.target.value)}
                className={NOTE_BOX}
              />
            </label>
            <button
              type="button"
              disabled={busy || !note.trim()}
              onClick={() => void prepareFix(v, change, note)}
              className="rounded bg-primary-600 px-2.5 py-1 text-xs font-medium text-white hover:bg-primary-500 disabled:opacity-50"
            >
              Pripraviť tiket
            </button>
          </div>
        )}
        {postponing === k && (
          <div className="mt-2 space-y-2">
            <label className="block text-xs text-[var(--color-text-secondary)]">
              Prečo sa to teraz nedá vyskúšať
              <textarea
                data-no-draft="krátky dôvod odloženia — odíde hneď so záznamom zo skúšky"
                lang="sk"
                spellCheck={true}
                rows={2}
                value={note}
                onChange={(e) => setNote(e.target.value)}
                className={NOTE_BOX}
              />
            </label>
            <button
              type="button"
              disabled={busy || !note.trim()}
              onClick={() => void postpone(v, change.title)}
              className="rounded bg-primary-600 px-2.5 py-1 text-xs font-medium text-white hover:bg-primary-500 disabled:opacity-50"
            >
              Odložiť
            </button>
          </div>
        )}
      </>
    );
  }

  function card(v: string, change: Change, number: number, atTheDeploy = false) {
    const k = cardKey(v, change.title);
    const open = opened.has(k);
    const check = checkOf(v, change.title);
    const state: CardState = atTheDeploy ? "at_deploy" : stateOf(v, change.title);
    const addresses = addressesOf(guideOf?.[v], row!.customer_id, Boolean(row!.uat_url));
    const sortedCard = atTheDeploy ? undefined : sortedOf(v, change.title);
    const move = atTheDeploy ? moveOf(progresses[v], change.title) : undefined;
    // DEV-993: the whole row in the colour of its state, its sign before the title; DEV-994: as low as it can be.
    return (
      <li
        key={k}
        data-state={state}
        className={`rounded-md border border-l-4 border-[var(--color-border-default)] ${CARD_ROWS[state]}`}
      >
        <h3 className="text-sm">
          <button
            type="button"
            aria-expanded={open}
            onClick={() => toggle(k)}
            className="flex w-full items-center gap-1.5 px-2 py-0.5 text-left leading-5 hover:bg-[color-mix(in_srgb,var(--color-text-primary)_6%,transparent)]"
          >
            <ChevronRight
              className={`h-4 w-4 shrink-0 text-[var(--color-text-muted)] transition-transform ${open ? "rotate-90" : ""}`}
              aria-hidden
            />
            <span className="w-5 shrink-0 text-center text-sm leading-5" aria-hidden>
              {CARD_ICONS[state]}
            </span>
            <span className="min-w-0 flex-1 font-semibold text-[var(--color-text-primary)]">
              {number}. {change.title}
            </span>
            {v !== version && (
              <span className="shrink-0 rounded border border-[var(--color-border-default)] px-1.5 text-[11px] leading-4 text-[var(--color-text-secondary)]">
                z verzie {v}
              </span>
            )}
            {sortedCard && <GroupChip card={sortedCard} />}
            <span className={`shrink-0 rounded-full px-2 text-[11px] font-semibold leading-5 ${CARD_TONES[state]}`}>
              {CARD_LABELS[state]}
            </span>
          </button>
        </h3>
        {open && (
          <div className="px-3 pb-3 pl-14">
            {(change.replaces ?? []).length > 0 && (
              <p className="text-xs text-[var(--color-text-secondary)]">{replacesSaid(change.replaces ?? [])}</p>
            )}
            {change.same_for_all === true && (
              <p className="text-xs text-[var(--color-text-muted)]">
                Rovnaké pre všetkých zákazníkov — stačí vyskúšať u jedného.
              </p>
            )}
            {change.same_for_all === false && (
              <p className="text-xs text-[var(--color-text-muted)]">
                Závisí od zákazníka{change.customer_reason ? `: ${change.customer_reason}` : ""} — skúša sa u každého.
              </p>
            )}
            {(change.screen || change.data) && (
              <p className="mt-1 text-xs text-[var(--color-text-muted)]">
                {change.screen && (
                  <>
                    Obrazovka: <Linked text={change.screen} addresses={addresses} opening={opening} />
                  </>
                )}
                {change.screen && change.data && " · "}
                {change.data && (
                  <>
                    Testovacie údaje: <Linked text={change.data} addresses={addresses} opening={opening} />
                  </>
                )}
              </p>
            )}
            <CardPreparation change={change} slug={slug} version={v} className="mt-2" />
            {change.steps.length > 0 && (
              <ol className="mt-2 list-decimal space-y-0.5 pl-5 text-sm text-[var(--color-text-primary)]">
                {change.steps.map((step, j) => (
                  <li key={j}>
                    <Linked text={step} addresses={addresses} opening={opening} />
                  </li>
                ))}
              </ol>
            )}
            {change.expected.map((e, j) => (
              <p key={j} className="mt-2 text-sm text-[var(--color-state-success-fg)]">
                Očakávané: <Linked text={e} addresses={addresses} opening={opening} />
              </p>
            ))}
            {atTheDeploy ? (
              move ? (
                <MovedNote
                  move={move}
                  mayTakeBack={!tester && triedOnUat(row!, v) && !isAccepted(row!)}
                  busy={busy}
                  onTakeBack={() => takeBack(v, change.title)}
                />
              ) : (
                <p className="mt-3 border-t border-[var(--color-border-default)] pt-2 text-xs text-[var(--color-text-muted)]">
                  Skúša sa pri nasadení na PROD — tu v UAT sa nezapisuje.
                </p>
              )
            ) : (
              <>
                {sortedCard && (
                  <CardTriage
                    card={sortedCard}
                    slug={slug}
                    groups={triage?.groups ?? []}
                    newVersionTickets={fixTickets}
                    readOnly={tester || !triedOnUat(row!, v) || isAccepted(row!)}
                    busy={busy}
                    onGroup={(group, reason) => chooseGroup(v, change.title, group, reason)}
                    onMove={(reason) => markForProd(v, change.title, reason)}
                  />
                )}
                {result(v, change, state, check)}
                {controls(v, change, check)}
              </>
            )}
          </div>
        )}
      </li>
    );
  }

  return (
    <section
      aria-labelledby="uat-cards-heading"
      className="mt-6 space-y-3 rounded-lg border border-[var(--color-border-default)] bg-[var(--color-surface)] p-4"
    >
      <div className="flex flex-wrap items-center gap-2">
        <ListChecks className="h-4 w-4 text-[var(--color-text-secondary)]" aria-hidden />
        <h2 id="uat-cards-heading" className="text-sm font-semibold text-[var(--color-text-primary)]">
          Skúšky verzie {version}
        </h2>
        {onUat.length > 1 ? (
          <select
            aria-label="Zákazník, u ktorého skúšaš"
            value={row.customer_id}
            onChange={(e) => {
              setCustomerId(e.target.value);
              rememberUatCustomer(slug, e.target.value);
            }}
            className="max-w-full min-w-0 rounded border border-[var(--color-border-default)] bg-[var(--color-surface)] px-2 py-1 text-sm text-[var(--color-role-name,var(--color-text-primary))]"
          >
            {onUat.map((r) => (
              <option key={r.customer_id} value={r.customer_id}>
                {r.customer_name} — {r.uat_version}
                {isAccepted(r) ? " ✓ akceptované" : ""}
              </option>
            ))}
          </select>
        ) : (
          <span className="text-sm text-[var(--color-text-secondary)]">u {who}</span>
        )}
        {counts && <span className="text-xs text-[var(--color-text-secondary)]">{counts}</span>}
      </div>

      {standing === "accepted" && (
        <div className="flex flex-wrap items-center gap-3">
          <p role="status" className="text-sm text-[var(--color-state-success-fg)]">
            ✓ Verzia {version} u {who} je akceptovaná
            {progress && progress.total > 0 ? ` — otestované ${progress.tested} z ${progress.total}` : ""}.
          </p>
          {!tester && (
            <button type="button" onClick={onProd} className={PRIMARY}>
              Ďalší krok: nasadiť do PROD
            </button>
          )}
        </div>
      )}
      {standing === "ready" && progress && (
        <div className="flex flex-wrap items-center gap-3">
          <p role="status" className="text-sm text-[var(--color-state-success-fg)]">
            ✓ Vo verzii {version} u {who} je otestované všetko ({progress.tested} z {progress.total}) a nič nehlási
            chybu.
          </p>
          {!tester && (
            // DEV-1130: the server's sentence greys it in the moment the page knows more than the matrix row.
            <button
              type="button"
              onClick={() => onAccept(row)}
              disabled={!!row.acceptance_refusal}
              title={row.acceptance_refusal ?? undefined}
              className={`${PRIMARY} disabled:opacity-50`}
            >
              Akceptovať — {version} u {who}
            </button>
          )}
        </div>
      )}

      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-[var(--color-text-secondary)]">
        {(row.uat_urls ?? []).length === 0 ? (
          <UatOpenButtons
            appName={appName}
            row={row}
            opening={opening}
            className="inline-flex items-center gap-1 text-[var(--color-text-link)] hover:text-[var(--color-accent-primary-hover)] pointer-coarse:min-h-6 pointer-coarse:min-w-6"
          />
        ) : (
          // DEV-164: a Web project — the administration and the web each have their address.
          (row.uat_urls ?? []).map((link) => (
            <UatAppLink
              key={link.url}
              url={link.url}
              opening={opening}
              className="inline-flex items-center gap-1 text-[var(--color-text-link)] hover:text-[var(--color-accent-primary-hover)] pointer-coarse:min-h-6 pointer-coarse:min-w-6"
            >
              <ExternalLink className="h-3 w-3" aria-hidden /> {link.label}
            </UatAppLink>
          ))
        )}
        {login && <span>prihlásenie: {login}</span>}
      </div>
      <AsAnotherPerson appName={appName} row={row} byTicket={byTicket} />
      {launchSaid && (
        <p role="alert" className="text-xs text-[var(--color-state-error-fg)]">
          {launchSaid}
        </p>
      )}
      <ErrorNote error={shownError} />
      {carriedCount > 0 && (
        <p className="text-sm text-[var(--color-role-name,var(--color-text-secondary))]">
          {carriedCount === 1
            ? `Za kartami verzie ${version} je karta prenesená z predošlej verzie — nebola zelená, keď verzia ${version} prišla do UAT, a skúša sa s ňou znova.`
            : `Za kartami verzie ${version} sú karty prenesené z predošlých verzií (${carriedCount}) — neboli zelené, keď verzia ${version} prišla do UAT, a skúšajú sa s ňou znova.`}
        </p>
      )}
      {!tester && <SkusacBar control={skusac} numberOf={numberOf} />}
      <TriageSummary triage={triage} />
      <PreparationOverview changes={cards} slug={slug} />

      {!guideOf && !guideError && <p className="text-xs text-[var(--color-text-muted)]">Načítavam návod…</p>}
      {own?.source === "guide" && own.nothing_to_test && changesOf(own).length === 0 && (
        <p className="text-sm text-[var(--color-text-secondary)]">
          Nie je čo skúšať:{" "}
          <Linked
            text={own.nothing_to_test}
            addresses={addressesOf(own, row.customer_id, Boolean(row.uat_url))}
            opening={opening}
          />
        </p>
      )}
      {own?.source === "release_notes" && (
        <p className="mb-2 text-xs text-[var(--color-text-muted)]">
          Návod na skúšku pre túto verziu nevznikol — toto sú zmeny z jej poznámok k vydaniu:
        </p>
      )}
      {own?.source === "none" && (
        <p className="text-sm text-[var(--color-text-secondary)]">
          Pre túto verziu nie je čo ukázať — nemá návod na skúšku ani poznámky k vydaniu.
        </p>
      )}
      {cards.length > 0 && (
        <ol aria-label={`Karty skúšky verzie ${version}`} className="space-y-1">
          {cards.map((change, i) => card(change.version, change, i + 1))}
        </ol>
      )}
      {atDeploy.length > 0 && (
        <div className="space-y-1 border-t border-[var(--color-border-default)] pt-3">
          <h3 className="text-xs font-semibold text-[var(--color-text-secondary)]">Skúša sa pri nasadení na PROD</h3>
          <p className="text-xs text-[var(--color-text-muted)]">{AT_DEPLOY_APART}</p>
          <ol aria-label="Karty skúšané pri nasadení na PROD" className="space-y-1">
            {atDeploy.map((change, i) => card(change.version, change, cards.length + i + 1, true))}
          </ol>
        </div>
      )}
      {filing && <PreparedTicketDialog slug={slug} prepared={filing} onClose={() => setFiling(null)} />}
    </section>
  );
}
