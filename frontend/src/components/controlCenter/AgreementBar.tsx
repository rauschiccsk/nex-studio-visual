// DEV-540 — the agreement of the Staviteľ and Poradca in Riadiace centrum. Director 28.11.2026: „Ak vzniknú otázky
// Staviteľa zadá ich priamo Poradcovi … Ak po 5 pokusov Staviteľ a Poradca nevedeli odstrániť problém až potom kokpit
// sa obráti na mňa“ — „v riadiacom centre by som chcel vidieť obsah ich rozhovoru“.
//
// Their conversation is the thread above (Poradca's answers are build messages of their own). This bar says where the
// round stands — Poradca answering, round r of N — and, when the decision is the Manažér's (only he may decide it,
// no agreement within the rounds, Poradca could not answer), why. The cards one by one (DecisionCardsBar) are drawn
// from here, never beside it: while Poradca assesses them they wait; the ones left to the Manažér carry Poradca's
// proposal beside the Staviteľ's.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Loader2, Undo2 } from "lucide-react";

import ErrorNote from "@/components/common/ErrorNote";
import DecisionCardsBar from "@/components/controlCenter/DecisionCardsBar";
import { getAgreementApi, type Agreement } from "@/services/api/agreement";
import { getPipelineBoardApi, postPipelineActionApi, type PipelineBoard } from "@/services/api/pipeline";
import { humanizeApiError, type HumanError } from "@/services/apiError";

/** How often the bar asks again while Poradca answers. */
const AGREEMENT_POLL_MS = 3000;

/** What Poradca answers, as the sentence names it. */
const WHAT: Record<Agreement["kind"], string> = {
  cards: "karty rozhodnutí",
  question: "otázku Staviteľa",
  spec: "Špecifikáciu",
  plan: "Návrh",
  // DEV-831 — the type asks for every kind; the bar does not stand at a change of the database (the state's sentence
  // says it), the words are the server's ASSESSED.
  schema: "zmenu štruktúry databázy",
};

/** DEV-557 — the Špecifikácia or the plan, as the next step names it. */
const PHASE_WORK: Partial<Record<Agreement["kind"], string>> = { spec: "Špecifikáciu", plan: "Návrh" };

/** DEV-557 — the next step of a Špecifikácia or a plan left to the Manažér: Poradca's advice in a sentence, his own
 *  words, and — when he does not recommend it — sending it back with his points in one click. Director 30.11.2026:
 *  „ešte stále nie je mi jasné, aký je ďaľší krok.“ */
