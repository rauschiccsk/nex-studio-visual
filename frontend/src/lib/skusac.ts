// DEV-980 — what the UAT page says about a run of Skúšač UAT: one rule for the panel and its tests.
import type { SkusacResult, SkusacRun } from "@/types/deploy";
import { formatDateTime } from "@/utils/format";
import { countNoun, countWords } from "@/lib/slovakCount";

/** How often a running run is read again. */
export const SKUSAC_POLL_MS = 5000;

const OUTCOME_LABELS: Record<SkusacResult["outcome"], string> = {
  tested: "Vyskúšané",
  broken: "Nefunguje",
  human: "Pre človeka",
  unfinished: "Nedokončené",
};

export const live = (run: SkusacRun | null) => run !== null && (run.status === "queued" || run.status === "running");

/** " 28.12.2026 22:05" — with its leading space, or nothing when the moment is unknown. */
function when(at: string | null | undefined): string {
  return at ? ` ${formatDateTime(at)}` : "";
}

/** DEV-999 — "bežia najviac 3 behy": how many runs go at once, the verb and the noun in their Slovak forms. */
function atOnce(n: number): string {
  return `${countNoun(n, "beží", "bežia", "beží")} najviac ${countWords(n, "beh", "behy", "behov")}`;
}

/**
 * One sentence about where the run stands — what a Manažér reads first. *numberOf* gives a card's number as the UAT
 * page shows it (DEV-1039): the run skips the cards that cannot be tried now, so its own count is not the page's.
 */
export function runSummary(run: SkusacRun, numberOf?: (title: string) => number | undefined): string {
  const counts = (["tested", "broken", "human", "unfinished"] as const)
    .map((o) => [o, run.results.filter((r) => r.outcome === o).length] as const)
    .filter(([, n]) => n > 0)
    .map(([o, n]) => `${OUTCOME_LABELS[o].toLowerCase()} ${n}`)
    .join(" · ");
  switch (run.status) {
    case "queued":
      return run.runs_at_once
        ? `Čaká v rade — naraz ${atOnce(run.runs_at_once)} Skúšača (Nastavenia → „Skúšač UAT — behy naraz“).`
        : "Čaká v rade — naraz beží len toľko behov, koľko NEX Studio Visual dovolí.";
    case "running": {
      if (!run.current) return `Pripravuje sa — ${run.cards.length} kariet na skúšku.`;
      const at = Math.min(run.results.length + 1, run.cards.length);
      const number = numberOf?.(run.current);
      return number
        ? `Skúša kartu ${number}. „${run.current}“ — ${at}. z ${run.cards.length} v tomto behu.`
        : `Skúša kartu „${run.current}“ (${at} z ${run.cards.length}).`;
    }
    case "done":
      return `Hotovo${when(run.finished_at)}: ${counts || "bez výsledkov"}.`;
    case "stopped":
      return `Zastavený${when(run.finished_at)} — výsledky kariet, ktoré stihol, ostávajú${counts ? `: ${counts}` : ""}.`;
    default:
      return `Nepodaril sa: ${run.error ?? "bez dôvodu"}`;
  }
}
