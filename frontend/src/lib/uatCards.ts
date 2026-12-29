// DEV-982 — where one card of the version's UAT test stands, as the UAT page shows it on the card before it is opened:
// what a person or Skúšač UAT recorded, what Skúšač is trying now or left for a person, or that it still waits.
// One rule for the page and its tests.
import type { SkusacResult, SkusacRun, UatProgress } from "@/types/deploy";
import { live } from "@/lib/skusac";

type Check = NonNullable<UatProgress["checks"]>[number];

export type CardState = "tested" | "broken" | "postponed" | "waiting" | "trying" | "human" | "unfinished" | "open";

export const CARD_LABELS: Record<CardState, string> = {
  tested: "Vyskúšané",
  broken: "Nefunguje",
  postponed: "Odložené",
  waiting: "Teraz sa nedá",
  trying: "Skúša Skúšač",
  human: "Pre človeka",
  unfinished: "Skúšač nedokončil",
  open: "Čaká",
};

export const CARD_TONES: Record<CardState, string> = {
  tested: "bg-[var(--color-state-success-bg)] text-[var(--color-state-success-fg)]",
  broken: "bg-[var(--color-state-error-bg)] text-[var(--color-state-error-fg)]",
  postponed: "bg-[var(--color-state-warning-bg)] text-[var(--color-state-warning-fg)]",
  waiting: "bg-[var(--color-state-warning-bg)] text-[var(--color-state-warning-fg)]",
  trying: "bg-[var(--color-state-info-bg)] text-[var(--color-state-info-fg)]",
  human: "bg-[var(--color-state-warning-bg)] text-[var(--color-state-warning-fg)]",
  unfinished: "bg-[var(--color-state-muted-bg)] text-[var(--color-state-muted-fg)]",
  open: "bg-[var(--color-state-muted-bg)] text-[var(--color-state-muted-fg)]",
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
  human: "border-l-[var(--color-state-warning-fg)] bg-[var(--color-state-warning-bg)]",
  unfinished: "border-l-[var(--color-state-muted-fg)] bg-[var(--color-state-muted-bg)]",
  open: "border-l-[var(--color-state-muted-fg)] bg-[var(--color-surface)]",
};

export const CARD_ICONS: Record<CardState, string> = {
  tested: "✅",
  broken: "❌",
  postponed: "⏸️",
  waiting: "⚠️",
  trying: "🔄",
  human: "👤",
  unfinished: "⏹️",
  open: "⏳",
};

/** What Skúšač UAT found for the card in its latest run of the version — only a run of that very version counts. */
export function skusacResultOf(run: SkusacRun | null, version: string, title: string): SkusacResult | undefined {
  return run?.version_number === version ? run.results.find((r) => r.item === title) : undefined;
}

/**
 * The card's state. A record (a person's or Skúšač's, here or at another customer for a change the same for all) is
 * what counts; the card Skúšač is trying right now says so; a card that waits for another app cannot be tried; what
 * Skúšač left without a record — for a person, or not finished — is said; everything else waits.
 */
export function cardState(
  check: Check | undefined,
  waiting: string | undefined,
  run: SkusacRun | null,
  version: string,
  title: string,
): CardState {
  if (check?.status === "tested" || check?.status === "broken" || check?.status === "postponed") return check.status;
  if (live(run) && run?.version_number === version && run.current === title) return "trying";
  if (waiting) return "waiting";
  const result = skusacResultOf(run, version, title);
  if (result?.outcome === "human" || result?.outcome === "unfinished") return result.outcome;
  return "open";
}

/** „Vyskúšané 5 · Nefunguje 1 · Čaká 12“ — the states the cards are in, in the order of CARD_LABELS, none left out. */
export function stateCounts(states: CardState[]): string {
  return (Object.keys(CARD_LABELS) as CardState[])
    .map((s) => [s, states.filter((x) => x === s).length] as const)
    .filter(([, n]) => n > 0)
    .map(([s, n]) => `${CARD_LABELS[s]} ${n}`)
    .join(" · ");
}
