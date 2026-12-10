import { countWords } from "@/lib/slovakCount";

/**
 * DEV-574 — the words that follow the count: „1 zmenu, ktorá nebola uložená … ju … Uložiť ju“, „3 zmeny / 7 zmien,
 * ktoré neboli uložené … ich … Uložiť ich“. 01.12.2026 the card read „Projekt má 1 zmena, ktoré neboli uložené“.
 */
export function unsavedWords(n: number): { changes: string; which: string; them: string } {
  if (n === 1) return { changes: "1 zmenu", which: "ktorá nebola uložená", them: "ju" };
  return { changes: countWords(n, "zmenu", "zmeny", "zmien"), which: "ktoré neboli uložené", them: "ich" };
}
