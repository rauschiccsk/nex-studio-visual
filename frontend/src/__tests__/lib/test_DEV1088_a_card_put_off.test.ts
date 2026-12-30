/**
 * DEV-1088 — a card Tester UAT put off to a later time: on the UAT page it says that Tester comes back to it, when and
 * what it checks then; the run panel, while the run waits for it, says until when and which card it then finishes.
 */
import { describe, expect, it } from "vitest";

import { runSummary } from "@/lib/skusac";
import { CARD_ICONS, CARD_LABELS, cardState, comeBackOf, laterSaid } from "@/lib/uatCards";
import type { SkusacRun, UatProgress } from "@/types/deploy";
import { asTheServerAnswers, type RunWithoutLeft } from "@/__tests__/skusacRunAnswer";

type Check = NonNullable<UatProgress["checks"]>[number];

const CARD = "E-maily s výkazmi a skúšobný e-mail";
const OTHER = "Export do CSV";
/** 00:05 on the viewer's clock — the page shows local time. */
const AT = new Date(2026, 11, 30, 0, 5).toISOString();
const COME_BACK = { card: CARD, at: AT, check: "Vyradený z Vedenia e-mail nedostal.", times: 1 };

function run(over: Partial<RunWithoutLeft> = {}): SkusacRun {
  return asTheServerAnswers({
    id: "r",
    customer_id: "c",
    version_number: "0.7.0",
    status: "running",
    cards: [CARD, OTHER],
    current: OTHER,
    started_by: null,
    error: null,
    created_at: "2026-12-29T21:45:00Z",
    started_at: "2026-12-29T21:45:00Z",
    finished_at: null,
    steps: [],
    results: [],
    come_backs: [COME_BACK],
    ...over,
  });
}

const earlier = { item: CARD, status: "tested", updated_at: "", skusac_result_id: "old" } as unknown as Check;

describe("a card put off on the UAT page", () => {
  it("says Tester comes back to it — over an earlier result too", () => {
    expect(cardState(undefined, undefined, run(), "0.7.0", CARD)).toBe("later");
    expect(cardState(earlier, undefined, run(), "0.7.0", CARD)).toBe("later");
    expect(CARD_LABELS.later).toBe("Tester sa vráti");
    expect(CARD_ICONS.later).toBe("⏰");
  });

  it("only in the live run of its version; the card it finishes now is tried", () => {
    expect(cardState(undefined, undefined, run({ status: "done", current: null }), "0.7.0", CARD)).toBe("open");
    expect(cardState(undefined, undefined, run(), "0.6.0", CARD)).toBe("open");
    expect(cardState(undefined, undefined, run({ current: CARD }), "0.7.0", CARD)).toBe("trying");
    expect(cardState(undefined, undefined, run(), "0.7.0", OTHER)).toBe("trying");
    expect(comeBackOf(run({ status: "stopped" }), "0.7.0", CARD)).toBeUndefined();
    expect(comeBackOf(run(), "0.7.0", CARD)).toEqual(COME_BACK);
  });

  it("opened, says when Tester comes back and what it checks then", () => {
    expect(laterSaid(COME_BACK)).toBe(
      "Tester UAT kartu odložil a vráti sa k nej o 00:05 — vtedy overí: Vyradený z Vedenia e-mail nedostal.",
    );
    expect(laterSaid(undefined)).toBe("Tester UAT kartu odložil a vráti sa k nej neskôr v tomto behu.");
  });
});

describe("the run panel while the run waits for a card put off", () => {
  it("says until when and which card it then finishes, by its number on the page", () => {
    const waiting = run({ current: null, results: [] });
    expect(runSummary(waiting, (title) => (title === CARD ? 13 : undefined))).toBe(
      `Čaká do 00:05 — potom dokončí odloženú kartu 13. „${CARD}“.`,
    );
    expect(runSummary(waiting)).toBe(`Čaká do 00:05 — potom dokončí odloženú kartu „${CARD}“.`);
  });

  it("before the first card it still prepares", () => {
    expect(runSummary(run({ current: null, come_backs: [] }))).toBe("Pripravuje sa — 2 karty na skúšku.");
    expect(runSummary(run({ current: null, come_backs: [], cards: [CARD] }))).toBe("Pripravuje sa — 1 karta na skúšku.");
  });
});
