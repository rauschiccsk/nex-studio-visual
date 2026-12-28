// DEV-90 — what to try in UAT, under the UAT table. DEV-91 — what was tried, and a change that does not work.
//
// 12.10.2026 the Director:
// „V záložke UAT by som privýtal súhrn toho čo mám otestovať v novej verzii.“
// The agent writes the version's test guide while it builds and the verification stage checks it; this panel
// shows the guide of the verified commit — or, for a version from before the guide, the changes its release note
// lists — with each customer's UAT link and the login of its first admin. Each change is ticked off as tried, or
// marked as not working with what happened; that prepares a ticket of the project (DEV-492). What was tried is
// kept on the server per customer and version, and the acceptance records it.
//
// DEV-247 — 28.10.2026 NEX Manager for MÁGERSTAV: UAT got 1.4.1, a fast fix carrying 1.3.0 and 1.4.0 that MÁGERSTAV
// never accepted, and the guide showed 1.4.1 alone („Nie je čo skúšať“). For the version a customer runs on UAT the
// panel shows every version that UAT carries and the customer has not accepted (uat_versions_to_test), each under its
// number; what was tried is still kept per version.
//
// DEV-340 — the guide writes a placeholder where an address goes; the panel shows the full address of the customer
// being tried in its place, as a link (lib/uatAddresses).
//
// DEV-588 — every way into the app opens it through UatAppLink: an app that signs in by a ticket from NEX Manager opens
// signed in, as „Spustiť“; a plain link landed on its „Chýba lístok na spustenie“.
import { Fragment, useEffect, useState, type ReactNode } from "react";
import { AlertTriangle, ExternalLink, ListChecks } from "lucide-react";

import ErrorNote from "@/components/common/ErrorNote";
import { getUatChecks, getUatGuide, setUatCheck } from "@/services/api/deploy";
import { humanizeApiError, type HumanError } from "@/services/apiError";
import { uatTicket } from "@/lib/preparedTicket";
import PreparedTicketDialog, { type PreparedText } from "@/components/planeTickets/PreparedTicketDialog";
import { changesOf, combineProgress, versionsToTry, type Change } from "@/lib/uatTesting";
import { CardPreparation } from "@/components/deploy/UatPreparation";
import SkusacEvidence from "@/components/deploy/SkusacEvidence";
import { addressesOf, withAddresses } from "@/lib/uatAddresses";
import UatAppLink, { type UatOpening } from "@/components/deploy/UatAppLink";
import { UatOpenButtons } from "@/components/deploy/UatOpenLinks";
import type { DeployMatrixRow, UatGuide, UatProgress } from "@/types/deploy";
import { useAuthStore } from "@/store/authStore";

interface Props {
  slug: string;
  /** Verified versions, newest first — the ones UAT can get. */
  versions: string[];
  rows: DeployMatrixRow[];
  /** DEV-588: the app signs in by a ticket from NEX Manager — its addresses open through the launch. */
  byTicket: boolean;
  /** DEV-728: the app's name — its link says what it opens. */
  appName: string;
  /** DEV-769: a UAT tester records what it found under its own name — a change the Manažér postponed, or one somebody
   *  else recorded, is not its to change (the backend refuses it the same). */
  tester?: boolean;
}

/** DEV-769 — what a tester reads on a change the Manažér postponed, instead of the buttons it may not use there.
 *  @internal — exported for its test. */
export const TESTER_LEAVES_POSTPONED = "Odložil Manažér — skúša sa, až keď ho uvoľní.";


/** DEV-595 — whether the customer's UAT runs the version or carries it (DEV-247): only such a version is tried, its
 *  changes marked and turned into tickets. 02.12.2026 Orthodox Typikon 1.1.1 was marked at SKIT o.z. before it reached
 *  UAT — what was tried was 1.1.0. */
function triedOnUat(row: DeployMatrixRow | undefined, version: string): boolean {
  return (row?.uat_versions_to_test ?? []).includes(version);
}

/** DEV-595: why the version is only to read at this customer — which version its UAT runs. */
function notOnUat(row: DeployMatrixRow, version: string): string {
  const runs = row.uat_version ? `beží tam ${row.uat_version}` : "UAT tam ešte nie je";
  return (
    `Verzia ${version} v UAT u zákazníka ${row.customer_name} nebeží — ${runs}. Návod si môžeš prečítať; skúšať a ` +
    "hlásiť, čo nefunguje, sa dá, až keď ju tam nasadíš („Nasadiť“ v riadku zákazníka)."
  );
}

