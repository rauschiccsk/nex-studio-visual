/**
 * DEV-723 — the Slovak form after a number on the cockpit's screens, by one rule in one place.
 *
 * 10.12.2026 fourteen screens chose the form by their own copy of the rule, some by „less than five“ alone („0 dni“,
 * „0 veci“). The Director on the batch: „Založ tiket.“ The backend keeps its rule in one place since DEV-719.
 */
import { describe, expect, it } from "vitest";
import { readdirSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join, relative, resolve } from "node:path";
import { countNoun, countWords } from "@/lib/slovakCount";
import { daysWords } from "@/components/dashboard/standingWords";
import { formatTokens } from "@/lib/spend";
import { unsavedWords } from "@/components/controlCenter/unsavedWords";

const SRC = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const RULE_HOME = "lib/slovakCount.ts";

describe("the one rule", () => {
  it.each([
    [0, "0 úloh"],
    [1, "1 úloha"],
    [2, "2 úlohy"],
    [4, "4 úlohy"],
    [5, "5 úloh"],
    [21, "21 úloh"],
  ])("%i → %s", (n, said) => {
    expect(countWords(n, "úloha", "úlohy", "úloh")).toBe(said);
  });

  it("gives the form alone where the number stands elsewhere", () => {
    expect([1, 3, 7].map((n) => countNoun(n, "uzavreté rozhodnutie", "uzavreté rozhodnutia", "uzavretých rozhodnutí")))
      .toEqual(["uzavreté rozhodnutie", "uzavreté rozhodnutia", "uzavretých rozhodnutí"]);
  });

  it("the screens that used „less than five“ say zero right", () => {
    const now = Date.parse("2026-12-10T12:00:00Z");
    expect(daysWords("2026-12-10T08:00:00Z", now)).toBe("dnes");
    expect(daysWords("2026-12-07T12:00:00Z", now)).toBe("3 dni");
    expect(daysWords("2026-12-01T12:00:00Z", now)).toBe("9 dní");
    expect([0, 1, 3, 7].map(formatTokens)).toEqual(["0 tokenov", "1 token", "3 tokeny", "7 tokenov"]);
    expect([1, 3, 7].map((n) => unsavedWords(n).changes)).toEqual(["1 zmenu", "3 zmeny", "7 zmien"]);
  });
});

function sources(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) return entry.name === "__tests__" ? [] : sources(path);
    return /\.(ts|tsx)$/.test(entry.name) && !entry.name.endsWith(".generated.ts") ? [path] : [];
  });
}

/** A threshold of the plural rule: „≤ 4“, „< 5“, „≥ 5“, „> 4“ — every one on these screens chose a Slovak form. */
const PLURAL_RULE = /(<=\s*4|<\s*5|>=\s*5|>\s*4)\b/;

describe("the guard", () => {
  it("the plural rule lives only in lib/slovakCount.ts — no screen keeps a copy of its own", () => {
    const copies = sources(SRC)
      .filter((path) => relative(SRC, path) !== RULE_HOME)
      .flatMap((path) =>
        readFileSync(path, "utf-8")
          .split("\n")
          .map((line, i) => [line, i + 1] as const)
          .filter(([line]) => PLURAL_RULE.test(line))
          .map(([line, n]) => `${relative(SRC, path)}:${n}: ${line.trim().slice(0, 100)}`),
      );

    expect(copies).toEqual([]);
  });

  it("the guard sees the rule where it lives", () => {
    expect(PLURAL_RULE.test(readFileSync(join(SRC, RULE_HOME), "utf-8"))).toBe(true);
  });
});
