// DEV-714 — the question an agent (Poradca, Projektant) put to Dedo, in the conversation for the Manažér to see, and
// Dedo's answer with the measurement it stands on. The agent gets the answer at the start of its next turn.
// 10.12.2026 the Director: „…ako projektant by mohol opýtať niečo do teba priamo a nie takýmto spôsobom.“
import { SETTINGS } from "@/config/settings";
import type { PoradcaMessage } from "@/types/poradca";
import { sinceWords } from "@/utils/elapsed";

interface Props {
  message: PoradcaMessage;
  /** Who asked — „Projektant“, „Poradca“. */
  agentName: string;
  now?: number;
}

export default function DedoQuestionCard({ message, agentName, now = Date.now() }: Props) {
  const asked = message.dedo_question;
  const question = asked?.question ?? message.content;
  const answered = asked?.answer != null;
  const waitedHours = (now - Date.parse(message.created_at)) / 3_600_000;
  const overdue = !answered && waitedHours >= SETTINGS.DEDO_QUESTION_OVERDUE_HOURS;
  return (
    <section
      aria-label="Otázka pre Deda"
      data-dedo-question={answered ? "answered" : overdue ? "overdue" : "waiting"}
      className="max-w-[90%] space-y-2 rounded-lg border border-dashed border-[var(--color-border-strong)] bg-[var(--color-surface)] px-3 py-2 text-sm"
    >
      <p className="text-[11px] font-semibold uppercase tracking-wide text-[var(--color-text-muted)]">
        {agentName} sa pýta Deda
      </p>
      <p className="whitespace-pre-wrap text-[var(--color-text-primary)]">{question}</p>
      {answered ? (
        <div className="space-y-1 border-t border-[var(--color-border-default)] pt-2">
          <p className="text-[11px] font-semibold text-[var(--color-text-secondary)]">
            Odpoveď Deda · {sinceWords(asked!.answered_at, now)}
          </p>
          <p className="whitespace-pre-wrap text-[var(--color-text-primary)]">{asked!.answer}</p>
          <details className="text-xs text-[var(--color-text-muted)]">
            <summary className="cursor-pointer">Ako to Dedo overil</summary>
            <pre className="mt-1 whitespace-pre-wrap break-words font-mono text-[11px]">{asked!.measured}</pre>
          </details>
          <p className="text-[11px] text-[var(--color-text-muted)]">
            {agentName} odpoveď dostane na začiatku svojho ďalšieho ťahu — nič nekopíruj.
          </p>
        </div>
      ) : overdue ? (
        <p className="rounded bg-[var(--color-state-warning-bg)] px-2 py-1 text-xs text-[var(--color-state-warning-fg)]">
          Dedo neodpovedá už {Math.floor(waitedHours)} h. Rozhodni, či na odpoveď počkáš, alebo pokračuješ bez nej.
        </p>
      ) : (
        <p className="text-xs text-[var(--color-text-muted)]">Čaká na odpoveď Deda · {sinceWords(message.created_at, now)}</p>
      )}
    </section>
  );
}