/** The note box belongs to one change of one version. */
function key(version: string, title: string): string {
  return `${version}\u0000${title}`;
}


/** The customer whose UAT is being tried: the one that runs this version there, else the first. */
function defaultCustomer(rows: DeployMatrixRow[], version: string): string {
  return (rows.find((r) => r.uat_version === version) ?? rows[0])?.customer_id ?? "";
}

/** DEV-691 — the guide marks a button or a screen as `**…**`; it reads bold. A lone `**` stays as written, so nothing of
 *  the text is lost. 09.12.2026 NEX Finance 0.2.0 showed „kliknite **Načítať teraz**“ in every step. */
function withBold(text: string): ReactNode[] {
  return text
    .split(/\*\*([^*]+?)\*\*/)
    .map((part, i) => (i % 2 === 1 ? <strong key={i} className="font-semibold">{part}</strong> : part));
}

const STARS = "**";

/** DEV-340: a sentence of the guide with the customer's address in place of its placeholder, as a link — DEV-588: one
 *  that opens the app the way the app is entered. DEV-691: an address the guide writes in bold is a bold link. */
export function Linked({
  text,
  addresses,
  opening,
}: {
  text: string;
  addresses: Record<string, string>;
  opening: UatOpening;
}) {
  const parts = withAddresses(text, addresses).map((part) => ({ ...part, bold: false }));
  parts.forEach((part, i) => {
    const before = parts[i - 1];
    const after = parts[i + 1];
    if ("url" in part && before && "text" in before && after && "text" in after) {
      if (before.text.endsWith(STARS) && after.text.startsWith(STARS)) {
        before.text = before.text.slice(0, -STARS.length);
        after.text = after.text.slice(STARS.length);
        part.bold = true;
      }
    }
  });
  return (
    <>
      {parts.map((part, i) => {
        if (!("url" in part)) return <Fragment key={i}>{withBold(part.text)}</Fragment>;
        const link = (
          <UatAppLink
            url={part.url}
            opening={opening}
            className="break-all text-left text-[var(--color-text-link)] underline hover:text-[var(--color-accent-primary-hover)]"
          >
            {part.url}
          </UatAppLink>
        );
        return part.bold ? (
          <strong key={i} className="font-semibold">
            {link}
          </strong>
        ) : (
          <Fragment key={i}>{link}</Fragment>
        );
      })}
    </>
  );
}

