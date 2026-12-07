import { useEffect } from "react";
import { applyTheme } from "nex-shared";

import { useUserLayoutStore } from "@/store/userLayoutStore";

/**
 * DEV-643 — the person's colour theme on the page (`data-theme` on `<html>`), kept with their layout on the server:
 * „Šedé“ (until DEV-656 „Základná“) until the layout is read and for whoever chose none. Light and dark stay the mode (`ThemeContext`).
 * The Director, 06.12.2026: „aby "tmavé" a "svetlé" zostali tak ako sú, a aby bolo možné potom upresniť themu“.
 */
export function usePersonTheme(): void {
  const theme = useUserLayoutStore((s) => s.layout?.theme ?? null);
  useEffect(() => applyTheme(theme), [theme]);
}
