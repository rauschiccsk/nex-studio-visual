/**
 * Skúška so Sprievodcom (DEV-539) — the version's test guide one change at a time: what to try, where („Otvoriť v
 * UAT“), the steps and what has to happen; „Funguje“ moves on, „Nefunguje“ writes what happened and asks Poradca, who
 * knows the version, the customer and the change, reads the Specification and the UAT data, says whether it is a bug,
 * an unclear guide or the expected behaviour, and proposes the project's ticket. A screenshot goes into the talk as in
 * Nápady. At the end the summary leads to „Akceptovať“ or to the fix. Director 28.11.2026: „Najviac ocením
 * interaktívnú práciu práve pri UAT testovaní. V UAT máme teraz zoznam čo treba testovať, ale chýba interaktívna
 * komunikácia.“
 *
 * DEV-588 — „Otvoriť v UAT“ and the addresses in the steps open the app the way it is entered: an app that signs in by
 * a ticket from NEX Manager through the launch, as „Spustiť“ (UatAppLink). A plain link landed on its „Chýba lístok na
 * spustenie“ — 01.12.2026 NEX DualBook 0.2.2 at ICC s.r.o.
 */
import { Fragment, useCallback, useEffect, useMemo, useState } from "react";
import { onServerChange } from "nex-shared";

import ErrorNote from "@/components/common/ErrorNote";
import PoradcaAnswer from "@/components/poradca/PoradcaAnswer";
import DedoQuestionCard from "@/components/poradca/DedoQuestionCard";
import PoradcaComposer from "@/components/poradca/PoradcaComposer";
import { Linked } from "@/components/deploy/UatGuidePanel";
import type { UatOpening } from "@/components/deploy/UatAppLink";
import { AsAnotherPerson, UatOpenButtons } from "@/components/deploy/UatOpenLinks";
import { CardPreparation, PreparationOverview } from "@/components/deploy/UatPreparation";
import {
  changesOf,
  clarityQuestion,
  combineProgress,
  testContext,
  uatStanding,
  versionsToTry,
} from "@/lib/uatTesting";
import { usePoradcaConversation } from "@/hooks/usePoradcaConversation";
import { toUpload } from "@/lib/poradcaAttachments";
import { addressesOf } from "@/lib/uatAddresses";
import { forgetWalkthrough, rememberWalkthrough, rememberedWalkthrough } from "@/lib/uatWalkthroughMemory";
import { humanizeApiError, type HumanError } from "@/services/apiError";
import { getUatChecks, getUatGuide, setUatCheck } from "@/services/api/deploy";
import {
  askPoradcaApi,
  continueWithDedoApi,
  createPoradcaConversationApi,
  getPoradcaStatusApi,
} from "@/services/api/poradca";
import type { DeployMatrixRow, UatGuide, UatProgress } from "@/types/deploy";
import type { PoradcaStatus } from "@/types/poradca";
import { uatTicket } from "@/lib/preparedTicket";
import PreparedTicketDialog, { type PreparedText } from "@/components/planeTickets/PreparedTicketDialog";

interface Props {
  slug: string;
  /** DEV-728: the app's name — its button says what it opens. */
  appName: string;
  row: DeployMatrixRow;
  version: string;
  onAccept: (row: DeployMatrixRow) => void;
  /** DEV-588: the app signs in by a ticket from NEX Manager — it opens through the launch. */
  byTicket: boolean;
  /** DEV-769: a UAT tester records what it found and files „Nefunguje v UAT“ itself — Poradca, the postponement and the
   *  acceptance are the Manažér's. */
  tester?: boolean;
}

/** DEV-769 — where a tester's walkthrough ends: what it found is recorded, the acceptance is the Manažér's.
 *  @internal — exported for its test. */
export const TESTER_DONE = "Skúška je hotová — záznamy vidí Manažér; prijatie verzie robí on.";

function conversationKey(
  slug: string,
  version: string,
  customerId: string,
): string {
  return `nex-uat-talk:${slug}:${version}:${customerId}`;
}

function rememberedConversation(key: string): string | null {
  try {
    return window.sessionStorage.getItem(key);
  } catch {
    return null;
  }
}

/** One customer's walkthrough of one version. @internal — exported for its test; the UAT tab opens it through
 * UatWalkthroughSection. */
