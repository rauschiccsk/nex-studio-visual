// DEV-980 — what the UAT page says about a run of Tester UAT: one rule for the panel and its tests.
import type { SkusacResult, SkusacRun } from "@/types/deploy";
import { formatDateTime, formatTime } from "@/utils/format";
import { countWords } from "@/lib/slovakCount";

/** How often a running run is read again. */
export const SKUSAC_POLL_MS = 5000;

type OutcomeKind = SkusacResult["outcome"] | "for_cockpit";

const OUTCOME_LABELS: Record<OutcomeKind, string> = {
  tested: "Vyskúšané",
  broken: "Nefunguje",
  human: "Pre človeka",
  for_cockpit: "Na opravu v NEX Studio Visual",
  unfinished: "Nedokončené",
};

/** „Pre človeka“ → „pre človeka“ — a name inside the label (NEX Studio Visual) keeps its letters. */
const lowerFirst = (label: string) => label.charAt(0).toLowerCase() + label.slice(1);

/** DEV-1385 — a card Tester cannot try for a fault of NEX Studio Visual itself is not a card for a person. */
const kindOf = (result: SkusacResult): OutcomeKind =>
  result.outcome === "human" && result.for_cockpit ? "for_cockpit" : result.outcome;

/** DEV-1333 — a run paused for an update of NEX Studio Visual is live: it goes on by itself after the update. */
export const live = (run: SkusacRun | null) =>
  run !== null && (run.status === "queued" || run.status === "running" || run.status === "paused");

/** DEV-1333 — a run paused at a card's boundary for an update of NEX Studio Visual. */
const PAUSED_FOR_UPDATE =
  "Pozastavený — NEX Studio Visual sa aktualizuje; po aktualizácii pokračuje sám ďalšou kartou, hotové karty ostávajú.";

/** " 28.12.2026 22:05" — with its leading space, or nothing when the moment is unknown. */
function when(at: string | null | undefined): string {
  return at ? ` ${formatDateTime(at)}` : "";
}

/**
 * One sentence about where the run stands — what a Manažér reads first. *numberOf* gives a card's number as the UAT
 * page shows it (DEV-1039): the run skips the cards that cannot be tried now, so its own count is not the page's.
 */
export function runSummary(run: SkusacRun, numberOf?: (title: string) => number | undefined): string {
  // DEV-1385 — a card for a new version of NEX Studio Visual is counted apart from the cards for a person.
  const counts = (["tested", "broken", "human", "for_cockpit", "unfinished"] as const)
    .map((o) => [o, run.results.filter((r) => kindOf(r) === o).length] as const)
    .filter(([, n]) => n > 0)
    .map(([o, n]) => `${lowerFirst(OUTCOME_LABELS[o])} ${n}`)
    .join(" · ");
  switch (run.status) {
    case "queued":
      // DEV-1112 — its place in the queue of all runs and why it waits; a run the queue let in prepares its cards.
      return run.queue_place
        ? `V rade — ${run.queue_place}. — ${run.waits_for}.`
        : `Spúšťa sa — ${countWords(run.cards.length, "karta", "karty", "kariet")} na skúšku.`;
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
      // DEV-1385 — between the cards Tester gives its account the way into the app back: the server names what it does.
      if (!run.cards.includes(run.current)) return `${run.current} — potom Tester pokračuje v kartách.`;
      const at = Math.min(run.results.length + 1, run.cards.length);
      const number = numberOf?.(run.current);
      return number
        ? `Skúša kartu ${number}. „${run.current}“ — ${at}. z ${run.cards.length} v tomto behu.`
        : `Skúša kartu „${run.current}“ (${at} z ${run.cards.length}).`;
    }
    case "paused":
      return `${PAUSED_FOR_UPDATE}${counts ? ` Zatiaľ: ${counts}.` : ""}`;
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
