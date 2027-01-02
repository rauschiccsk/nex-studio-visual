// DEV-982 — where one card of the version's UAT test stands, as the UAT page shows it on the card before it is opened:
// what a person or Tester UAT recorded, what Tester is trying now or left for a person, or that it still waits.
// One rule for the page and its tests.
import type { SkusacComeBack, SkusacResult, SkusacRun, UatProgress } from "@/types/deploy";
import { live } from "@/lib/skusac";
import { formatTime } from "@/utils/format";

type Check = NonNullable<UatProgress["checks"]>[number];

export type CardState =
  | "tested"
  | "broken"
  | "postponed"
  | "waiting"
  | "trying"
  | "later"
  | "human"
  // DEV-1385 — Tester cannot try it for a fault of NEX Studio Visual itself: no person tries it, a new version fixes it.
  | "for_cockpit"
  // DEV-1395 — the version of NEX Studio Visual that fixes it runs already: Tester tries the card again.
  | "cockpit_fixed"
  | "unfinished"
  | "open"
  // DEV-1124 — tried at the deployment to PROD: in the grey part at the end of the list, never counted in UAT.
  | "at_deploy";

export const CARD_LABELS: Record<CardState, string> = {
  tested: "Vyskúšané",
  broken: "Nefunguje",
  postponed: "Odložené",
  waiting: "Teraz sa nedá",
  trying: "Skúša Tester",
  later: "Tester sa vráti",
  human: "Pre človeka",
  // 02.01.2027 the Director: „…nepíšme, že karta je pre človeka, ale niečo také, že pre opravu v novej verzii.“
  for_cockpit: "Na opravu v NEX Studio Visual",
  cockpit_fixed: "Opravené v NEX Studio Visual",
  unfinished: "Tester nedokončil",
  open: "Čaká",
  at_deploy: "Pri nasadení do PROD",
};

export const CARD_TONES: Record<CardState, string> = {
  tested: "bg-[var(--color-state-success-bg)] text-[var(--color-state-success-fg)]",
  broken: "bg-[var(--color-state-error-bg)] text-[var(--color-state-error-fg)]",
  postponed: "bg-[var(--color-state-warning-bg)] text-[var(--color-state-warning-fg)]",
  waiting: "bg-[var(--color-state-warning-bg)] text-[var(--color-state-warning-fg)]",
  trying: "bg-[var(--color-state-info-bg)] text-[var(--color-state-info-fg)]",
  later: "bg-[var(--color-state-info-bg)] text-[var(--color-state-info-fg)]",
  human: "bg-[var(--color-state-warning-bg)] text-[var(--color-state-warning-fg)]",
  for_cockpit: "bg-[var(--color-state-muted-bg)] text-[var(--color-state-muted-fg)]",
  cockpit_fixed: "bg-[var(--color-state-info-bg)] text-[var(--color-state-info-fg)]",
  unfinished: "bg-[var(--color-state-muted-bg)] text-[var(--color-state-muted-fg)]",
  open: "bg-[var(--color-state-muted-bg)] text-[var(--color-state-muted-fg)]",
  at_deploy: "bg-[var(--color-state-muted-bg)] text-[var(--color-state-muted-fg)]",
};

/**
 * DEV-993 — the whole row of a card in the colour of its state, with a small sign before its title, so the list reads
 * without looking at its end. 29.12.2026 the Director: „Chcel by som aby celý riadok mal príslušnú farbu v akom stave
 * sa nachádza. Okrem toho chcel by som malé ikonky pred tiež intuitívne ukazujú stav danej karty, napríklad ✅, ⚠️…“
 */
export const CARD_ROWS: Record<CardState, string> = {
  tested: "border-l-[var(--color-state-success-fg)] bg-[var(--color-state-success-bg)]",
  broken: "border-l-[var(--color-state-error-fg)] bg-[var(--color-state-error-bg)]",
  postponed: "border-l-[var(--color-state-warning-fg)] bg-[var(--color-state-warning-bg)]",
  waiting: "border-l-[var(--color-state-warning-fg)] bg-[var(--color-state-warning-bg)]",
  trying: "border-l-[var(--color-state-info-fg)] bg-[var(--color-state-info-bg)]",
  later: "border-l-[var(--color-state-info-fg)] bg-[var(--color-surface)]",
  human: "border-l-[var(--color-state-warning-fg)] bg-[var(--color-state-warning-bg)]",
  for_cockpit: "border-l-[var(--color-state-muted-fg)] bg-[var(--color-state-muted-bg)]",
  cockpit_fixed: "border-l-[var(--color-state-info-fg)] bg-[var(--color-state-info-bg)]",
  unfinished: "border-l-[var(--color-state-muted-fg)] bg-[var(--color-state-muted-bg)]",
  open: "border-l-[var(--color-state-muted-fg)] bg-[var(--color-surface)]",
  at_deploy: "border-l-[var(--color-state-muted-fg)] bg-[var(--color-state-muted-bg)]",
};

