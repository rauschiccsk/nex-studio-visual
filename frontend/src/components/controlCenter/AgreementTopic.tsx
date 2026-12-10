// DEV-553, DEV-554 — a topic of the agreement of the Staviteľ and Poradca, right in the conversation of Riadiace centrum,
// growing as it happens: the Staviteľ yellow, Poradca blue, how it ended green, red or purple — each step in a sentence
// or two for the Manažér, its technical text folded under „Podrobnosti“.
// Director 29.11.2026: „Chcel by som aby ten dialóg bol zobrazený v hlavnom okne a priebežne. Aby nebolo potrebné
// niekde klikať inde. Intuitívnosť je práve v tom, že na prvý pohľad vidím čo sa stalo, čo sa deje. … Text má byť
// výstižný ludsky.“
import type { AgreementTopic } from "@/services/api/agreement";
import { countWords } from "@/lib/slovakCount";

type Status = AgreementTopic["status"];
type Tone = "stavitel" | "poradca" | "agreed" | "disagreed" | "manazer" | "cockpit";

/** The cockpit's palette — warning (yellow), info (blue), success (green), error (red), and the purple of the Overview. */
const TONE: Record<Tone, string> = {
  // DEV-684: the two speakers by a colour of their own, not of a state — in „Ostré“ a solid warning band read as a warning.
  stavitel: "border-[var(--color-category-1-solid)]/40 bg-[var(--color-category-1-solid)]/10",
  // DEV-685 — Poradca is blue in every theme (category 6): the Director, 08.12.2026: „Poradca z modrej farby sa stal
  // zelený prosím dať tam modrú farbu.“ (category 5, cyan, read green beside „Dohodli sa“).
  poradca: "border-[var(--color-category-6-solid)]/40 bg-[var(--color-category-6-solid)]/10",
  agreed: "border-[var(--color-state-success-fg)]/30 bg-[var(--color-state-success-bg)]",
  disagreed: "border-[var(--color-state-error-fg)]/30 bg-[var(--color-state-error-bg)]",
  manazer: "border-[var(--color-decision-solid)]/30 bg-[var(--color-decision-solid)]/10 text-[var(--color-decision)]",
  cockpit: "border-[var(--color-state-error-fg)]/30 bg-[var(--color-state-error-bg)]",
};
/** The colour a topic ends in; a topic still on the way has no end yet. */
const END: Partial<Record<Status, Tone>> = {
  agreed: "agreed",
  disagreed: "disagreed",
  manazer: "manazer",
  cockpit: "cockpit",
};
const STATUS_WORDS: Record<Status, string> = {
  poradca: "Poradca odpovedá",
  stavitel: "Staviteľ zapracúva",
  agreed: "dohodnuté",
  manazer: "rozhoduje Manažér",
  disagreed: "nedohodli sa",
  cockpit: "chyba NEX Studio Visual — čaká na opravu",
};
/** Topics named by what they are; a question or the cards are said by the Staviteľ's own first step. */
const NAMED: Partial<Record<AgreementTopic["kind"], true>> = { spec: true, plan: true };

function roundsWord(n: number): string {
  return countWords(n, "kolo", "kolá", "kôl");
}

function Step({ tone, who, text, detail }: { tone: Tone; who: string; text: string; detail?: string }) {
  const more = (detail ?? "").trim();
  return (
    <div className={`rounded-md border px-2.5 py-1.5 text-sm ${TONE[tone]}`} data-tone={tone}>
      <p className="whitespace-pre-line break-words text-[var(--color-text-primary)]">
        <span className="font-semibold">{who}:</span> {text}
      </p>
      {more && more !== text.trim() && (
        <details className="mt-1 text-[11px] text-[var(--color-text-secondary)]">
          <summary className="cursor-pointer select-none hover:text-[var(--color-text-primary)] pointer-coarse:min-h-11">
            Podrobnosti
          </summary>
          <pre className="mt-1 max-h-48 overflow-auto whitespace-pre-wrap break-words rounded border border-[var(--color-border-default)] bg-[var(--color-canvas)] px-2 py-1.5 font-sans text-[11px] leading-relaxed text-[var(--color-text-secondary)]">
            {more}
          </pre>
        </details>
      )}
    </div>
  );
}

/** One topic of the agreement as the conversation shows it. */
export default function AgreementTopicView({ topic }: { topic: AgreementTopic }) {
  const end = END[topic.status];
  return (
    <section
      aria-label={`Dohoda Staviteľa a Poradcu — ${topic.title}`}
      className="w-full max-w-[85%] rounded-lg border border-[var(--color-border-default)] bg-[var(--color-surface)] px-3 py-2"
      data-testid="agreement-topic"
    >
      <div className="mb-1.5 flex flex-wrap items-center gap-x-1.5 text-[10px] uppercase tracking-wider text-[var(--color-text-muted)]">
        <span className="font-semibold text-[var(--color-text-secondary)]">
          Dohoda Staviteľa a Poradcu{NAMED[topic.kind] ? ` — ${topic.title}` : ""}
        </span>
        <span>
          · {roundsWord(topic.rounds.length)} · {STATUS_WORDS[topic.status]}
        </span>
      </div>
      <div className="space-y-1.5">
        {topic.rounds.map((turn) => (
          <div key={turn.round} className="space-y-1.5">
            <Step tone="stavitel" who="Staviteľ" text={turn.builder || "—"} detail={turn.builder_detail} />
            <Step
              tone="poradca"
              who="Poradca"
              text={turn.poradca || (turn.outcome === "asking" ? "premýšľa nad odpoveďou…" : "—")}
              detail={turn.poradca_detail}
            />
          </div>
        ))}
        {end && topic.result && (
          <p className={`rounded-md border px-2.5 py-1.5 text-sm font-medium ${TONE[end]}`} data-tone={end}>
            {topic.result}
          </p>
        )}
      </div>
    </section>
  );
}
