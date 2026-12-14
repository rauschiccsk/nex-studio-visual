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
      }))
    : (guide?.changes ?? []).map((c) => ({ title: c, steps: [], expected: [] }));
}

/** The version, the customer and the change being tried — what Poradca reads before anything else. */
function changeLines(version: string, customer: string, change: Change): string[] {
  const steps = change.steps.map((step, i) => `${i + 1}. ${step}`).join("\n");
  return [
    // DEV-693: a name ending with its own period (MÁGERSTAV s.r.o.) gets no second one.
    `Skúšam v UAT verziu ${version} u zákazníka ${customer.replace(/\.+$/, "")}. Zmena: „${change.title}“.`,
    change.screen ? `Obrazovka: ${change.screen}.` : "",
    change.data ? `Údaje: ${change.data}.` : "",
    // DEV-749/751 — Poradca knows how the data came about, to tell an unclear preparation from a fault.
    change.preparation?.length ? `Príprava:\n${change.preparation.map((p) => `- ${p}`).join("\n")}` : "",
    change.files?.length ? `Súbory zo skúšobnej sady: ${change.files.join(", ")}.` : "",
    steps ? `Kroky:\n${steps}` : "",
    change.expected.length ? `Očakávané: ${change.expected.join(" ")}` : "",
  ];
}

/** What Poradca is told before the person's own words — the version, the customer and the change being tried. */
export function testContext(
  version: string,
  customer: string,
  change: Change,
): string {
  return [
    ...changeLines(version, customer, change),
    "Posúď zo Špecifikácie a z údajov v UAT, či je to chyba aplikácie, nejasný návod alebo očakávané správanie. " +
      "Ak je to chyba, navrhni tiket projektu s krokmi, čo sa stalo a čo malo byť.",
  ]
    .filter(Boolean)
    .join("\n");
}

/**
 * DEV-550 — the change works but was not clear to the person: Poradca is asked how to make it clearer. Director
 * 29.11.2026: „zakomponujme do našej práce intuitívnosť a prehľadosť práce s našími aplikáciami pre zákazníka ako
 * jeden z najdôležitejších faktorov.“
 */
export function clarityQuestion(
  version: string,
  customer: string,
  change: Change,
  unclear: string,
): string {
  return [
    ...changeLines(version, customer, change),
    `Zmena funguje, ale nebolo mi jasné: ${unclear}`,
    "Prehľadnosť a intuitívnosť je jedno z hlavných kritérií aplikácie. Posúď, čo by to používateľovi sprehľadnilo " +
      "(obrazovka, pomenovanie, počet krokov, hlásenie), a navrhni tiket projektu.",
  ]
    .filter(Boolean)
    .join("\n");
}

