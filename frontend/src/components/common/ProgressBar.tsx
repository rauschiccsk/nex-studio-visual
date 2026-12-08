import type { ReactNode } from "react";

/**
 * The cockpit's one progress bar: a line above it — what is done on the left, the percentage on the right — and the
 * fill below, always green (CR-NS-028: the fill shows completed progress, and green = done). The task plan has it
 * since CR-NS-025; DEV-649 gives the same bar to a running deploy. The Director, 06.12.2026: „indikátor by som chcel mať
 * zelenou farbou a s percentami, podobne ako to máme v pláne úloh.“
 */
export interface ProgressBarProps {
  /** 0–100. */
  percent: number;
  /** What is done, said on the left above the bar. */
  label: ReactNode;
  /** Names the bar for a screen reader. */
  name: string;
  /** The fill's test id (the task plan's guards read it). */
  fillTestId?: string;
}

export function ProgressBar({ percent, label, name, fillTestId }: ProgressBarProps) {
  const value = Math.max(0, Math.min(100, Math.round(percent)));
  return (
    <div>
      <div className="mb-1.5 flex items-baseline justify-between gap-2 text-[11px]">
        <span className="min-w-0 text-[var(--color-text-secondary)]">{label}</span>
        <span className="font-semibold tabular-nums text-[var(--color-text-primary)]">{value} %</span>
      </div>
      <div
        role="progressbar"
        aria-label={name}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={value}
        aria-valuetext={`${value} %`}
        className="h-2 w-full overflow-hidden rounded-full bg-[var(--color-surface-hover)]"
      >
        <div
          data-testid={fillTestId}
          className="h-full rounded-full bg-gradient-to-r from-[var(--color-status-success)] to-[var(--color-state-success-fg)] transition-[width] duration-500 ease-out"
          style={{ width: `${value}%` }}
        />
      </div>
    </div>
  );
}
