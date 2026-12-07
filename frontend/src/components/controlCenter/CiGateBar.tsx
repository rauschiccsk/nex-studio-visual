// CiGateBar — DEV-261: after Programovanie the step to Verifikácia waits for the CI of the commit the cockpit pushed
// after the last task. 30.10.2026 NEX Knowledge 0.2.0 offered „Prejsť na overenie" while its CI still ran; the
// Director: „CI ešte stále beží ale kokpit už ponúka prejsť na overenie."
//
// DEV-308: after Verifikácia the sign-off waits for the CI of the last commit the same way (DEV-201).
//
// Honest-by-construction: the backend says what holds the step (`board.ci_gate`) and the bar invents nothing.
//   • pending → the held step („Prejsť na overenie", after Verifikácia „Schváliť na Hotovo") stands greyed out with the
//               reason; the cockpit offers it by itself once CI is green.
//   • red     → the step is not offered; „Vrátiť agentovi na opravu" (opravit_podla_ci) sends the fix back with what
//               failed — shown only while the backend offers that action.
//
// DEV-663: while the checks run this bar is the ONE place that says the wait — the strip above names the state only.
// Its sentence says what comes when they pass and what when they fail; under it the runs it waits for, with
// „Pozrieť beh“ (the row „Zostavenie“ above is hidden meanwhile). No title row of its own: it would repeat the strip.

import { useState } from "react";
import { Hourglass, RotateCw, XCircle } from "lucide-react";

import { postPipelineActionApi, type CiStatus, type PipelineBoard } from "@/services/api/pipeline";
import { humanizeApiError, type HumanError } from "@/services/apiError";
import ErrorNote from "@/components/common/ErrorNote";
import { actionLabel } from "./actionLabel";

interface Props {
  board: PipelineBoard | null;
  versionId: string;
  /** Replace the live board with the fresh one the action returns (setBoard from usePipelineWs). */
  onBoard: (board: PipelineBoard) => void;
  /** DEV-663: the build's checks (useBuildStatus) — which runs the wait is for, and the link to them. */
  ci?: CiStatus | null;
}

export default function CiGateBar({ board, versionId, onBoard, ci }: Props) {
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<HumanError | null>(null);

  const gate = board?.ci_gate;
  if (!gate) return null;
  const red = gate.state === "red";
  const fixOffered = red && !!board?.available_actions?.includes("opravit_podla_ci");

  async function sendBack() {
    setError(null);
    setSubmitting(true);
    try {
      const nextBoard = await postPipelineActionApi(versionId, { action: "opravit_podla_ci" });
      onBoard(nextBoard);
    } catch (err: unknown) {
      setError(humanizeApiError(err, "Vrátenie na opravu zlyhalo"));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="border-t border-[var(--color-border-default)] bg-[var(--color-surface)]">
      {red && (
        <div className="flex items-center gap-2 border-l-4 border-l-[var(--color-status-error)] bg-[var(--color-state-error-bg)] px-4 py-2.5 text-sm font-semibold text-[var(--color-state-error-fg)]">
          <XCircle className="h-4 w-4 flex-shrink-0" aria-hidden="true" />
          <span>Kontroly na GitHube zlyhali</span>
        </div>
      )}

      <div className="flex flex-col gap-2 px-4 py-3">
        <div className="flex items-center justify-between gap-3">
          <div className="min-w-0">
            <p className="text-xs text-[var(--color-text-muted)]">{gate.message}</p>
            {!red && ci?.detail && (
              <p
                className="mt-1 flex min-w-0 items-center gap-1.5 text-[11px] text-[var(--color-text-muted)]"
                data-testid="ci-gate-runs"
              >
                <Hourglass className="h-3.5 w-3.5 flex-shrink-0" aria-hidden="true" />
                <span className="min-w-0 truncate" title={ci.detail}>
                  {ci.detail}
                </span>
                {ci.url && (
                  <a
                    href={ci.url}
                    target="_blank"
                    rel="noreferrer"
                    className="flex-shrink-0 text-[var(--color-text-secondary)] underline hover:text-[var(--color-text-primary)]"
                  >
                    Pozrieť beh
                  </a>
                )}
              </p>
            )}
          </div>
          {red ? (
            fixOffered && (
              <button
                type="button"
                onClick={sendBack}
                disabled={submitting}
                className="flex shrink-0 items-center gap-1.5 rounded-lg bg-primary-600 px-4 py-1.5 text-xs font-medium text-white transition-colors hover:bg-primary-500 disabled:cursor-not-allowed disabled:opacity-50"
              >
                <RotateCw className={`h-3.5 w-3.5 ${submitting ? "animate-spin" : ""}`} aria-hidden="true" />
                {submitting ? "Vraciam…" : actionLabel(board, "opravit_podla_ci")}
              </button>
            )
          ) : (
            <button
              type="button"
              disabled
              title={gate.message}
              className="flex shrink-0 cursor-not-allowed items-center gap-1.5 rounded-lg bg-primary-600 px-4 py-1.5 text-xs font-medium text-white opacity-50"
            >
              {actionLabel(board, "schvalit")}
            </button>
          )}
        </div>
        <ErrorNote error={error} />
      </div>
    </div>
  );
}
