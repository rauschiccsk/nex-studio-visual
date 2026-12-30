// DEV-91 — what the UAT acceptance question says about the testing. Pure — tests in `test_uatTesting`.
import type { DeployMatrixRow, UatGuide, UatProgress } from "@/types/deploy";

/** DEV-91 — what the acceptance question says about the testing: „Otestované N z M.“ and what is left. */
export function acceptanceTesting(progress: UatProgress): string {
  if (!progress.total) return "";
  const parts = [`Otestované ${progress.tested} z ${progress.total}.`];
  // DEV-634: what counts as tried because it was tried at another customer — the same sentence, in the same place, as
  // the acceptance record (uat_checks.acceptance_detail).
  const elsewhere = (progress.checks ?? []).filter((c) => c.from_customer).length;
  if (elsewhere) parts.push(`Z toho overené u iného zákazníka (rovnaké pre všetkých): ${elsewhere}.`);
  const untested = progress.untested ?? [];
  const broken = progress.broken ?? [];
  // DEV-276: a release note's change ends with its own period; the sentence adds one.
  const listed = (changes: string[]) => changes.map((c) => c.replace(/\.+$/, "")).join("; ");
  // DEV-690: what waits for another app and what was postponed — each named with why, as the acceptance record keeps it.
  const withWhy = (changes: [string, string][]) =>
    changes.map(([c, why]) => `${c.replace(/\.+$/, "")} (${why.trim().replace(/\.+$/, "")})`).join("; ");
  const waiting = Object.entries(progress.waiting ?? {});
  const postponed = (progress.postponed ?? []).map(
    (item): [string, string] => [item, (progress.checks ?? []).find((c) => c.item === item)?.note ?? ""],
  );
  if (waiting.length) parts.push(`Čaká: ${withWhy(waiting)}.`);
  if (postponed.length) parts.push(`Odložené: ${withWhy(postponed)}.`);
  if (untested.length) parts.push(`Neotestované: ${listed(untested)}.`);
  if (broken.length) parts.push(`Nefunguje: ${listed(broken)}.`);
  // DEV-550: what worked but was not clear to the person — the same sentence the acceptance record keeps.
  const unclear = progress.unclear ?? [];
  if (unclear.length) parts.push(`Nebolo jasné: ${listed(unclear)}.`);
  // DEV-1124: the cards tried at the deployment to PROD — apart from the count, as the acceptance record says them.
  const atDeploy = progress.at_deploy ?? [];
  if (atDeploy.length) parts.push(`Pri nasadení na PROD sa vyskúša: ${listed(atDeploy)}.`);
  return parts.join(" ") + " ";
}

/** DEV-247: the versions to try — for the version the customer runs on UAT, every one it has not accepted. */
export function versionsToTry(row: DeployMatrixRow | undefined, version: string): string[] {
  const pending = row?.uat_version === version ? (row?.uat_versions_to_test ?? []) : [];
  return pending.length > 0 ? pending : [version];
}

/** DEV-633 — where a customer's UAT stands: its version accepted; every change of what it carries tried and working,
 *  so the next step is to accept it; or still to try. `tested` counts only the changes marked as working
 *  (`uat_checks.Progress.tested`), so all of them tested means none does not work. What was tried not known yet is
 *  still to try — the screen never says „done“ on a guess. */
export type UatStanding = "accepted" | "ready" | "testing";

export function uatStanding(row: DeployMatrixRow, progress: UatProgress | null): UatStanding {
  if (row.uat_version && (row.accepted_versions ?? []).includes(row.uat_version)) return "accepted";
  if (progress && progress.total > 0 && progress.tested >= progress.total) return "ready";
  return "testing";
}

/**
 * DEV-247 — what was tried across every version the customer's UAT carries, for the acceptance question. Each change
 * is named with its version („1.4.0: Založenie skupiny…“); a single version reads exactly as before.
 */
export function combineProgress(progresses: UatProgress[]): UatProgress {
  const [only] = progresses;
  if (progresses.length === 1 && only) return only;
  const named = (p: UatProgress, item: string) => `${p.version_number}: ${item}`;
  return {
    version_number: progresses[progresses.length - 1]?.version_number ?? "",
    items: progresses.flatMap((p) => (p.items ?? []).map((i) => named(p, i))),
    checks: progresses.flatMap((p) => (p.checks ?? []).map((c) => ({ ...c, item: named(p, c.item) }))),
    tested: progresses.reduce((sum, p) => sum + p.tested, 0),
    total: progresses.reduce((sum, p) => sum + p.total, 0),
    untested: progresses.flatMap((p) => (p.untested ?? []).map((i) => named(p, i))),
    broken: progresses.flatMap((p) => (p.broken ?? []).map((i) => named(p, i))),
    unclear: progresses.flatMap((p) => (p.unclear ?? []).map((i) => named(p, i))),
    postponed: progresses.flatMap((p) => (p.postponed ?? []).map((i) => named(p, i))),
    waiting: Object.fromEntries(
      progresses.flatMap((p) => Object.entries(p.waiting ?? {}).map(([i, why]) => [named(p, i), why])),
    ),
    at_deploy: progresses.flatMap((p) => (p.at_deploy ?? []).map((i) => named(p, i))),
  };
}

/** One change of a version's test guide. */
export interface Change {
  title: string;
  screen?: string | null;
  data?: string | null;
  steps: string[];
  expected: string[];
  /** DEV-634 — the same at every customer (tried once), depends on the customer (tried at each), or not said. */
  same_for_all?: boolean | null;
  /** DEV-634 — why it depends on the customer. */
  customer_reason?: string | null;
  /** DEV-690 — the app (and its least version) the change needs in the customer's UAT, as the card writes it. */
  requires?: string | null;
  /** DEV-749 — how the test data come about: steps on the screens before step 1, in order. */
  preparation?: string[];
  /** DEV-751 — files of the version's test set the card uses (`skuska/<meno>`). */
  files?: string[];
  /** DEV-1075 — programs of the test set (`skuska/<meno>.py`) that prepare the data no screen can make. */
  programs?: string[];
  /** DEV-727 — tried at the deployment to PROD („Kedy: pri nasadení“). */
  at_deploy?: boolean | null;
  /** DEV-1124 — the cards of older versions this one replaces (they left the list). */
  replaces?: { title: string; version: string }[];
}

/**
 * DEV-1124 — what a card says about the older cards it replaces, which left the list of cards to try. 30.12.2026 the
 * Director: „Ak neskúšajú a ani sa nedá potom aký zmyseľ je v tom, že dávame ich do zoznamu?“ — on the proposal, which
 * has the card that replaced them say which: „Súhlasím“.
 */
export function replacesSaid(replaces: { title: string; version: string }[]): string {
  const [only] = replaces;
  if (!only) return "";
  if (replaces.length === 1) return `Nahrádza kartu „${only.title}“ z verzie ${only.version} — tá sa už neskúša.`;
  const named = replaces.map((r) => `„${r.title}“ (${r.version})`).join(", ");
  return `Nahrádza karty ${named} — tie sa už neskúšajú.`;
}

/** The changes of a guide — its sections, or the release note's changes of a version from before the guide. */
export function changesOf(guide: UatGuide | undefined): Change[] {
  return guide?.source === "guide"
    ? (guide.sections ?? []).map((s) => ({
        ...s,
        steps: s.steps ?? [],
        expected: s.expected ?? [],
        preparation: s.preparation ?? [],
        files: s.files ?? [],
        programs: s.programs ?? [],
        replaces: s.replaces ?? [],
      }))
    : (guide?.changes ?? []).map((c) => ({ title: c, steps: [], expected: [] }));
}
