/**
 * DEV-644 — how long something took or takes, the way the deploy pages say it: „45 s“, „12 min“, „1 h 05 min“.
 * One shape for the steps of a running deploy and for „trvalo …“ after a finished one.
 */
export function fmtDuration(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  if (s < 60) return `${s} s`;
  const minutes = Math.round(s / 60);
  if (minutes < 60) return `${minutes} min`;
  return `${Math.floor(minutes / 60)} h ${String(minutes % 60).padStart(2, "0")} min`;
}
