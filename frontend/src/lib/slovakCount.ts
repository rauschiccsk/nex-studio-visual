/**
 * DEV-723 — the Slovak form after a number, in one place: 1 → `one`, 2–4 → `few`, 0 and 5+ → `many`.
 *
 * 10.12.2026 fourteen screens of the cockpit chose the form by their own copy of the rule, and some of them by „less
 * than five“ alone — „0 dni“, „0 veci“ instead of „0 dní“, „0 vecí“; the backend keeps the same rule in one place since
 * DEV-719 (`pipeline_activity.count_noun`). A guard keeps any second copy out (test_DEV723…).
 */
export function countNoun(n: number, one: string, few: string, many: string): string {
  return n === 1 ? one : n >= 2 && n <= 4 ? few : many;
}

/** „1 úloha“, „3 úlohy“, „21 úloh“ — the number and its form (the caller gives the forms in the case it needs). */
export function countWords(n: number, one: string, few: string, many: string): string {
  return `${n} ${countNoun(n, one, few, many)}`;
}
