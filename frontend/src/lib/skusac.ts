// DEV-980 — what the UAT page says about a run of Tester UAT: one rule for the panel and its tests.
import type { SkusacResult, SkusacRun } from "@/types/deploy";
import { formatDateTime, formatTime } from "@/utils/format";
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
        ? `Čaká v rade — naraz ${atOnce(run.runs_at_once)} Testera (Nastavenia → „Tester UAT — behy naraz“).`
        : "Čaká v rade — naraz beží len toľko behov, koľko NEX Studio Visual dovolí.";
    case "running": {
      if (!run.current) {
        // DEV-1088 — between the cards it waits for the card it put off.
        const next = run.come_backs?.[0];
        if (next) {
          const number = numberOf?.(next.card);
          // DEV-1094 — a card put off again says which time.
          const again = next.times > 1 ? ` (odložená ${next.times}. raz)` : "";
          return `Čaká do ${formatTime(next.at)} — potom dokončí odloženú kartu ${number ? `${number}. ` : ""}„${next.card}“${again}.`;
        }
        return `Pripravuje sa — ${countWords(run.cards.length, "karta", "karty", "kariet")} na skúšku.`;
      }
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

/** DEV-1037 — a line of the live activity panel: a card begins (text), or a step of Tester on it (tool). */
export interface SkusacActivity {
  kind: "text" | "tool";
  line: string;
}

/**
 * DEV-1037 — the run's latest steps as the live activity panel shows them: each step in the words the backend gives it
 * (never the browser command), and before the steps of a card, which card it is — its number as the UAT page shows it.
 */
export function activityOf(run: SkusacRun, numberOf?: (title: string) => number | undefined): SkusacActivity[] {
  const lines: SkusacActivity[] = [];
  let card: string | null = null;
  for (const step of run.steps) {
    if (step.card !== card) {
      card = step.card;
      const number = numberOf?.(card);
      lines.push({ kind: "text", line: number ? `Karta ${number}. „${card}“` : `Karta „${card}“` });
    }
    lines.push({ kind: "tool", line: step.target });
  }
  return lines;
}
