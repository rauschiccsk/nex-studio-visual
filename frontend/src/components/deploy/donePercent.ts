import type { DeployProgress } from "@/services/api/deploy";

/**
 * DEV-649 — how much of the deploy is done, in per cent: by the time the deploys before took when there is an estimate;
 * before the first recorded deploy to the machine, by the work done — the finished steps, each the same share, and in
 * the build the share of its finished steps.
 */
export function donePercent(progress: DeployProgress): number {
  const elapsed = progress.trva_sekund;
  const remaining = progress.zostava_sekund ?? null;
  if (remaining !== null) return elapsed + remaining > 0 ? (elapsed / (elapsed + remaining)) * 100 : 0;
  const steps = progress.kroky ?? [];
  if (steps.length === 0) return 0;
  const build = progress.stavba ?? null;
  const done = steps.filter((s) => s.stav === "hotovy").length;
  const running = steps.find((s) => s.stav === "bezi");
  const inStep = running?.kluc === "stavba" && build && build.krokov > 0 ? build.krokov_hotovych / build.krokov : 0;
  return ((done + inStep) / steps.length) * 100;
}