export default function UatGuidePanel({ slug, versions, rows, byTicket, appName, tester = false }: Props) {
  // DEV-839: its own record is known by the account — ``checked_by`` is the person's name, not the user name.
  const me = useAuthStore((s) => s.user?.id);
  const mine = (check?: { checked_by_id?: string | null }) => me != null && check?.checked_by_id === me;
  const [version, setVersion] = useState<string>(versions[0] ?? "");
  const [customerId, setCustomerId] = useState<string>(() => defaultCustomer(rows, versions[0] ?? ""));
  const [guides, setGuides] = useState<Record<string, UatGuide>>({});
  const [progresses, setProgresses] = useState<Record<string, UatProgress>>({});
  const [error, setError] = useState<HumanError | null>(null);
  const [busy, setBusy] = useState(false);
  const [noting, setNoting] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [filing, setFiling] = useState<PreparedText | null>(null);
  // DEV-588: what the launch said when it could not open the app.
  const [launchSaid, setLaunchSaid] = useState<string | null>(null);

  useEffect(() => {
    if (!versions.includes(version)) setVersion(versions[0] ?? "");
  }, [versions, version]);

  useEffect(() => {
    if (!rows.some((r) => r.customer_id === customerId)) setCustomerId(defaultCustomer(rows, version));
  }, [rows, customerId, version]);

  const customer = rows.find((r) => r.customer_id === customerId);
  const toTry = version ? versionsToTry(customer, version) : [];
  const toTryKey = toTry.join(" ");

  useEffect(() => {
    if (!toTryKey) return;
    let live = true;
    setGuides({});
    setError(null);
    for (const v of toTryKey.split(" ")) {
      getUatGuide(slug, v)
        .then((g) => live && setGuides((all) => ({ ...all, [v]: g })))
        .catch((e) => live && setError(humanizeApiError(e, "Návod na skúšku sa nepodarilo načítať")));
    }
    return () => {
      live = false;
    };
  }, [slug, toTryKey]);

  useEffect(() => {
    if (!toTryKey || !customerId) return;
    let live = true;
    setProgresses({});
    for (const v of toTryKey.split(" ")) {
      getUatChecks(customerId, v)
        .then((p) => live && setProgresses((all) => ({ ...all, [v]: p })))
        .catch((e) => live && setError(humanizeApiError(e, "Čo už je vyskúšané, sa nepodarilo načítať")));
    }
    return () => {
      live = false;
    };
  }, [customerId, toTryKey]);

  if (!versions.length) return null;
  const guide = guides[version];
  const login = new Map((guide?.logins ?? []).map((l) => [l.customer_id, l.login]));
  const loaded = toTry.map((v) => progresses[v]).filter((p): p is UatProgress => p != null);
  const progress = loaded.length === toTry.length && loaded.length > 0 ? combineProgress(loaded) : null;
  const earlier = toTry.slice(0, -1);

  async function record(v: string, item: string, status: "tested" | "broken" | null, text?: string): Promise<boolean> {
    if (!customerId) return false;
    setBusy(true);
    setError(null);
    try {
      const saved = await setUatCheck(customerId, { version_number: v, item, status, note: text ?? null });
      setProgresses((all) => ({ ...all, [v]: saved }));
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
        customerId: customerId ?? "",
        customer: customer?.customer_name ?? "",
        title: change.title,
        steps: change.steps,
        expected: change.expected,
        note: text,
      }),
    );
    setNoting(null);
    setNote("");
  }

  /** DEV-247: one version's walkthrough — under its number when the customer has more than one to try. */
  function renderVersion(v: string) {
    const g = guides[v];
    const changes = changesOf(g);
    const checks = new Map((progresses[v]?.checks ?? []).map((c) => [c.item, c]));
    const addresses = addressesOf(g, customerId, Boolean(customer?.uat_url));
    const opening: UatOpening = { slug, customerId, byTicket, onSaid: setLaunchSaid };
    return (
      <div key={v}>
        {toTry.length > 1 && (
          <h3 className="mt-5 border-b border-[var(--color-border-default)] pb-1 text-sm font-semibold text-[var(--color-text-primary)]">
            Verzia {v}
          </h3>
        )}
          {!g && !error && <p className="mt-3 text-xs text-[var(--color-text-muted)]">Načítavam návod…</p>}

          {g?.source === "guide" && g.nothing_to_test && changes.length === 0 && (
            <p className="mt-3 text-sm text-[var(--color-text-secondary)]">
              Nie je čo skúšať: <Linked text={g.nothing_to_test} addresses={addresses} opening={opening} />
            </p>
          )}
          {g?.source === "release_notes" && (
            <p className="mt-3 text-xs text-[var(--color-text-muted)]">
              Návod na skúšku pre túto verziu nevznikol — toto sú zmeny z jej poznámok k vydaniu:
            </p>
          )}
          {changes.length > 0 && (
            <ol className="mt-3 space-y-3">
              {changes.map((change) => {
                const check = checks.get(change.title);
                const broken = check?.status === "broken";
                // DEV-634: a change the same at every customer, recorded at another one — said in one line, not
                // offered to try again here.
                if (check?.from_customer) {
                  return (
                    <li key={change.title} className="rounded border border-[var(--color-border-default)] p-3">
                      <h3 className="text-sm font-semibold text-[var(--color-text-primary)]">{change.title}</h3>
                      <p
                        className={`mt-1 text-xs ${broken ? "text-[var(--color-state-warning-fg)]" : "text-[var(--color-state-success-fg)]"}`}
                      >
                        {broken
                          ? `Nefunguje — zistené u ${check.from_customer}${check.note ? `: ${check.note.replace(/\.+$/, "")}` : ""}. Rovnaké pre všetkých zákazníkov.`
                          : `✓ Overené u ${check.from_customer} — rovnaké pre všetkých zákazníkov.`}
                      </p>
                    </li>
                  );
                }
                return (
                  <li key={change.title} className="rounded border border-[var(--color-border-default)] p-3">
                    <h3 className="text-sm font-semibold text-[var(--color-text-primary)]">{change.title}</h3>
                    {change.same_for_all === true && (
                      <p className="mt-1 text-xs text-[var(--color-text-muted)]">
                        Rovnaké pre všetkých zákazníkov — stačí vyskúšať u jedného.
                      </p>
                    )}
                    {/* DEV-690: a change that cannot be tried now says why — it waits for another app, or it was
                        postponed; it is still tried like any other once it can be. */}
                    {progresses[v]?.waiting?.[change.title] && (
                      <p className="mt-1 text-xs text-[var(--color-state-warning-fg)]">
                        Teraz sa nedá vyskúšať — {progresses[v]?.waiting?.[change.title]}.
                      </p>
                    )}
                    {check?.status === "postponed" && (
                      <p className="mt-1 text-xs text-[var(--color-state-warning-fg)]">
                        Odložené{check.note ? ` — ${check.note.replace(/\.+$/, "")}` : ""}.
                      </p>
                    )}
                    {change.same_for_all === false && (
                      <p className="mt-1 text-xs text-[var(--color-text-muted)]">
                        Závisí od zákazníka{change.customer_reason ? `: ${change.customer_reason}` : ""} — skúša sa u
                        každého.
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

                    {tester && check?.status === "postponed" && (
                      <p className="mt-2 text-xs text-[var(--color-text-muted)]">{TESTER_LEAVES_POSTPONED}</p>
                    )}
                    {customerId && progresses[v] && triedOnUat(customer, v) && !(tester && check?.status === "postponed") && (
                      <div className="mt-2 flex flex-wrap items-center gap-3 text-xs">
                        {broken ? (
                          <>
                            <span className="inline-flex items-center gap-1 text-[var(--color-state-warning-fg)]">
                              <AlertTriangle className="h-3.5 w-3.5" aria-hidden /> Nefunguje
                              {check?.note ? `: ${check.note}` : ""}
                            </span>
                            {/* DEV-839: a change fixed after „Nefunguje“ is found working again — over a tester's own
                                record and over the Manažér's, as the server lets it (DEV-769). */}
                            <label className="inline-flex cursor-pointer items-center gap-1.5 text-[var(--color-text-secondary)] pointer-coarse:min-h-11">
                              <input
                                type="checkbox"
                                checked={false}
                                disabled={busy}
                                onChange={() => void record(v, change.title, "tested")}
                              />
                              Vyskúšané
                            </label>
                            {/* DEV-981: a change Skúšač UAT found broken has the ticket it filed — not a second one. */}
                            {!check?.ticket && (
                              <button
                                type="button"
                                disabled={busy}
                                onClick={() => void prepareFix(v, change, check?.note ?? "")}
                                className="rounded border border-[var(--color-border-default)] px-2 py-1 text-[var(--color-text-secondary)] hover:text-[var(--color-text-primary)] disabled:opacity-50"
                              >
                                Pripraviť tiket
                              </button>
                            )}
                            {(!tester || mine(check)) && (
                              <button
                                type="button"
                                disabled={busy}
                                onClick={() => void record(v, change.title, null)}
                                className="rounded px-2 py-1 text-[var(--color-text-muted)] hover:text-[var(--color-text-primary)] disabled:opacity-50"
                              >
                                Zrušiť záznam
                              </button>
                            )}
                          </>
                        ) : (
                          <>
                            <label className="inline-flex cursor-pointer items-center gap-1.5 text-[var(--color-text-secondary)] pointer-coarse:min-h-11">
                              <input
                                type="checkbox"
                                checked={check?.status === "tested"}
                                // DEV-769: a tester takes back only what it recorded itself.
                                disabled={busy || (tester && check?.status === "tested" && !mine(check))}
                                onChange={(e) => void record(v, change.title, e.target.checked ? "tested" : null)}
                              />
                              Vyskúšané
                            </label>
                            <button
                              type="button"
                              aria-expanded={noting === key(v, change.title)}
                              disabled={busy}
                              onClick={() => {
                                setNoting(noting === key(v, change.title) ? null : key(v, change.title));
                                setNote("");
                              }}
                              className="rounded border border-[var(--color-border-default)] px-2 py-1 text-[var(--color-text-secondary)] hover:text-[var(--color-text-primary)] disabled:opacity-50"
                            >
                              Nefunguje
                            </button>
                          </>
                        )}
                      </div>
                    )}
                    {check && <SkusacEvidence check={check} tester={tester} />}
                    {noting === key(v, change.title) && !broken && (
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
                            className="mt-1 w-full rounded border border-[var(--color-border-default)] bg-[var(--color-surface)] px-2 py-1 text-sm text-[var(--color-text-primary)]"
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
                  </li>
                );
              })}
            </ol>
          )}
          {g?.source === "none" && (
            <p className="mt-3 text-sm text-[var(--color-text-secondary)]">
              Pre túto verziu nie je čo ukázať — nemá návod na skúšku ani poznámky k vydaniu.
            </p>
          )}
      </div>
    );
  }

  return (
    <section aria-labelledby="uat-guide-heading" className="mt-6 rounded-lg border border-[var(--color-border-default)] bg-[var(--color-surface)] p-4">
      <div className="flex flex-wrap items-center gap-2">
        <ListChecks className="h-4 w-4 text-[var(--color-text-secondary)]" aria-hidden />
        <h2 id="uat-guide-heading" className="text-sm font-semibold text-[var(--color-text-primary)]">
          Čo otestovať vo verzii
        </h2>
        <select
          aria-label="Verzia, ktorú skúšaš"
          value={version}
          onChange={(e) => setVersion(e.target.value)}
          className="max-w-full min-w-0 rounded border border-[var(--color-border-default)] bg-[var(--color-surface)] px-2 py-1 text-sm text-[var(--color-text-primary)]"
        >
          {versions.map((v) => (
            <option key={v} value={v}>
              {v}
            </option>
          ))}
        </select>
        {rows.length > 1 && (
          <select
            aria-label="Zákazník, u ktorého skúšaš"
            value={customerId}
            onChange={(e) => setCustomerId(e.target.value)}
            className="max-w-full min-w-0 rounded border border-[var(--color-border-default)] bg-[var(--color-surface)] px-2 py-1 text-sm text-[var(--color-role-name,var(--color-text-primary))]"
          >
            {rows.map((r) => (
              <option key={r.customer_id} value={r.customer_id}>
                {r.customer_name}
              </option>
            ))}
          </select>
        )}
        {progress && progress.total > 0 && (
          <span className="text-xs text-[var(--color-text-secondary)]">
            Otestované {progress.tested} z {progress.total}
            {(progress.broken ?? []).length > 0 && ` · nefunguje ${(progress.broken ?? []).length}`}
          </span>
        )}
      </div>

      {rows.some((r) => r.uat_url) && (
        <ul className="mt-3 space-y-1 text-xs text-[var(--color-text-secondary)]">
          {rows
            .filter((r) => r.uat_url)
            .map((r) => (
              <li key={r.customer_id} className="flex flex-wrap items-center gap-x-2">
                <span className="font-medium text-[var(--color-role-name,var(--color-text-primary))]">{r.customer_name}:</span>
                {(r.uat_urls ?? []).length === 0 ? (
                  <UatOpenButtons
                    appName={appName}
                    row={r}
                    opening={{ slug, customerId: r.customer_id, byTicket, onSaid: setLaunchSaid }}
                    className="inline-flex items-center gap-1 text-[var(--color-text-link)] hover:text-[var(--color-accent-primary-hover)] pointer-coarse:min-h-11 pointer-coarse:min-w-11"
                  />
                ) : (
                  // DEV-164: a Web project — the administration and the web each have their address.
                  (r.uat_urls ?? []).map((link) => (
                    <UatAppLink
                      key={link.url}
                      url={link.url}
                      opening={{ slug, customerId: r.customer_id, byTicket, onSaid: setLaunchSaid }}
                      className="inline-flex items-center gap-1 text-[var(--color-text-link)] hover:text-[var(--color-accent-primary-hover)] pointer-coarse:min-h-11 pointer-coarse:min-w-11"
                    >
                      <ExternalLink className="h-3 w-3" aria-hidden /> {link.label}
                    </UatAppLink>
                  ))
                )}
                {login.get(r.customer_id) && <span>prihlásenie: {login.get(r.customer_id)}</span>}
              </li>
            ))}
        </ul>
      )}

      {launchSaid && (
        <p role="alert" className="mt-2 text-xs text-[var(--color-state-error-fg)]">
          {launchSaid}
        </p>
      )}
      <ErrorNote error={error} className="mt-3" />
      {earlier.length > 0 && customer && (
        <p className="mt-3 text-sm text-[var(--color-role-name,var(--color-text-secondary))]">
          {`Na UAT je verzia ${version} a nesie aj ${earlier.length === 1 ? "verziu" : "verzie"} ${earlier.join(", ")}, ${
            earlier.length === 1 ? "ktorú" : "ktoré"
          } ${customer.customer_name} ešte neakceptoval — vyskúšaj všetky.`}
        </p>
      )}
      {/* DEV-648 — said only when UAT runs another version or none: a version that runs there never „nebeží“. */}
      {customer && version && !triedOnUat(customer, version) && customer.uat_version !== version && (
        <p className="mt-3 text-sm text-[var(--color-state-warning-fg)]">{notOnUat(customer, version)}</p>
      )}
      {toTry.map((v) => renderVersion(v))}
      {filing && <PreparedTicketDialog slug={slug} prepared={filing} onClose={() => setFiling(null)} />}
    </section>
  );
}
