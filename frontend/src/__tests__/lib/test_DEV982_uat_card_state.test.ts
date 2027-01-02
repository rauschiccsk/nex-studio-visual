/**
 * DEV-982 — where a card of the UAT test stands, before it is opened: a record counts first, then the card Tester UAT
 * tries right now, a card that waits for another app, and what Tester left without a record — only from its run of the
 * very version of the card.
 */
import { describe, expect, it } from "vitest";

import { cardState, stateCounts } from "@/lib/uatCards";
import type { SkusacRun, UatProgress } from "@/types/deploy";
import { asTheServerAnswers, type RunWithoutLeft } from "@/__tests__/skusacRunAnswer";

type Check = NonNullable<UatProgress["checks"]>[number];

const CARD = "Prílohy e-mailu";

function run(over: Partial<RunWithoutLeft> = {}): SkusacRun {
  return asTheServerAnswers({
    id: "r",
    customer_id: "c",
    version_number: "2.5.1",
    status: "done",
    cards: [CARD],
    current: null,
    started_by: null,
    error: null,
    created_at: "2026-12-28T21:00:00Z",
    started_at: null,
    finished_at: null,
    steps: [],
    results: [],
    come_backs: [],
    ...over,
  });
}

const result = (outcome: "human" | "unfinished" | "tested") => ({
  id: "x",
  item: CARD,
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
  created_at: "2026-12-28T21:01:00Z",
});

const check = (status: string) => ({ item: CARD, status, updated_at: "" }) as unknown as Check;

describe("cardState", () => {
  // DEV-1084 — the card Tester tries right now says so over its record (the Director 29.12.2026, test_DEV1084_DEV1085).
  it("a record counts first — over what Tester left and over a card waiting for another app", () => {
    expect(cardState(check("tested"), undefined, run({ results: [result("human")] }), "2.5.1", CARD)).toBe("tested");
    expect(cardState(check("broken"), "čaká na NEX DualBook", null, "2.5.1", CARD)).toBe("broken");
    expect(cardState(check("postponed"), undefined, null, "2.5.1", CARD)).toBe("postponed");
  });

  it("the card a live run tries now — not when the run has ended or tries another card or version", () => {
    expect(cardState(undefined, undefined, run({ status: "running", current: CARD }), "2.5.1", CARD)).toBe("trying");
    expect(cardState(undefined, undefined, run({ status: "queued", current: CARD }), "2.5.1", CARD)).toBe("trying");
    expect(cardState(undefined, undefined, run({ status: "stopped", current: CARD }), "2.5.1", CARD)).toBe("open");
    expect(cardState(undefined, undefined, run({ status: "running", current: "Iná" }), "2.5.1", CARD)).toBe("open");
    expect(cardState(undefined, undefined, run({ status: "running", current: CARD }), "2.5.0", CARD)).toBe("open");
  });

  it("a card waiting for another app, over what Tester left", () => {
    expect(cardState(undefined, "čaká na NEX DualBook", run({ results: [result("human")] }), "2.5.1", CARD)).toBe(
      "waiting",
    );
  });

  it("what Tester left without a record — only from its run of the card's version", () => {
    expect(cardState(undefined, undefined, run({ results: [result("human")] }), "2.5.1", CARD)).toBe("human");
    expect(cardState(undefined, undefined, run({ results: [result("unfinished")] }), "2.5.1", CARD)).toBe("unfinished");
    expect(cardState(undefined, undefined, run({ results: [result("human")] }), "2.5.0", CARD)).toBe("open");
    // a result Tester recorded is in the record — without the record it is still to try
    expect(cardState(undefined, undefined, run({ results: [result("tested")] }), "2.5.1", CARD)).toBe("open");
    expect(cardState(undefined, undefined, null, "2.5.1", CARD)).toBe("open");
  });
});

describe("stateCounts", () => {
  it("names each state the cards are in, in one order, and no state they are not in", () => {
    expect(stateCounts(["open", "tested", "open", "human", "broken"])).toBe(
      "Vyskúšané 1 · Nefunguje 1 · Pre človeka 1 · Čaká 2",
    );
    expect(stateCounts([])).toBe("");
  });
});