export default function UatWalkthrough({
  slug,
  appName,
  row,
  version,
  onAccept,
  byTicket,
  tester = false,
}: Props) {
  // DEV-693: every version the customer's UAT carries and has not accepted, the oldest first — as „Čo otestovať“ lists
  // them; a UAT that carries nothing is its own version alone.
  const toTry = versionsToTry(row, version);
  const toTryKey = toTry.join(" ");
  const [guides, setGuides] = useState<Record<string, UatGuide> | null>(null);
  const [progresses, setProgresses] = useState<Record<string, UatProgress>>({});
  const [status, setStatus] = useState<PoradcaStatus | null>(null);
  const [noting, setNoting] = useState(false);
  const [note, setNote] = useState("");
  // DEV-550: after „Funguje“ — „Bolo to pre teba jasné?“, and when not quite, what was unclear.
  const [clarifying, setClarifying] = useState(false);
  const [unclearNoting, setUnclearNoting] = useState(false);
  // DEV-690: „Teraz sa nedá vyskúšať“ — why, before the change is postponed.
  const [postponing, setPostponing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<HumanError | null>(null);
  // DEV-588: what the launch said when it could not open the app.
  const [launchSaid, setLaunchSaid] = useState<string | null>(null);
  const key = conversationKey(slug, version, row.customer_id);
  const [conversationId, setConversationId] = useState<string | null>(() =>
    tester ? null : rememberedConversation(key),
  );
  // DEV-769: the ticket „Nefunguje v UAT“ a tester files right after it records what does not work.
  const [filing, setFiling] = useState<PreparedText | null>(null);
  const { detail, setDetail } = usePoradcaConversation(conversationId);
  const running = !!detail?.messages?.some((m) => m.status === "running");
  // DEV-766 — „Pokračovať s odpoveďou Deda“: Poradca's next turn, opened by Dedo's answer.
  async function continueWithDedo() {
    if (!conversationId) return;
    setDetail(await continueWithDedoApi(conversationId));
  }

  useEffect(() => {
    let live = true;
    const versions = toTryKey.split(" ");
    Promise.all([
      Promise.all(versions.map((v) => getUatGuide(slug, v))),
      Promise.all(versions.map((v) => getUatChecks(row.customer_id, v))),
    ])
      .then(([gs, ps]) => {
        if (!live) return;
        setGuides(Object.fromEntries(versions.map((v, i) => [v, gs[i]!])));
        setProgresses(Object.fromEntries(versions.map((v, i) => [v, ps[i]!])));
      })
      .catch(
        (e) =>
          live &&
          setError(
            humanizeApiError(e, "Návod na skúšku sa nepodarilo načítať"),
          ),
      );
    if (!tester)
      getPoradcaStatusApi()
        .then((s) => live && setStatus(s))
        .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [slug, toTryKey, row.customer_id, tester]);

  // DEV-693: the changes of every version to try, each knowing its version — a title may repeat across versions.
  const changes = useMemo(
    () =>
      toTryKey
        .split(" ")
        .flatMap((v) => changesOf(guides?.[v]).map((c) => ({ ...c, version: v }))),
    [guides, toTryKey],
  );
  const checks = useMemo(
    () =>
      new Map(
        Object.entries(progresses).flatMap(([v, p]) =>
          (p.checks ?? []).map((c) => [`${v}\u0000${c.item}`, c] as const),
        ),
      ),
    [progresses],
  );
  const checkOf = (c: { version: string; title: string }) => checks.get(`${c.version}\u0000${c.title}`);
  // DEV-690: a change waiting for another app in the customer's UAT is not the one to try now — Sprievodca goes on.
  const waitingOf = (c: { version: string; title: string }) => progresses[c.version]?.waiting?.[c.title];
  const at = changes.findIndex((c) => !checkOf(c)?.status && !waitingOf(c));
  const change = at >= 0 ? changes[at] : undefined;
  const addresses = addressesOf(
    guides?.[change?.version ?? version],
    row.customer_id,
    Boolean(row.uat_url),
  );
  const opening: UatOpening = {
    slug,
    customerId: row.customer_id,
    byTicket,
    onSaid: setLaunchSaid,
  };

  const record = useCallback(
    async (
      v: string,
      item: string,
      outcome: "tested" | "broken" | "postponed",
      text?: string,
      clear?: boolean,
    ) => {
      setBusy(true);
      setError(null);
      try {
        // DEV-693: the result belongs to the version of the change.
        const found = await setUatCheck(row.customer_id, {
          version_number: v,
          item,
          status: outcome,
          note: text ?? null,
          clear: clear ?? null,
        });
        setProgresses((known) => ({ ...known, [v]: found }));
        return true;
      } catch (e) {
        setError(humanizeApiError(e, "Záznam zo skúšky sa nepodarilo uložiť"));
        return false;
      } finally {
        setBusy(false);
      }
    },
    [row.customer_id],
  );

  const ask = useCallback(
    async (question: string, files: File[]) => {
      const uploads = await Promise.all(files.map(toUpload));
      if (conversationId) {
        setDetail(await askPoradcaApi(conversationId, question, uploads));
        return;
      }
      const created = await createPoradcaConversationApi(
        slug,
        question,
        null,
        uploads,
      );
      try {
        window.sessionStorage.setItem(key, created.id);
      } catch {
        // the talk goes on in this visit
      }
      setConversationId(created.id);
      setDetail(created);
    },
    [conversationId, key, setDetail, slug],
  );

  const reportClear = async () => {
    if (!change) return;
    if (await record(change.version, change.title, "tested", undefined, true)) setClarifying(false);
  };

  const reportUnclear = async () => {
    if (!change || !note.trim()) return;
    if (!(await record(change.version, change.title, "tested", note.trim(), false))) return;
    if (tester) {
      // DEV-769: what was unclear stays in the record — Poradca's proposal is the Manažér's to ask for.
      setClarifying(false);
      setUnclearNoting(false);
      setNote("");
      return;
    }
    try {
      await ask(
        clarityQuestion(change.version, row.customer_name, change, note.trim()),
        [],
      );
    } catch (e) {
      setError(humanizeApiError(e, "Poradcovi sa nepodarilo napísať"));
    }
    setClarifying(false);
    setUnclearNoting(false);
    setNote("");
  };

  const reportBroken = async () => {
    if (!change || !note.trim()) return;
    if (!(await record(change.version, change.title, "broken", note.trim()))) return;
    if (tester) {
      // DEV-769: the tester files the ticket „Nefunguje v UAT“ itself, from what it saw.
      setFiling(
        uatTicket({
          version: change.version,
          customerId: row.customer_id,
          customer: row.customer_name,
          title: change.title,
          steps: change.steps,
          expected: change.expected,
          note: note.trim(),
        }),
      );
      setNoting(false);
      setNote("");
      return;
    }
    try {
      await ask(
        `${testContext(change.version, row.customer_name, change)}\n\nČo vidím: ${note.trim()}`,
        [],
      );
    } catch (e) {
      setError(humanizeApiError(e, "Poradcovi sa nepodarilo napísať"));
    }
    setNoting(false);
    setNote("");
  };
  const reportPostponed = async () => {
    if (!change || !note.trim()) return;
    if (!(await record(change.version, change.title, "postponed", note.trim()))) return;
    setPostponing(false);
    setNote("");
  };

  if (!guides && !error)
    return (
      <p className="mt-3 text-xs text-[var(--color-text-muted)]">
        Načítavam návod…
      </p>
    );
  const broken = changes.filter((c) => checkOf(c)?.status === "broken");
  const works = changes.filter((c) => checkOf(c)?.status === "tested");
  const unclear = works.filter((c) => checkOf(c)?.clear === false);
  // DEV-634: the changes the same at every customer, tried at another one — counted, not offered again.
  const elsewhere = changes.filter((c) => checkOf(c)?.from_customer);
  // DEV-690: what cannot be tried now — waiting for another app, or postponed with why.
  const later = changes.filter((c) => waitingOf(c) || checkOf(c)?.status === "postponed");
  const whyLater = (c: { version: string; title: string }) =>
    (waitingOf(c) ?? checkOf(c)?.note ?? "").replace(/\.+$/, "");
  // DEV-693: a change named with its version when the walkthrough tries more than one.
  const named = (c: { version: string; title: string }) => (toTry.length > 1 ? `${c.version}: ${c.title}` : c.title);

  return (
    <section
      aria-label="Skúška so Sprievodcom"
      className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-5"
    >
      <div
        className={`flex flex-col gap-3 rounded-xl border border-[var(--color-border-default)] bg-[var(--color-surface)] p-4 ${tester ? "lg:col-span-5" : "lg:col-span-3"}`}
      >
        {/* DEV-749/751 — before the test: what every change needs and how to get it, the test sets at once. */}
        <PreparationOverview changes={changes} slug={slug} />
        <ol aria-label="Zmeny na vyskúšanie" className="flex flex-wrap gap-1.5">
          {changes.map((c, i) => {
            const s = checkOf(c)?.status;
            const isLater = s === "postponed" || (!s && waitingOf(c));
            // DEV-693: where the changes of another version begin, the strip says which.
            const firstOfVersion = toTry.length > 1 && changes[i - 1]?.version !== c.version;
            return (
              <Fragment key={`${c.version}\u0000${c.title}`}>
                {firstOfVersion && (
                  <li className="px-1 py-0.5 text-[11px] font-semibold text-[var(--color-text-secondary)]">
                    verzia {c.version}
                  </li>
                )}
                <li
                  aria-current={i === at ? "step" : undefined}
                  title={isLater ? `Teraz sa nedá vyskúšať — ${whyLater(c)}` : undefined}
                  className={`rounded-full px-2 py-0.5 text-[11px] ${
                    i === at
                      ? "bg-primary-600 font-semibold text-white"
                      : s === "tested"
                        ? "bg-[var(--color-state-success-bg)] text-[var(--color-state-success-fg)]"
                        : s === "broken"
                          ? "bg-[var(--color-state-error-bg)] text-[var(--color-state-error-fg)]"
                          : isLater
                            ? "bg-[var(--color-state-warning-bg)] text-[var(--color-state-warning-fg)]"
                            : "border border-[var(--color-border-default)] text-[var(--color-text-muted)]"
                  }`}
                >
                  {i + 1}. {c.title}
                  {isLater && " · neskôr"}
                </li>
              </Fragment>
            );
          })}
        </ol>

        {change ? (
          <>
            <div>
              <p className="text-xs font-semibold text-primary-700 dark:text-primary-400">
                {`Zmena ${at + 1} z ${changes.length}${toTry.length > 1 ? ` · verzia ${change.version}` : ""}`}
              </p>
              <h3 className="text-base font-bold text-[var(--color-text-primary)]">
                {change.title}
              </h3>
            </div>
            {(change.screen || change.data) && (
              <p className="text-xs text-[var(--color-text-secondary)]">
                {change.screen && (
                  <>
                    Obrazovka:{" "}
                    <Linked text={change.screen} addresses={addresses} opening={opening} />.{" "}
                  </>
                )}
                {change.data && (
                  <>
                    Údaje: <Linked text={change.data} addresses={addresses} opening={opening} />.
                  </>
                )}
              </p>
            )}
            <CardPreparation change={change} slug={slug} version={change.version} />
            <ol className="list-decimal space-y-1 pl-5 text-sm text-[var(--color-text-primary)]">
              {change.steps.map((step, i) => (
                <li key={i}>
                  <Linked text={step} addresses={addresses} opening={opening} />
                </li>
              ))}
            </ol>
            {change.expected.map((e, i) => (
              <p
                key={i}
                className="rounded-lg bg-[var(--color-state-success-bg)] px-3 py-2 text-sm text-[var(--color-state-success-fg)]"
              >
                Očakávané:{" "}
                <Linked text={e} addresses={addresses} opening={opening} />
              </p>
            ))}
            <AsAnotherPerson appName={appName} row={row} byTicket={byTicket} />
            <div className="flex flex-wrap gap-2">
              <UatOpenButtons
                appName={appName}
                row={row}
                opening={opening}
                className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--color-border-default)] px-3 py-1.5 text-xs font-medium text-[var(--color-text-primary)] hover:bg-[var(--color-surface-hover)]"
              />
              <button
                type="button"
                disabled={busy}
                onClick={() => {
                  setNoting(false);
                  setPostponing(false);
                  setClarifying(true);
                }}
                className="rounded-lg bg-[var(--color-success-solid)] px-4 py-1.5 text-xs font-semibold text-white hover:bg-[var(--color-success-solid-hover)] disabled:opacity-50"
              >
                Funguje
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => {
                  setClarifying(false);
                  setUnclearNoting(false);
                  setPostponing(false);
                  setNote("");
                  setNoting(true);
                }}
                className="rounded-lg border border-[var(--color-state-error-fg)]/40 px-4 py-1.5 text-xs font-semibold text-[var(--color-state-error-fg)] hover:bg-[var(--color-state-error-bg)] disabled:opacity-50"
              >
                Nefunguje
              </button>
              {!tester && (
              <button
                type="button"
                disabled={busy}
                onClick={() => {
                  setClarifying(false);
                  setUnclearNoting(false);
                  setNoting(false);
                  setNote("");
                  setPostponing(true);
                }}
                className="rounded-lg border border-[var(--color-border-default)] px-4 py-1.5 text-xs font-semibold text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)] disabled:opacity-50"
              >
                Teraz sa nedá vyskúšať
              </button>
              )}
            </div>
            {launchSaid && (
              <p
                role="alert"
                className="text-xs text-[var(--color-state-error-fg)]"
              >
                {launchSaid}
              </p>
            )}
            {clarifying && (
              <div
                role="group"
                aria-label="Bolo to pre teba jasné?"
                className="flex flex-col gap-2 rounded-lg border border-[var(--color-border-default)] p-3"
              >
                <p className="text-sm text-[var(--color-text-primary)]">
                  Funguje. Bolo to pre teba jasné — vedel si bez vysvetľovania,
                  čo máš urobiť?
                </p>
                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void reportClear()}
                    className="rounded-lg bg-[var(--color-success-solid)] px-4 py-1.5 text-xs font-semibold text-white hover:bg-[var(--color-success-solid-hover)] disabled:opacity-50"
                  >
                    Áno, bolo to jasné
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => {
                      setNote("");
                      setUnclearNoting(true);
                    }}
                    className="rounded-lg border border-[var(--color-border-default)] px-4 py-1.5 text-xs font-semibold text-[var(--color-text-primary)] hover:bg-[var(--color-surface-hover)] disabled:opacity-50"
                  >
                    Nie celkom
                  </button>
                </div>
                {unclearNoting && (
                  <>
                    <label className="flex flex-col gap-1 text-xs text-[var(--color-text-secondary)]">
                      Čo nebolo jasné
                      <textarea
                        value={note}
                        onChange={(e) => setNote(e.target.value)}
                        rows={3}
                        spellCheck={true}
                        lang="sk"
                        data-no-draft="krátky zápis zo skúšky — odíde hneď so záznamom a s otázkou Poradcovi"
                        className="rounded-lg border border-[var(--color-border-default)] bg-[var(--color-canvas)] px-3 py-2 text-sm text-[var(--color-text-primary)]"
                      />
                    </label>
                    <button
                      type="button"
                      disabled={busy || !note.trim()}
                      onClick={() => void reportUnclear()}
                      className="self-start rounded-lg bg-primary-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-primary-500 disabled:opacity-50"
                    >
                      {tester ? "Zapísať" : "Zapísať a spýtať sa Poradcu"}
                    </button>
                  </>
                )}
              </div>
            )}
            {noting && (
              <div className="flex flex-col gap-2">
                <label className="flex flex-col gap-1 text-xs text-[var(--color-text-secondary)]">
                  Čo sa stalo
                  <textarea
                    value={note}
                    onChange={(e) => setNote(e.target.value)}
                    rows={3}
                    spellCheck={true}
                    lang="sk"
                    data-no-draft="krátky zápis zo skúšky — odíde hneď so záznamom a s otázkou Poradcovi"
                    className="rounded-lg border border-[var(--color-border-default)] bg-[var(--color-canvas)] px-3 py-2 text-sm text-[var(--color-text-primary)]"
                  />
                </label>
                <button
                  type="button"
                  disabled={busy || !note.trim()}
                  onClick={() => void reportBroken()}
                  className="self-start rounded-lg bg-primary-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-primary-500 disabled:opacity-50"
                >
                  {tester ? "Zapísať a pripraviť tiket" : "Zapísať a spýtať sa Poradcu"}
                </button>
              </div>
            )}
            {postponing && (
              <div className="flex flex-col gap-2">
                <label className="flex flex-col gap-1 text-xs text-[var(--color-text-secondary)]">
                  Prečo sa to teraz nedá vyskúšať
                  <textarea
                    value={note}
                    onChange={(e) => setNote(e.target.value)}
                    rows={2}
                    spellCheck={true}
                    lang="sk"
                    data-no-draft="krátky dôvod odloženia — odíde hneď so záznamom zo skúšky"
                    className="rounded-lg border border-[var(--color-border-default)] bg-[var(--color-canvas)] px-3 py-2 text-sm text-[var(--color-text-primary)]"
                  />
                </label>
                <button
                  type="button"
                  disabled={busy || !note.trim()}
                  onClick={() => void reportPostponed()}
                  className="self-start rounded-lg bg-primary-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-primary-500 disabled:opacity-50"
                >
                  Odložiť a pokračovať
                </button>
              </div>
            )}
          </>
        ) : (
          <div role="status" className="flex flex-col gap-2">
            <h3 className="text-base font-bold text-[var(--color-text-primary)]">
              Súhrn skúšky
            </h3>
            <p className="text-sm text-[var(--color-text-secondary)]">
              Funguje: {works.length} · Nefunguje: {broken.length} · Nebolo
              jasné: {unclear.length}
              {later.length > 0 && <> · Neskôr: {later.length}</>} · Spolu:{" "}
              {changes.length}
            </p>
            {later.length > 0 && (
              <p className="text-sm text-[var(--color-state-warning-fg)]">
                Teraz sa nedá vyskúšať:{" "}
                {later.map((c) => `${named(c)} (${whyLater(c)})`).join("; ")}. Vyskúšaj ich, keď to pôjde — v
                zozname „Čo otestovať“ nižšie.
              </p>
            )}
            {elsewhere.length > 0 && (
              <p className="text-sm text-[var(--color-text-secondary)]">
                Z toho overené u iného zákazníka (rovnaké pre všetkých): {elsewhere.length} —{" "}
                {elsewhere.map((c) => `${named(c)} (${checkOf(c)?.from_customer})`).join(", ")}.
              </p>
            )}
            {unclear.length > 0 && (
              <p className="text-sm text-[var(--color-text-secondary)]">
                Nebolo jasné: {unclear.map(named).join(", ")}.
                {tester ? " Čo nebolo jasné, je zapísané pri zmene." : " Návrhy Poradcu, ako to sprehľadniť, sú v Plane tiketoch projektu."}
              </p>
            )}
            {tester ? (
              <p className="text-sm text-[var(--color-text-secondary)]">
                {broken.length > 0 && <>Nefunguje: {broken.map(named).join(", ")} — tikety sú v Plane tiketoch projektu. </>}
                {TESTER_DONE}
              </p>
            ) : broken.length === 0 ? (
              <button
                type="button"
                onClick={() => onAccept(row)}
                className="self-start rounded-lg bg-primary-600 px-4 py-2 text-sm font-semibold text-white hover:bg-primary-500"
              >
                {later.length > 0 ? "Akceptovať" : "Všetko funguje — Akceptovať"}
              </button>
            ) : (
              <p className="text-sm text-[var(--color-state-warning-fg)]">
                Nefunguje: {broken.map(named).join(", ")}. Tikety z
                rozhovoru s Poradcom sú v Plane tiketoch projektu — oprav ich
                rýchlou opravou alebo v novej verzii a skúšku zopakuj.
              </p>
            )}
          </div>
        )}
        <ErrorNote error={error} />
        {filing && <PreparedTicketDialog slug={slug} prepared={filing} onClose={() => setFiling(null)} />}
      </div>

      {!tester && (
      <div className="flex flex-col rounded-xl border border-[var(--color-border-default)] bg-[var(--color-surface)] lg:col-span-2">
        <div className="border-b border-[var(--color-border-default)] px-4 py-3">
          <h3 className="text-sm font-bold text-[var(--color-text-primary)]">
            Poradca pri skúške
          </h3>
          <p className="text-[11px] text-[var(--color-text-muted)]">
            Pozná verziu, zákazníka a zmenu, ktorú skúšaš; číta Špecifikáciu a
            údaje v UAT.
          </p>
        </div>
        <div className="flex max-h-[28rem] flex-col gap-3 overflow-y-auto px-4 py-3">
          {(detail?.messages ?? []).map((m) =>
            m.author === "poradca" ? (
              <PoradcaAnswer key={m.id} message={m} scopeVersion={null} />
            ) : m.author === "dedo" ? (
              <DedoQuestionCard
                key={m.id}
                message={m}
                agentName="Poradca"
                running={running}
                onContinue={continueWithDedo}
              />
            ) : (
              <p
                key={m.id}
                className="self-end whitespace-pre-line rounded-lg bg-[var(--color-canvas)] px-3 py-2 text-sm text-[var(--color-text-primary)]"
              >
                {m.content}
              </p>
            ),
          )}
          {!detail && (
            <p className="text-xs text-[var(--color-text-muted)]">
              Keď niečo nefunguje alebo váhaš, napíš sem — aj so snímkou
              obrazovky.
            </p>
          )}
        </div>
        <div className="border-t border-[var(--color-border-default)] p-3">
          <PoradcaComposer
            draftKey={`uat-talk:${slug}:${version}:${row.customer_id}`}
            onAsk={async (question, files) => {
              const context = change
                ? `${testContext(change.version, row.customer_name, change)}\n\n`
                : "";
              await ask(
                conversationId ? question : `${context}${question}`,
                files,
              );
            }}
            disabledReason={null}
            limits={status}
            incoming={null}
            placeholder="Čo vidíš, čo si čakal…"
          />
        </div>
      </div>
      )}
    </section>
  );
}

