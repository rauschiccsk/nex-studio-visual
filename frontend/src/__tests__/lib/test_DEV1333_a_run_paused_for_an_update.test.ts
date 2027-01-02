/**
 * DEV-1333 — a run of Tester UAT an update of NEX Studio Visual paused at a card's boundary: the UAT page says it is
 * paused and goes on by itself after the update, the cards it finished keep their results, and the run stays live —
 * it is not over, nor is a new one to be started. The strip „Rozpracované“ shows it paused too, not at work.
 */
import { describe, expect, it } from "vitest";

import { live, runSummary } from "@/lib/skusac";
import { tabTurn, tabWaitsOnPerson } from "@/lib/stripTab";
import type { StripTab } from "@/services/api/standing";
import { cardState } from "@/lib/uatCards";
import type { SkusacRun, UatProgress } from "@/types/deploy";
import { asTheServerAnswers, type RunWithoutLeft } from "@/__tests__/skusacRunAnswer";

type Check = NonNullable<UatProgress["checks"]>[number];

const PAUSED_FOR_UPDATE =
  "Pozastavený — NEX Studio Visual sa aktualizuje; po aktualizácii pokračuje sám ďalšou kartou, hotové karty ostávajú.";
const DONE_CARD = "Detail faktúry";
const NEXT_CARD = "Export do CSV";

const RESULT = {
  id: "res-1",
  item: DONE_CARD,
  outcome: "tested" as const,
  said: "Detail sa otvoril aj s PDF.",
  quote: "Faktúra 2026",
  url: "https://uat-mager-inbox.icc.sk/invoices/1",
  has_screenshot: false,
  steps: 4,
  seconds: 80,
  ticket: null,
  ticket_error: null,
  for_cockpit: false,
  created_at: "2027-01-01T09:02:00Z",
};

function run(over: Partial<RunWithoutLeft> = {}): SkusacRun {
  return asTheServerAnswers({
    id: "r",
    customer_id: "c",
    version_number: "0.7.0",
    status: "paused",
    cards: [DONE_CARD, NEXT_CARD],
    current: null,
    started_by: null,
    error: null,
    created_at: "2027-01-01T09:00:00Z",
    started_at: "2027-01-01T09:00:00Z",
    finished_at: null,
    steps: [],
    results: [RESULT],
    come_backs: [],
    ...over,
  });
}

describe("a run paused for an update", () => {
  it("says it is paused and goes on by itself, with what it found so far", () => {
    expect(runSummary(run())).toBe(`${PAUSED_FOR_UPDATE} Zatiaľ: vyskúšané 1.`);
    expect(runSummary(run({ results: [] }))).toBe(PAUSED_FOR_UPDATE);
  });

  it("is live — not over", () => {
    expect(live(run())).toBe(true);
    expect(live(run({ status: "done" }))).toBe(false);
  });

  it("keeps the finished card's result and leaves the next card to the run, over an earlier result too", () => {
    const earlier = (item: string) =>
      ({ item, status: "tested", updated_at: "", skusac_result_id: "old" }) as unknown as Check;

    expect(run().left).toEqual([NEXT_CARD]);
    expect(cardState(earlier(DONE_CARD), undefined, run(), "0.7.0", DONE_CARD)).toBe("tested");
    expect(cardState(earlier(NEXT_CARD), undefined, run(), "0.7.0", NEXT_CARD)).toBe("open");
  });
});

describe("the strip with a run paused for an update", () => {
  const tab = {
    project_id: "p",
    project_name: "NEX Inbox",
    project_slug: "nex-inbox",
    version_id: "v",
    version_number: "0.7.0",
    step: "uat_test",
    customers_on_uat: 1,
    customers_accepted: 0,
    customer_name: "MÁGERSTAV s.r.o.",
    skusac: "paused",
  } as StripTab;

  it("shows it paused, going on by itself after the update — not at work, nor waiting on the person", () => {
    expect(tabTurn(tab)).toEqual({
      label: "Tester UAT sa pozastavil pre aktualizáciu NEX Studio Visual a po nej pokračuje sám",
      turn: "paused",
    });
    expect(tabWaitsOnPerson(tab)).toBe(false);
  });
});
