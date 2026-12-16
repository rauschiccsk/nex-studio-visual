// DEV-714 — the question an agent (Poradca, Projektant) put to Dedo, in the conversation for the Manažér to see, and
// Dedo's answer with the measurement it stands on. The agent gets the answer at the start of its next turn.
// 10.12.2026 the Director: „…ako projektant by mohol opýtať niečo do teba priamo a nie takýmto spôsobom.“
// DEV-766: the agent's next turn starts only with the Manažér — until the agent has the answer, the card offers
// „Pokračovať s odpoveďou Deda“ (the cockpit accepts it by the same rule). The Director 15.12.2026: „…tvoj odpoveď tam
// je ale nemám žiadne tlačidlo ako pokračovať.“
import { useState } from "react";
import { Loader2, Play } from "lucide-react";

import ErrorNote from "@/components/common/ErrorNote";
import { humanizeApiError, type HumanError } from "@/services/apiError";
import { SETTINGS } from "@/config/settings";
import type { PoradcaMessage } from "@/types/poradca";
import { sinceWords } from "@/utils/elapsed";

interface Props {
  message: PoradcaMessage;
  /** Who asked — „Projektant“, „Poradca“. */
  agentName: string;
  now?: number;
  /** The agent is answering in this conversation — the answer then opens its next turn by itself. */
  running?: boolean;
  /** DEV-766 — starts the agent's turn with Dedo's answer; offered while the agent has not had it. */
  onContinue?: () => Promise<unknown>;
}

export default function DedoQuestionCard({ message, agentName, now = Date.now(), running = false, onContinue }: Props) {
  const asked = message.dedo_question;
  const question = asked?.question ?? message.content;
  const answered = asked?.answer != null;
  const delivered = asked?.delivered_at != null;
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<HumanError | null>(null);

  async function goOn() {
    if (!onContinue) return;
    setSending(true);
    setError(null);
    try {
      await onContinue();
    } catch (e: unknown) {
      setError(humanizeApiError(e, "Pokračovať s odpoveďou Deda sa nepodarilo"));
    } finally {
      setSending(false);
    }
  }
  const waitedHours = (now - Date.parse(message.created_at)) / 3_600_000;
  // DEV-767 — whether Dedo has the question: his bell brings it the moment it is asked, while he listens.
  const dedoHasIt = asked?.seen_by_dedo_at ? (
    <p className="text-[11px] text-[var(--color-text-muted)]">
      Dedo otázku dostal {sinceWords(asked.seen_by_dedo_at, now)} — odpoveď sa tu objaví sama.
    </p>
  ) : asked?.dedo_listening ? (
    <p className="text-[11px] text-[var(--color-text-muted)]">Otázka práve ide Dedovi.</p>
  ) : (
    <p className="text-[11px] text-[var(--color-text-muted)]">
      Dedo teraz nepočúva — otázku uvidí, len čo sa pripojí (ak nebeží, pri najbližšom spustení).
    </p>
  );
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
          {delivered ? (
            <p className="text-[11px] text-[var(--color-text-muted)]">{agentName} odpoveď dostal.</p>
          ) : onContinue && !running ? (
            <div className="space-y-1">
              <button
                type="button"
                disabled={sending}
                onClick={() => void goOn()}
                className="flex w-fit items-center gap-1.5 rounded-lg bg-primary-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-primary-500 disabled:cursor-not-allowed disabled:opacity-40"
              >
                {sending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />} Pokračovať s
                odpoveďou Deda
              </button>
              <p className="text-[11px] text-[var(--color-text-muted)]">
                Alebo mu napíš do poľa nižšie — odpoveď Deda dostane spolu s tvojou správou.
              </p>
              <ErrorNote error={error} />
            </div>
          ) : (
            <p className="text-[11px] text-[var(--color-text-muted)]">
              {agentName} odpoveď dostane na začiatku svojho ďalšieho ťahu — nič nekopíruj.
            </p>
          )}
        </div>
      ) : overdue ? (
        <div className="space-y-1">
          <p className="rounded bg-[var(--color-state-warning-bg)] px-2 py-1 text-xs text-[var(--color-state-warning-fg)]">
            Dedo neodpovedá už {Math.floor(waitedHours)} h. Rozhodni, či na odpoveď počkáš, alebo pokračuješ bez nej.
          </p>
          {dedoHasIt}
        </div>
      ) : (
        <div className="space-y-1">
          <p className="text-xs text-[var(--color-text-muted)]">
            Čaká na odpoveď Deda · {sinceWords(message.created_at, now)}
          </p>
          {dedoHasIt}
        </div>
      )}
    </section>
  );
}
