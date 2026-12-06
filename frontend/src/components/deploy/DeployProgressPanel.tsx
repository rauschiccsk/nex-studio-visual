import { Check, Circle, Loader2 } from "lucide-react";

import type { DeployProgress, DeployStep } from "@/services/api/deploy";
import { formatTime } from "@/utils/format";

import { fmtDuration } from "./duration";

/**
 * DEV-644 — a running deploy as a bar and a list of its steps.
 *
 * 06.12.2026, the PROD page of Orthodox Hermenia: one sentence for 45 minutes, until the cockpit's limit stopped the
 * build. The Director: „Nasadenie aplikácie na UAT alebo PROD trvá dosť dlho, a za ten čas veľa z toho neukazuje
 * obrazovka. Určite môžeme nejako odhadnúť objem práce a zobraziť prehľadne s indikátorom?“
 *
 * The estimate is the usual time of each step from the deploys before (the server's, `deploy_estimate.py`); without
 * that history the steps come without a number — never a made-up one. The build counts images and steps as its output
 * comes, so the bar moves in the longest step too. When the limit draws near or a step runs clearly longer than
 * usual, the panel says when the cockpit stops the deploy.
 */

/** When the cockpit's limit is this close, the panel says it even for a step without history. */
const STOP_SAID_WITHIN_S = 600;

function stepTime(step: DeployStep): string | null {
  if (step.stav === "hotovy") return step.trva_sekund === null ? null : fmtDuration(step.trva_sekund);
  if (step.stav === "bezi") {
    const now = fmtDuration(step.trva_sekund ?? 0);
    return step.obvykle_sekund === null ? now : `${now} z obvyklých ${fmtDuration(step.obvykle_sekund)}`;
  }
  return step.obvykle_sekund === null ? null : `obvykle ${fmtDuration(step.obvykle_sekund)}`;
}

const STATE_LABEL: Record<DeployStep["stav"], string> = { hotovy: "hotové", bezi: "beží", caka: "čaká" };

/** The step's state as an icon a screen reader names (a hidden text would be clipped on the screen). */
function StepIcon({ state }: { state: DeployStep["stav"] }) {
  const named = { role: "img", "aria-label": STATE_LABEL[state] } as const;
  if (state === "hotovy") return <Check {...named} className="h-3 w-3 shrink-0 text-[var(--color-status-success)]" />;
  if (state === "bezi") return <Loader2 {...named} className="h-3 w-3 shrink-0 animate-spin text-[var(--color-accent-primary)]" />;
  return <Circle {...named} className="h-3 w-3 shrink-0 text-[var(--color-text-muted)]" />;
}

export function DeployProgressPanel({ progress }: { progress: DeployProgress }) {
  const elapsed = progress.trva_sekund;
  const remaining = progress.zostava_sekund ?? null;
  const total = remaining === null ? null : elapsed + remaining;
  const percent = total ? Math.min(100, Math.round((elapsed / total) * 100)) : null;
  const steps = progress.kroky ?? [];
  const running = steps.find((s) => s.stav === "bezi");
  const build = progress.stavba ?? null;
  const stopsIn = progress.zastavi_za_sekund ?? null;
  const sayStop = stopsIn !== null && (progress.dlhsie_ako_zvycajne || stopsIn <= STOP_SAID_WITHIN_S);
  const stopsAt = stopsIn === null ? null : formatTime(new Date(Date.now() + stopsIn * 1000));

  const headline =
    total === null
      ? `Nasadenie beží · ${fmtDuration(elapsed)}`
      : `Nasadenie beží · asi ${fmtDuration(elapsed)} z ${fmtDuration(total)} — zostáva asi ${fmtDuration(remaining ?? 0)}`;
  const basis =
    progress.odhad_z === "projekt"
      ? "Odhad z predošlých nasadení tejto aplikácie na tento stroj."
      : progress.odhad_z === "stroj"
        ? "Odhad z nasadení iných aplikácií na tento stroj — táto tu ešte zapísané nasadenie nemá."
        : "Odhad príde s prvým zapísaným nasadením na tento stroj.";

  return (
    <div role="status" aria-label="Priebeh nasadenia" className="mt-1 max-w-md text-[11px]">
      <div className="font-medium text-primary-600 dark:text-primary-400">{headline}</div>
      <div
        role="progressbar"
        aria-label="Priebeh nasadenia"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent ?? undefined}
        aria-valuetext={percent === null ? "bez odhadu" : `${percent} %`}
        className="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-[var(--color-surface-active)]"
      >
        <div
          className={`h-full rounded-full bg-primary-500 transition-[width] duration-700 ${percent === null ? "w-1/3 animate-pulse" : ""}`}
          style={percent === null ? undefined : { width: `${percent}%` }}
        />
      </div>
      <div className="mt-0.5 text-[var(--color-text-muted)]">{basis}</div>
      {steps.length === 0 && progress.krok && (
        <div className="mt-1 text-[var(--color-text-primary)]">{progress.krok}</div>
      )}
      {steps.length > 0 && (
        <ol className="mt-1 space-y-0.5">
          {steps.map((step) => {
            const time = stepTime(step);
            return (
              <li
                key={step.kluc}
                className={`flex items-start gap-1.5 ${step.stav === "caka" ? "text-[var(--color-text-muted)]" : "text-[var(--color-text-secondary)]"}`}
              >
                <span className="mt-0.5">
                  <StepIcon state={step.stav} />
                </span>
                <span className={step.stav === "bezi" ? "font-medium text-[var(--color-text-primary)]" : undefined}>
                  {step.text}
                  {time && <span className="text-[var(--color-text-muted)]"> · {time}</span>}
                  {step.stav === "bezi" && step.kluc === "stavba" && build && build.obrazov > 0 && (
                    <span className="block text-[var(--color-text-muted)]">
                      obraz {build.obrazov_hotovych} z {build.obrazov}
                      {build.krokov > 0 && ` · krok ${build.krokov_hotovych} z ${build.krokov}`}
                    </span>
                  )}
                </span>
              </li>
            );
          })}
        </ol>
      )}
      {sayStop && (
        <div className="mt-1 text-[var(--color-state-warning-fg)]">
          {progress.dlhsie_ako_zvycajne && running?.obvykle_sekund != null
            ? `Tento krok trvá dlhšie ako zvyčajne (obvykle ${fmtDuration(running.obvykle_sekund)}). `
            : ""}
          Ak nasadenie neskončí do {stopsAt}, NEX Studio Visual ho zastaví.
        </div>
      )}
    </div>
  );
}
