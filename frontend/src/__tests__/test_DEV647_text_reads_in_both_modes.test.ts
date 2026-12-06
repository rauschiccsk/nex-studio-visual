// @vitest-environment node
/**
 * DEV-647 — text in the cockpit reads in the light mode as well as in the dark: no text takes a palette shade without a
 * pair for the other mode, and the colours the light mode got instead reach WCAG AA (4.5:1) in both.
 *
 * 06.12.2026, an independent review of every page: chosen cards at a new project and in Nastavenia read 2.8:1 (their
 * second line 2.0:1), „automaticky navrhnuté“ 2.2:1, changed folders in NS Code 2.1:1, a deploy's warning 3.2:1 and the
 * violet links on dark 3.8:1 — shades picked for the dark mode only. Director: „Súhlasím, založ oba.“
 */
import { readdirSync, readFileSync, statSync } from "node:fs";
import { dirname, join, relative, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

const SRC = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const TOKENS = resolve(SRC, "../node_modules/nex-shared/dist/tokens.css");
const HUES =
  "primary|amber|emerald|red|green|sky|purple|rose|cyan|yellow|orange|blue|indigo|violet|teal|lime|pink|fuchsia|slate|gray|zinc|neutral|stone";
const PALETTE_TEXT = new RegExp(`(?<![\\w:-])text-(?:${HUES})-\\d{2,3}(?:/\\d+)?(?![\\w-])`);
const DARK_PAIR = /(?<![\w-])dark:text-/;
const LITERAL = /"[^"\n]*"|`[^`]*`|'[^'\n]*'/g;

function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return name === "__tests__" ? [] : sources(path);
    return /\.tsx?$/.test(name) ? [path] : [];
  });
}

const read = (path: string) => readFileSync(resolve(SRC, path), "utf8");

describe("a palette shade has its pair", () => {
  it("⚠️ no text in the cockpit takes a palette shade without a pair for the other mode", () => {
    const unpaired = sources(SRC).flatMap((file) =>
      [...readFileSync(file, "utf8").matchAll(LITERAL)]
        .map((m) => m[0])
        // A checkbox's fill is its colour of `text-…` (with its focus ring) — a control, not text to read.
        .filter((classes) => PALETTE_TEXT.test(classes) && !DARK_PAIR.test(classes) && !/focus:ring-/.test(classes))
        .map((classes) => `${relative(SRC, file)}: ${classes.match(PALETTE_TEXT)![0]}`),
    );

    expect(unpaired).toEqual([]);
  });

  it("the places the review measured take the colours of the library", () => {
    const newProject = read("pages/NewProjectPage.tsx");
    expect(newProject.match(/border-primary-500 bg-primary-500\/10 text-\[var\(--color-text-link\)\]/g)).toHaveLength(6);
    expect(newProject).not.toMatch(/text-\[10px\] opacity-70/);
    expect(read("components/settings/AutonomyDialPanel.tsx")).toContain(
      "border-primary-500 bg-primary-500/10 text-[var(--color-text-link)]",
    );
    expect(read("pages/NsCodePage.tsx")).toContain(
      'changedFolders.has(node.path) ? "text-[var(--color-state-warning-fg)]"',
    );
    const deploy = read("components/deploy/DeployMatrixPage.tsx");
    expect(deploy).not.toMatch(/text-amber-\d{3}/);
    expect(deploy.match(/text-\[11px\] text-\[var\(--color-text-link\)\] hover:underline/g)).toHaveLength(3);
  });
});

// ── the colours read 4.5:1 in both modes ───────────────────────────────────────────────────────────────────────────

const css = readFileSync(TOKENS, "utf8");
function block(selector: string): Record<string, string> {
  const at = css.indexOf(`${selector} {`);
  const body = css.slice(at, css.indexOf("}", at));
  return Object.fromEntries([...body.matchAll(/(--[\w-]+):\s*(#[0-9a-f]{6})/gi)].map((m) => [m[1]!, m[2]!]));
}
const rgb = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
const luminance = (hex: string) => {
  const [r, g, b] = rgb(hex).map((v) => {
    const c = v / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r! + 0.7152 * g! + 0.0722 * b!;
};
const contrast = (a: string, b: string) => {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi! + 0.05) / (lo! + 0.05);
};
const tint = (hex: string, over: string, alpha: number) =>
  "#" +
  rgb(hex)
    .map((v, i) => Math.round(alpha * v + (1 - alpha) * rgb(over)[i]!).toString(16).padStart(2, "0"))
    .join("");

describe("in both modes", () => {
  const light = block("@theme");
  const dark = { ...light, ...block("html.dark") };

  it.each([
    ["light", light],
    ["dark", dark],
  ])("⚠️ %s: a link, a warning and a chosen card read at least 4.5:1", (_mode, colours) => {
    const surface = colours["--color-surface"]!;
    const chosen = tint(light["--color-primary-500"]!, surface, 0.1);
    expect(contrast(colours["--color-text-link"]!, surface)).toBeGreaterThanOrEqual(4.5);
    expect(contrast(colours["--color-text-link"]!, colours["--color-canvas"]!)).toBeGreaterThanOrEqual(4.5);
    expect(contrast(colours["--color-text-link"]!, chosen)).toBeGreaterThanOrEqual(4.5);
    expect(contrast(colours["--color-state-warning-fg"]!, surface)).toBeGreaterThanOrEqual(4.5);
  });
});
