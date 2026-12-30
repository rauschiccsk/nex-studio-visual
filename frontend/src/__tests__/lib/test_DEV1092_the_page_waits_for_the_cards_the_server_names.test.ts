/**
 * DEV-1092 — the UAT page shows a card waiting for the live run exactly when the server names it among the cards the run
 * still tries (``left``) — the strip above counts the tested cards by the same rule, so the two never disagree.
 *
 * 30.12.2026, the Director's screenshot of NEX Finance 0.7.0 at MÁGERSTAV during a run: the strip „otestované 11 z 15“,
 * the page „Vyskúšané 5 · Nefunguje 1 · Skúša Tester 1 · Čaká 8“.
 */
import { describe, expect, it } from "vitest";

import { againInRun, cardState } from "@/lib/uatCards";
import type { SkusacRun, UatProgress } from "@/types/deploy";

type Check = NonNullable<UatProgress["checks"]>[number];

const CARD = "Mesačná uzávierka";
const OTHER = "Export do CSV";

/** A live run of 0.7.0 with both cards and no result yet — and what the server says it still tries. */
function run(left: string[]): SkusacRun {
  return {
    id: "r",
    customer_id: "c",
    version_number: "0.7.0",
    status: "running",
    cards: [OTHER, CARD],
    current: OTHER,
    started_by: null,
    error: null,
    created_at: "2026-12-30T00:49:00Z",
    started_at: "2026-12-30T00:49:00Z",
    finished_at: null,
    steps: [],
    results: [],
    come_backs: [],
    left,
  };
}

const earlier = { item: CARD, status: "tested", updated_at: "2026-12-29T13:00:00Z", skusac_result_id: "old" } as unknown as Check;

describe("the page waits for the cards the server names (DEV-1092)", () => {
  it("a card the server names waits for the run, whatever was found before", () => {
    expect(againInRun(run([OTHER, CARD]), "0.7.0", CARD)).toBe(true);
    expect(cardState(earlier, undefined, run([OTHER, CARD]), "0.7.0", CARD)).toBe("open");
  });

  it("a card the server does not name keeps its result — the page does not decide it by itself", () => {
    expect(againInRun(run([OTHER]), "0.7.0", CARD)).toBe(false);
    expect(cardState(earlier, undefined, run([OTHER]), "0.7.0", CARD)).toBe("tested");
  });

  it("only for the run's own version", () => {
    expect(againInRun(run([OTHER, CARD]), "0.6.0", CARD)).toBe(false);
  });
});