export const CARD_ICONS: Record<CardState, string> = {
  tested: "✅",
  broken: "❌",
  postponed: "⏸️",
  waiting: "⚠️",
  trying: "🔄",
  later: "⏰",
  human: "👤",
  for_cockpit: "🛠️",
  cockpit_fixed: "🔁",
  unfinished: "⏹️",
  open: "⏳",
  at_deploy: "🚀",
};

/** What Tester UAT found for the card in its latest run of the version — only a run of that very version counts. */
export function skusacResultOf(run: SkusacRun | null, version: string, title: string): SkusacResult | undefined {
  return run?.version_number === version ? run.results.find((r) => r.item === title) : undefined;
}

/** DEV-1088 — the card put off in the live run of the version, when the run comes back to it and what it checks. */
export function comeBackOf(run: SkusacRun | null, version: string, title: string): SkusacComeBack | undefined {
  return live(run) && run?.version_number === version ? run.come_backs?.find((c) => c.card === title) : undefined;
}

/** DEV-1088 — what an opened card put off says: when Tester comes back to it and what it checks then. */
export function laterSaid(come: SkusacComeBack | undefined): string {
  if (!come) return "Tester UAT kartu odložil a vráti sa k nej neskôr v tomto behu.";
  // DEV-1094 — a card put off again when it was finished says which time it is.
  const again = come.times > 1 ? ` znova (${come.times}. raz)` : "";
  return `Tester UAT kartu odložil${again} a vráti sa k nej o ${formatTime(come.at)} — vtedy overí: ${come.check}`;
}

/**
 * DEV-1085 — a card the live run of the version tries again and has not given a result yet: whatever it had before is
 * only its earlier result, and the card waits for this run. 29.12.2026 the Director: „Bolo by dobre pri opakovanom
 * teste najprv vynulovať (odstrániť farebné označenie) kariet a nastaviť stav na "čaká" lebo takto je to mätúce“.
 * DEV-1092 — which cards those are, the server says (``left``): the strip above counts by the same rule.
 */
export function againInRun(run: SkusacRun | null, version: string, title: string): boolean {
  return run?.version_number === version && run.left.includes(title);
}

/**
 * The card's state. The card Tester is trying right now says so, whatever it had before (DEV-1084); a card the live
 * run has yet to try waits for it (DEV-1085). Otherwise a record (a person's or Tester's, here or at another customer
 * for a change the same for all) is what counts; a card that waits for another app cannot be tried; what Tester left
 * without a record — for a person, for a new version of NEX Studio Visual (DEV-1385), or not finished — is said;
 * everything else waits.
 */
export function cardState(
  check: Check | undefined,
  waiting: string | undefined,
  run: SkusacRun | null,
  version: string,
  title: string,
): CardState {
  // DEV-1084 — 29.12.2026 the Director: „Nevidím ktorú kartu agent práve robí, dá sa to zistiť len z textu hore.“
  if (live(run) && run?.version_number === version && run.current === title) return "trying";
  if (againInRun(run, version, title)) return comeBackOf(run, version, title) ? "later" : "open";
  if (check?.status === "tested" || check?.status === "broken" || check?.status === "postponed") return check.status;
  if (waiting) return "waiting";
  const result = skusacResultOf(run, version, title);
  if (result?.outcome === "human" && result.for_cockpit)
    return result.cockpit_fix?.released ? "cockpit_fixed" : "for_cockpit";
  if (result?.outcome === "human" || result?.outcome === "unfinished") return result.outcome;
  return "open";
}

/**
 * DEV-1395 — what an opened card for a new version of NEX Studio Visual says of its fix: the version that brings it
 * (the label its ticket carries) and whether it runs already. 02.01.2027 the Director: „…taktiež zmeniť kartu, keď
 * nová verzia bude vydaná.“
 */
export function cockpitFixSaid(result: Pick<SkusacResult, "cockpit_fix">): string {
  const fix = result.cockpit_fix;
  if (fix?.released) return `Opravené v NEX Studio Visual ${fix.version} — spusti Testera znova, kartu už vyskúša.`;
  if (fix) return `Oprava vyjde v NEX Studio Visual ${fix.version}.`;
  return "Verzia NEX Studio Visual s opravou ešte nie je určená.";
}

/** „Vyskúšané 5 · Nefunguje 1 · Čaká 12“ — the states the cards are in, in the order of CARD_LABELS, none left out (the
 *  page gives it the cards to try in UAT only — not the grey ones tried at the deployment to PROD, DEV-1124). */
export function stateCounts(states: CardState[]): string {
  return (Object.keys(CARD_LABELS) as CardState[])
    .map((s) => [s, states.filter((x) => x === s).length] as const)
    .filter(([, n]) => n > 0)
    .map(([s, n]) => `${CARD_LABELS[s]} ${n}`)
    .join(" · ");
}
