/**
 * DEV-684 — every colour on the cockpit's screens comes from the theme: no colour of Tailwind's palette
 * (`text-purple-300`, `bg-amber-500/10` …), which no theme can change.
 *
 * 08.12.2026, three screenshots of Riadiace centrum in „Šedé“, „Tlmené“ and „Ostré“: the conversation, the plan, the
 * menu and the agent's activity the same in all three. 173 colours of the palette were written into the screens — 69 of
 * them on Riadiace centrum, the plan's levels among them. Director: „Medzi Šedým a Stlmeným žiadny rozdiel, a Osté mení
 * sa len farba pozadia. Veľký zmysel v tom takto nevidím.“ — „Súhlasím, implementuj DEV-681 až DEV-684.“
 *
 * The terminal of NS Code (xterm.js) keeps its own colours — a terminal's sixteen, given as values, not classes.
 */
import { describe, expect, it } from "vitest";
import { readdirSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join, relative, resolve } from "node:path";

const SRC = resolve(dirname(fileURLToPath(import.meta.url)), "..");

/** Every source of the screens — the cockpit's own code, not its tests. */
function sources(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) return entry.name === "__tests__" ? [] : sources(path);
    return /\.(ts|tsx|css)$/.test(entry.name) && !entry.name.endsWith(".d.ts") ? [path] : [];
  });
}

const UTILITY = "text|bg|border(?:-[trblxy])?|ring|ring-offset|from|via|to|fill|stroke|outline|decoration|divide|placeholder|accent|caret|shadow";
const HUE =
  "slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose";
/** A colour of Tailwind's palette as a class, with any variant before it (`dark:`, `hover:`) and opacity after it. */
const PALETTE_COLOUR = new RegExp(`(?<![\\w-])(?:${UTILITY})-(?:${HUE})-(?:50|[1-9]00|950)(?:/\\d+)?(?![\\w-])`, "g");

function paletteColours(source: string): string[] {
  return [...source.matchAll(PALETTE_COLOUR)].map((m) => m[0]);
}

describe("every colour of the cockpit comes from the theme (DEV-684)", () => {
  it("finds a colour of the palette where one is written", () => {
    expect(paletteColours('className="text-purple-700 dark:text-purple-300 border-l-amber-500/40 hover:bg-red-600"')).toEqual([
      "text-purple-700",
      "text-purple-300",
      "border-l-amber-500/40",
      "bg-red-600",
    ]);
    expect(paletteColours('className="text-[var(--color-level-1)] bg-[var(--color-state-warning-bg)] text-white"')).toEqual([]);
  });

  it("no screen of the cockpit writes a colour of the palette", () => {
    const files = sources(SRC);
    expect(files.length).toBeGreaterThan(100);
    const found = files.flatMap((path) =>
      paletteColours(readFileSync(path, "utf8")).map((colour) => `${relative(SRC, path)}: ${colour}`),
    );
    expect(found).toEqual([]);
  });

  it("no part of nex-shared on the cockpit's screens writes a colour of the palette either", () => {
    // 5.28.0 live: the danger button of nex-shared (`Button` variant `danger`) still carried `bg-red-600` — the screens
    // are the cockpit's code and the library's parts together (nex-shared 0.50.1).
    const library = readFileSync(resolve(SRC, "../node_modules/nex-shared/dist/index.js"), "utf8");
    expect(paletteColours(library)).toEqual([]);
  });

  it("a word in the accent takes the accent's word colour, not the button's (readable on a dark surface)", () => {
    // The independent review of the themes (08.12.2026): the active menu item in the button's accent read 2.4 : 1 in
    // „Tlmené“ dark and 2.9 : 1 in „Ostré“ dark; `--color-accent-text` is held at 4.5 : 1 by nex-shared's tests.
    const found = sources(SRC)
      .filter((path) => readFileSync(path, "utf8").includes("text-[var(--color-accent-primary)]"))
      .map((path) => relative(SRC, path));
    expect(found).toEqual([]);
  });
});
