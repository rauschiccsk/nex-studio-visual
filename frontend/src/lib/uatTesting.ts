// DEV-91 — what the UAT acceptance question says about the testing. Pure — tests in `test_uatTesting`.
import type { UatGuide, UatProgress } from "@/types/deploy";

/** DEV-91 — what the acceptance question says about the testing: „Otestované N z M.“ and what is left. */
export function acceptanceTesting(progress: UatProgress): string {
  if (!progress.total) return "";
  const parts = [`Otestované ${progress.tested} z ${progress.total}.`];
  const untested = progress.untested ?? [];
  const broken = progress.broken ?? [];
  // DEV-276: a release note's change ends with its own period; the sentence adds one.
  const listed = (changes: string[]) => changes.map((c) => c.replace(/\.+$/, "")).join("; ");
  if (untested.length) parts.push(`Neotestované: ${listed(untested)}.`);
  if (broken.length) parts.push(`Nefunguje: ${listed(broken)}.`);
  return parts.join(" ") + " ";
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
  };
}

/** One change of a version's test guide. */
export interface Change {
  title: string;
  screen?: string | null;
  data?: string | null;
  steps: string[];
  expected: string[];
}

/** The changes of a guide — its sections, or the release note's changes of a version from before the guide. */
export function changesOf(guide: UatGuide | undefined): Change[] {
  return guide?.source === "guide"
    ? (guide.sections ?? []).map((s) => ({ ...s, steps: s.steps ?? [], expected: s.expected ?? [] }))
    : (guide?.changes ?? []).map((c) => ({ title: c, steps: [], expected: [] }));
}

/** What Poradca is told before the person's own words — the version, the customer and the change being tried. */
export function testContext(
  version: string,
  customer: string,
  change: Change,
): string {
  const steps = change.steps.map((step, i) => `${i + 1}. ${step}`).join("\n");
  return [
    `Skúšam v UAT verziu ${version} u zákazníka ${customer}. Zmena: „${change.title}“.`,
    change.screen ? `Obrazovka: ${change.screen}.` : "",
    change.data ? `Údaje: ${change.data}.` : "",
    steps ? `Kroky:\n${steps}` : "",
    change.expected.length ? `Očakávané: ${change.expected.join(" ")}` : "",
    "Posúď zo Špecifikácie a z údajov v UAT, či je to chyba aplikácie, nejasný návod alebo očakávané správanie. " +
      "Ak je to chyba, navrhni tiket projektu s krokmi, čo sa stalo a čo malo byť.",
  ]
    .filter(Boolean)
    .join("\n");
}