function NextStep({
  agreement,
  board,
  versionId,
  onBoard,
}: {
  agreement: Agreement;
  board: PipelineBoard | null;
  versionId: string;
  onBoard: (board: PipelineBoard) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<HumanError | null>(null);
  const work = PHASE_WORK[agreement.kind] ?? "výstup fázy";
  const back = agreement.advice === "return" && !!agreement.return_brief;
  const canReturn = back && !!board?.available_actions?.includes("uprav");

  async function sendBack() {
    setBusy(true);
    setError(null);
    try {
      onBoard(await postPipelineActionApi(versionId, { action: "uprav", payload: { comment: agreement.return_brief } }));
    } catch (e: unknown) {
      setError(humanizeApiError(e, "Vrátenie Staviteľovi zlyhalo"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section
      aria-label="Ďalší krok"
      className="border-t border-l-4 border-[var(--color-border-default)] border-l-[var(--color-decision-solid)] bg-[var(--color-decision-solid)]/10 px-4 py-2.5 text-sm"
    >
      <p className="font-semibold text-[var(--color-decision)]">Ďalší krok je tvoj</p>
      <p className="mt-0.5 text-[var(--color-text-primary)]">
        {back
          ? `Poradca odporúča ${work} zatiaľ neschvaľovať a vrátiť ho Staviteľovi na doplnenie.`
          : `Poradca so schválením súhlasí — ak súhlasíš aj ty, schváľ ${work} tlačidlom nižšie.`}
      </p>
      {agreement.advice_words && (
        <p className="mt-1 text-xs italic text-[var(--color-text-secondary)]">Poradca: „{agreement.advice_words}“</p>
      )}
      {agreement.reason && (
        <p className="mt-1 text-xs text-[var(--color-text-muted)]">Prečo rozhoduješ ty: {agreement.reason}</p>
      )}
      {canReturn && (
        <button
          type="button"
          disabled={busy}
          onClick={() => void sendBack()}
          className="mt-2 inline-flex items-center gap-1.5 rounded-lg bg-[var(--color-decision-solid)] px-4 py-1.5 text-xs font-semibold text-white hover:bg-[var(--color-decision-solid-hover)] disabled:opacity-50 pointer-coarse:min-h-11"
        >
          <Undo2 className="h-3.5 w-3.5" aria-hidden="true" />
          {busy ? "Vraciam…" : "Vrátiť Staviteľovi s bodmi Poradcu"}
        </button>
      )}
      <ErrorNote error={error} />
    </section>
  );
}

const DECIDES = new Set<Agreement["outcome"]>([
  "manazer",
  "escalated",
  "failed",
]);

interface Props {
  board: PipelineBoard | null;
  versionId: string;
  onBoard: (board: PipelineBoard) => void;
}

/** Whether the build stands where the agreement may be at work — the cards, a question, the Špecifikácia, the plan.
 *  DEV-640: read from the state, not from the offered actions — while Poradca assesses, the board offers none. */
function standsWhereItWorks(board: PipelineBoard | null): boolean {
  const state = board?.state;
  if (!state) return false;
  if (state.status === "blocked") {
    return state.block_reason === "decision_needed" || state.block_reason === "agent_question";
  }
  return state.status === "awaiting_manazer" && (state.current_stage === "priprava" || state.current_stage === "navrh");
}

export default function AgreementBar({ board, versionId, onBoard }: Props) {
  const deciding = !!board?.available_actions?.includes("decide");
  const here = standsWhereItWorks(board);
  // `undefined` — not read yet: no card flashes up before the bar knows whether Poradca is assessing them.
  const [agreement, setAgreement] = useState<Agreement | null | undefined>(
    undefined,
  );
  const seen = board?.recent_messages?.length ?? 0;

  const load = useCallback(async () => {
    try {
      setAgreement(await getAgreementApi(versionId));
    } catch {
      setAgreement(null); // the agreement is a help; without it the Manažér decides as before
    }
  }, [versionId]);

  useEffect(() => {
    if (!here) {
      setAgreement(undefined);
      return;
    }
    void load();
  }, [here, load, seen]);

  useEffect(() => {
    if (!here || agreement?.outcome !== "asking") return;
    const timer = window.setInterval(() => void load(), AGREEMENT_POLL_MS);
    return () => window.clearInterval(timer);
  }, [here, agreement?.outcome, load]);

  // DEV-640: while Poradca assesses, the board offers nothing; the round ended — the buttons come with his answer, not
  // with the board's next reconcile (Poradca leaving the step to the Manažér changes no state the socket would carry).
  const wasAsking = useRef(false);
  useEffect(() => {
    const asking = agreement?.outcome === "asking";
    if (wasAsking.current && !asking && agreement !== undefined) {
      void getPipelineBoardApi(versionId)
        .then(onBoard)
        .catch(() => undefined); // the board's own reconcile brings them a moment later
    }
    wasAsking.current = asking;
  }, [agreement, versionId, onBoard]);

  const proposals = useMemo(
    () =>
      Object.fromEntries((agreement?.proposals ?? []).map((p) => [p.key, p])),
    [agreement?.proposals],
  );

  if (!here || agreement === undefined) return null;
  const asking = agreement?.outcome === "asking";

  return (
    <>
      {asking && agreement && (
        <div
          role="status"
          className="flex items-center gap-2 border-t border-[var(--color-border-default)] bg-[var(--color-state-info-bg)] px-4 py-2 text-xs text-[var(--color-text-secondary)]"
        >
          <Loader2
            className="h-3.5 w-3.5 animate-spin text-[var(--color-state-info-fg)]"
            aria-hidden="true"
          />
          <span>
            Poradca posudzuje {WHAT[agreement.kind]} — kolo {agreement.round} z{" "}
            {agreement.rounds}. Staviteľ a Poradca sa dohodnú sami; ich rozhovor
            je vyššie. Kým Poradca neodpovie, nič sa neschvaľuje ani neposiela
            ďalej — tlačidlá prídu s jeho odpoveďou.
          </span>
        </div>
      )}
      {agreement && DECIDES.has(agreement.outcome) && agreement.advice && (
        <NextStep agreement={agreement} board={board} versionId={versionId} onBoard={onBoard} />
      )}
      {/* DEV-680 — the cards the Manažér decides say it on each card; the sentence stays in the conversation once. */}
      {agreement && DECIDES.has(agreement.outcome) && !agreement.advice && agreement.reason &&
        !(agreement.kind === "cards" && agreement.outcome === "manazer") && (
        <div
          role="note"
          className="border-t border-[var(--color-border-default)] bg-[var(--color-state-warning-bg)] px-4 py-2 text-xs text-[var(--color-state-warning-fg)]"
        >
          {agreement.reason}
        </div>
      )}
      {deciding && !asking && (
        <DecisionCardsBar
          board={board}
          versionId={versionId}
          onBoard={onBoard}
          proposals={proposals}
        />
      )}
    </>
  );
}
