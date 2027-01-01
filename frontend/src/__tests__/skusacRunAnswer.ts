/**
 * DEV-1092 — a Tester UAT run as the server answers it: ``left`` (the cards the run still tries) by the server's rule
 * (``uat_checks.still_to_try``: a live run's cards without a result yet), so a test that sets a run's status or results
 * gets the answer the page would get. A test of the page reading ``left`` itself gives it outright.
 */
import type { SkusacRun } from "@/types/deploy";

export type RunWithoutLeft = Omit<SkusacRun, "left">;

export function asTheServerAnswers(run: RunWithoutLeft): SkusacRun {
  // DEV-1333 — a run paused for an update is live too: it goes on after it.
  const live = run.status === "queued" || run.status === "running" || run.status === "paused";
  return { ...run, left: live ? run.cards.filter((card) => !run.results.some((r) => r.item === card)) : [] };
}
