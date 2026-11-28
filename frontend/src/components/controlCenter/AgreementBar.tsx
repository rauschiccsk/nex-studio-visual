// DEV-540 — the agreement of the Staviteľ and Poradca in Riadiace centrum. Director 28.11.2026: „Ak vzniknú otázky
// Staviteľa zadá ich priamo Poradcovi … Ak po 5 pokusov Staviteľ a Poradca nevedeli odstrániť problém až potom kokpit
// sa obráti na mňa“ — „v riadiacom centre by som chcel vidieť obsah ich rozhovoru“.
//
// Their conversation is the thread above (Poradca's answers are build messages of their own). This bar says where the
// round stands — Poradca answering, round r of N — and, when the decision is the Manažér's (only he may decide it,
// no agreement within the rounds, Poradca could not answer), why. The cards one by one (DecisionCardsBar) are drawn
// from here, never beside it: while Poradca assesses them they wait; the ones left to the Manažér carry Poradca's
// proposal beside the Staviteľ's.
import { useCallback, useEffect, useMemo, useState } from "react";
import { Loader2 } from "lucide-react";

import DecisionCardsBar from "@/components/controlCenter/DecisionCardsBar";
import { getAgreementApi, type Agreement } from "@/services/api/agreement";
import type { PipelineBoard } from "@/services/api/pipeline";

/** How often the bar asks again while Poradca answers. */
const AGREEMENT_POLL_MS = 3000;

/** What Poradca answers, as the sentence names it. */
const WHAT: Record<Agreement["kind"], string> = {
  cards: "karty rozhodnutí",
  question: "otázku Staviteľa",
  spec: "Špecifikáciu",
  plan: "Návrh",
};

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

/** Whether the build stands where the agreement may be at work — the cards, a question, the Špecifikácia, the plan. */
function standsWhereItWorks(board: PipelineBoard | null): boolean {
  const actions = board?.available_actions ?? [];
  const state = board?.state;
  return (
    actions.includes("decide") ||
    (state?.status === "blocked" && state.block_reason === "agent_question") ||
    actions.includes("approve_spec") ||
    (state?.current_stage === "navrh" && actions.includes("schvalit"))
  );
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
            je vyššie.
          </span>
        </div>
      )}
      {agreement && DECIDES.has(agreement.outcome) && agreement.reason && (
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
