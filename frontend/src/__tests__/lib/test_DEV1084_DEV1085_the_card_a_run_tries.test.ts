/**
 * DEV-1084 — the card Tester UAT is trying right now says so, even when it has a result from an earlier run.
 * DEV-1085 — a card the live run tries again waits for it: it takes its colour only from this run's result.
 *
 * 29.12.2026 the Director: „Nevidím ktorú kartu agent práve robí, dá sa to zistiť len z textu hore.“ — „Bolo by dobre
 * pri opakovanom teste najprv vynulovať (odstrániť farebné označenie) kariet a nastaviť stav na "čaká" lebo takto je to
 * mätúce“ — „ak vynulujeme stavi pred spustením Testera potom vidno, že ktorú úlohu robí“.
 */
import { describe, expect, it } from "vitest";

import { againInRun, cardState } from "@/lib/uatCards";
import type { SkusacResult, SkusacRun, UatProgress } from "@/types/deploy";
import { asTheServerAnswers, type RunWithoutLeft } from "@/__tests__/skusacRunAnswer";

type Check = NonNullable<UatProgress["checks"]>[number];

const CARD = "Prílohy e-mailu";
const OTHER = "Export do CSV";

function run(over: Partial<RunWithoutLeft> = {}): SkusacRun {
  return asTheServerAnswers({
    id: "r",
    customer_id: "c",
    version_number: "2.5.1",
    status: "running",
    cards: [OTHER, CARD],
    current: OTHER,
    started_by: null,
    error: null,
    created_at: "2026-12-29T21:45:00Z",
    started_at: "2026-12-29T21:45:00Z",
    finished_at: null,
    steps: [],
    results: [],
    come_backs: [],
    ...over,
  });
}

const result = (outcome: SkusacResult["outcome"], item = CARD): SkusacResult => ({
  id: `x-${item}`,
  item,
  outcome,
  said: "…",
  quote: null,
  url: null,
  has_screenshot: false,
  steps: 1,
  seconds: 1,
  ticket: null,
  ticket_error: null,
  for_cockpit: false,
  created_at: "2026-12-29T21:50:00Z",
});

/** A record of an earlier run of Tester (it points at its result) or of a person (it does not). */
const skusacCheck = (status: string) =>
  ({ item: CARD, status, updated_at: "2026-12-29T13:00:00Z", skusac_result_id: "old" }) as unknown as Check;
const personCheck = (status: string) =>
  ({ item: CARD, status, updated_at: "2026-12-29T13:00:00Z", skusac_result_id: null }) as unknown as Check;

describe("the card Tester is trying right now (DEV-1084)", () => {
  it("says so over a result from an earlier run — green, red or none", () => {
    const trying = run({ current: CARD });
    expect(cardState(skusacCheck("tested"), undefined, trying, "2.5.1", CARD)).toBe("trying");
    expect(cardState(skusacCheck("broken"), undefined, trying, "2.5.1", CARD)).toBe("trying");
    expect(cardState(undefined, undefined, trying, "2.5.1", CARD)).toBe("trying");
  });

  it("only in a live run of the card's version", () => {
    expect(cardState(skusacCheck("tested"), undefined, run({ current: CARD, status: "done" }), "2.5.1", CARD)).toBe(
      "tested",
    );
    expect(cardState(skusacCheck("tested"), undefined, run({ current: CARD }), "2.5.0", CARD)).toBe("tested");
  });
});

describe("a card the live run tries again (DEV-1085)", () => {
  it("waits for the run, whatever an earlier run found", () => {
    expect(cardState(skusacCheck("tested"), undefined, run(), "2.5.1", CARD)).toBe("open");
    expect(cardState(skusacCheck("broken"), undefined, run(), "2.5.1", CARD)).toBe("open");
    expect(cardState(skusacCheck("tested"), undefined, run({ status: "queued", current: null }), "2.5.1", CARD)).toBe(
      "open",
    );
  });

  it("takes its colour from this run's result: the record it wrote, or what it left for a person", () => {
    const tried = run({ results: [result("tested")] });
    expect(cardState(skusacCheck("tested"), undefined, tried, "2.5.1", CARD)).toBe("tested");
    expect(cardState(undefined, undefined, run({ results: [result("human")] }), "2.5.1", CARD)).toBe("human");
    expect(cardState(skusacCheck("broken"), undefined, run({ results: [result("broken")] }), "2.5.1", CARD)).toBe(
      "broken",
    );
  });

  it("a card the run does not try keeps its record — a person's green, a card of another version", () => {
    const without = run({ cards: [OTHER] });
    expect(cardState(personCheck("tested"), undefined, without, "2.5.1", CARD)).toBe("tested");
    expect(cardState(skusacCheck("broken"), undefined, run(), "2.5.0", CARD)).toBe("broken");
  });

  it("once the run has ended, the records count again", () => {
    for (const status of ["done", "stopped", "failed"] as const) {
      expect(cardState(skusacCheck("tested"), undefined, run({ status, current: null }), "2.5.1", CARD)).toBe(
        "tested",
      );
    }
  });

  it("againInRun — in the live run of the version, among its cards, without a result of this run", () => {
    expect(againInRun(run(), "2.5.1", CARD)).toBe(true);
    expect(againInRun(run({ results: [result("unfinished")] }), "2.5.1", CARD)).toBe(false);
    expect(againInRun(run({ cards: [OTHER] }), "2.5.1", CARD)).toBe(false);
    expect(againInRun(run(), "2.5.0", CARD)).toBe(false);
    expect(againInRun(run({ status: "done" }), "2.5.1", CARD)).toBe(false);
    expect(againInRun(null, "2.5.1", CARD)).toBe(false);
  });
});