/** DEV-633 — what was tried at the customer across every version its UAT carries (as „Čo otestovať“ counts it, DEV-247),
 *  asked again when a check of that customer is written anywhere on the screen; `null` until known. */
function useUatProgress(row: DeployMatrixRow | undefined): UatProgress | null {
  const customerId = row?.customer_id ?? "";
  const toTry = row?.uat_version ? versionsToTry(row, row.uat_version).join(" ") : "";
  const key = `${customerId} ${toTry}`;
  const [round, setRound] = useState(0);
  const [known, setKnown] = useState<{ key: string; progress: UatProgress } | null>(null);
  useEffect(() => {
    if (!customerId) return;
    return onServerChange(({ path }) => {
      if (path.startsWith(`/customers/${customerId}/uat-checks`)) setRound((n) => n + 1);
    });
  }, [customerId]);
  useEffect(() => {
    if (!customerId || !toTry) return;
    let live = true;
    Promise.all(toTry.split(" ").map((v) => getUatChecks(customerId, v)))
      .then((all) => live && setKnown({ key, progress: combineProgress(all) }))
      // Not known reads as still to try — the offer to try stays, never a „done“ on a guess.
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [customerId, toTry, key, round]);
  return known?.key === key ? known.progress : null;
}

/** DEV-633: the customer's version is accepted. */
function isAccepted(row: DeployMatrixRow): boolean {
  return !!row.uat_version && (row.accepted_versions ?? []).includes(row.uat_version);
}

/** The walkthrough for the customer the Manažér picks among those running a version on UAT — DEV-633: first one not
 *  accepted yet; an accepted one says it is done and offers PROD, one tried through offers to accept it. */
export function UatWalkthroughSection({
  slug,
  rows,
  onAccept,
  onProd,
  byTicket,
  appName,
  tester = false,
}: {
  slug: string;
  rows: DeployMatrixRow[];
  onAccept: (row: DeployMatrixRow) => void;
  /** DEV-633: the next step of an accepted version — the page opens PROD. */
  onProd: () => void;
  /** DEV-588: the app signs in by a ticket from NEX Manager. */
  byTicket: boolean;
  /** DEV-728: the app's name for its buttons. */
  appName: string;
  /** DEV-769: a UAT tester tries and records — accepting the version and going on to PROD are the Manažér's. */
  tester?: boolean;
}) {
  const onUat = rows.filter((r) => r.uat_version);
  // Picked by the Manažér, else the first not accepted yet — chosen from the rows as they are now, also when they
  // arrive after the first draw (the matrix loads after the page).
  // DEV-694: a walkthrough left open (the strip „Rozpracované“ leads back to it) opens again at its customer.
  const [customerId, setCustomerId] = useState<string>(() => rememberedWalkthrough(slug) ?? "");
  const [open, setOpenState] = useState(() => rememberedWalkthrough(slug) !== null);
  const row =
    onUat.find((r) => r.customer_id === customerId) ?? onUat.find((r) => !isAccepted(r)) ?? onUat[0];
  const setOpen = (next: boolean) => {
    if (next && row) rememberWalkthrough(slug, row.customer_id);
    else forgetWalkthrough(slug);
    setOpenState(next);
  };
  const progress = useUatProgress(row);
  if (!row?.uat_version) return null;
  const standing = uatStanding(row, progress);
  const counted = progress && progress.total > 0 ? { tested: progress.tested, total: progress.total } : null;
  const quiet =
    "rounded-lg border border-[var(--color-border-default)] px-3 py-1.5 text-xs font-medium text-[var(--color-text-secondary)] hover:text-[var(--color-text-primary)]";
  const primary = "rounded-lg bg-primary-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-primary-500";
  return (
    <section aria-label="Skúšať so Sprievodcom" className="mt-6">
      <div className="flex flex-wrap items-end gap-3">
        <h2 className="text-sm font-semibold text-[var(--color-text-primary)]">
          Skúška so Sprievodcom
        </h2>
        {onUat.length > 1 && (
          <label className="flex items-center gap-2 text-xs text-[var(--color-text-secondary)]">
            Zákazník
            <select
              value={row.customer_id}
              onChange={(e) => {
                setCustomerId(e.target.value);
                if (open) rememberWalkthrough(slug, e.target.value);
              }}
              className="rounded-md border border-[var(--color-border-default)] bg-[var(--color-canvas)] px-2 py-1 text-xs text-[var(--color-text-primary)]"
            >
              {onUat.map((r) => (
                <option key={r.customer_id} value={r.customer_id}>
                  {r.customer_name} — {r.uat_version}
                  {isAccepted(r) ? " ✓ akceptované" : ""}
                </option>
              ))}
            </select>
          </label>
        )}
        {!open && standing === "testing" && (
          <button type="button" onClick={() => setOpen(true)} className={primary}>
            Skúšať so Sprievodcom — {row.uat_version} u <span className="text-[var(--color-role-name,currentColor)]">{row.customer_name}</span>
          </button>
        )}
        {!open && standing === "ready" && !tester && (
          <button type="button" onClick={() => onAccept(row)} className={primary}>
            Akceptovať — {row.uat_version} u <span className="text-[var(--color-role-name,currentColor)]">{row.customer_name}</span>
          </button>
        )}
        {!open && standing === "accepted" && !tester && (
          <button type="button" onClick={onProd} className={primary}>
            Ďalší krok: nasadiť do PROD
          </button>
        )}
        {!open && standing !== "testing" && (
          <button type="button" onClick={() => setOpen(true)} className={quiet}>
            Skúšať znova
          </button>
        )}
        {open && (
          <button type="button" onClick={() => setOpen(false)} className={quiet}>
            Zavrieť skúšku
          </button>
        )}
      </div>
      {!open && standing === "accepted" && (
        <p role="status" className="mt-2 text-sm text-[var(--color-state-success-fg)]">
          ✓ Verzia {row.uat_version} u <span className="text-[var(--color-role-name,currentColor)]">{row.customer_name}</span> je akceptovaná
          {counted ? ` — otestované ${counted.tested} z ${counted.total}` : ""}.
        </p>
      )}
      {!open && standing === "ready" && counted && (
        <p role="status" className="mt-2 text-sm text-[var(--color-state-success-fg)]">
          ✓ Vo verzii {row.uat_version} u <span className="text-[var(--color-role-name,currentColor)]">{row.customer_name}</span> je otestované všetko ({counted.tested} z {counted.total}) a
          nič nehlási chybu.
        </p>
      )}
      {open && (
        <UatWalkthrough
          key={`${row.customer_id}:${row.uat_version}`}
          slug={slug}
          appName={appName}
          row={row}
          version={row.uat_version}
          onAccept={onAccept}
          byTicket={byTicket}
          tester={tester}
        />
      )}
    </section>
  );
}
