/**
 * DEV-1094 — a card Tester UAT put off again when it finished it says which time it is put off: on the UAT page when
 * opened, and in the run panel while the run waits for it — with its new time and what it checks then.
 *
 * 30.12.2026, the run on NEX Finance 0.7.0 at MÁGERSTAV: the step „a person taken out of Vedenie gets no e-mail“ needs
 * the schedule's run after the first one — the card is put off again.
 */
import { describe, expect, it } from "vitest";

import { laterSaid } from "@/lib/uatCards";
import { runSummary } from "@/lib/skusac";
import { asTheServerAnswers } from "@/__tests__/skusacRunAnswer";
import type { SkusacComeBack } from "@/types/deploy";

const CARD = "E-maily s výkazmi a skúšobný e-mail";
/** 01:05 on the viewer's clock — the page shows local time. */
const AT = new Date(2026, 11, 30, 1, 5).toISOString();
const come = (times: number): SkusacComeBack => ({
  card: CARD,
  at: AT,
  check: "Ani druhý beh rozvrhu vyradenému e-mail nepošle.",
  times,
});

function waiting(times: number) {
  return asTheServerAnswers({
    id: "r",
    customer_id: "c",
    version_number: "0.7.0",
    status: "running",
    cards: [CARD],
    current: null,
    started_by: null,
    error: null,
    created_at: "2026-12-29T23:49:00Z",
    started_at: "2026-12-29T23:49:00Z",
    finished_at: null,
    steps: [],
    results: [],
    come_backs: [come(times)],
  });
}

describe("a card put off again (DEV-1094)", () => {
  it("opened on the UAT page, says which time, when Tester comes back and what it checks then", () => {
    expect(laterSaid(come(2))).toBe(
      "Tester UAT kartu odložil znova (2. raz) a vráti sa k nej o 01:05 — vtedy overí: Ani druhý beh rozvrhu vyradenému e-mail nepošle.",
    );
    expect(laterSaid(come(1))).toBe(
      "Tester UAT kartu odložil a vráti sa k nej o 01:05 — vtedy overí: Ani druhý beh rozvrhu vyradenému e-mail nepošle.",
    );
  });

  it("the run panel says until when it waits and which time the card is put off", () => {
    expect(runSummary(waiting(3), () => 4)).toBe(`Čaká do 01:05 — potom dokončí odloženú kartu 4. „${CARD}“ (odložená 3. raz).`);
    expect(runSummary(waiting(1), () => 4)).toBe(`Čaká do 01:05 — potom dokončí odloženú kartu 4. „${CARD}“.`);
  });
});
