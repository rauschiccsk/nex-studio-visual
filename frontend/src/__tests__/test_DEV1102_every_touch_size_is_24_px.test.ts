/**
 * DEV-1102 — a size the cockpit sets for a finger itself (`pointer-coarse:min-h-…`, `pointer-coarse:min-w-…`) is 24 px,
 * as nex-shared sets it for every control (WCAG 2.2 AA); a row is as low on a phone as on a computer.
 *
 * 30.12.2026 the Director: „Na PC to funguje ale na mobilných zariadeniach zostali roztiahnuté riadky“ — on the proposal
 * of 24 px: „Súhlasím“. Before, 42 places in 18 files held 44 px (`min-h-11`) after nex-shared went to 24 px.
 */

import { describe, expect, it } from "vitest";

/** The cockpit's own code — every module under src/ but the tests, as text. */
const SOURCES = import.meta.glob<string>(["../**/*.{ts,tsx}", "!../__tests__/**", "!../**/*.test.{ts,tsx}"], {
  query: "?raw",
  import: "default",
  eager: true,
});

describe("every size the cockpit sets for a finger (DEV-1102)", () => {
  const sizes = Object.entries(SOURCES).flatMap(([path, text]) =>
    [...text.matchAll(/pointer-coarse:(min-[hw]-[^\s"'`}]+)/g)].map((m) => `${path.replace("../", "")}: ${m[1]}`),
  );

  it("finds them — the cockpit sets some", () => {
    expect(sizes.length).toBeGreaterThan(40);
  });

  it("is 24 px", () => {
    expect(sizes.filter((size) => !/: min-[hw]-6$/.test(size))).toEqual([]);
  });
});
