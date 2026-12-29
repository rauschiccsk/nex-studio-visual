/**
 * DEV-1086 — on the screens the agent that tries the cards in UAT is the Tester (Tester UAT), never „Skúšač“; the switch
 * at an account that lets it only into UAT is „Prístup len do UAT“, never „UAT tester“.
 *
 * Director 29.12.2026: „nepáči sa mi pojem "Skúšač" nikde som nepočul, že testerov by tak volali, preto chcle by som to
 * premenovať na "Tester"“; to the switch's new name: „Súhlasím“. The rule reads every text the screens say, so a new
 * screen cannot bring the old names back. Names in the code (`skusac`, `uat-tester`) stay.
 */
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import { TESTER_ROLE } from "@/components/layout/UatTesterLayout";
import { CARD_LABELS } from "@/lib/uatCards";

import { SRC, texts, textsSaying } from "./screenTexts";

/** The agent's old name in any form and case. */
const OLD_AGENT = /skúšač/i;
/** The switch's old name in any form — the agent is „Tester UAT“, with a capital T after its name. */
const OLD_SWITCH = /\bUAT tester/;

describe("the UAT agent is the Tester and the switch is „Prístup len do UAT“ (DEV-1086)", () => {
  it("no text of the cockpit's screens uses the old names", () => {
    expect(textsSaying(OLD_AGENT)).toEqual([]);
    expect(textsSaying(OLD_SWITCH)).toEqual([]);
  });

  it("the rule sees each form of the old names", () => {
    for (const sentence of ["Skúšač UAT", "Spustiť Skúšača", "Skúšačovi", "so Skúšačom", "skúšač"]) {
      expect(OLD_AGENT.test(sentence)).toBe(true);
    }
    for (const sentence of ["UAT tester", "Kontá UAT testerov", "UAT tester — konto dedo"]) {
      expect(OLD_SWITCH.test(sentence)).toBe(true);
    }
    for (const sentence of ["Tester UAT", "Spustiť Testera", "Prístup len do UAT", "/users/uat-tester", "uat-tester-title"]) {
      expect(OLD_AGENT.test(sentence) || OLD_SWITCH.test(sentence)).toBe(false);
    }
    expect(texts(join(SRC, "lib/uatCards.ts"))).toContain("Skúša Tester");
  });

  it("the card it tries and the account card say the new names", () => {
    expect(CARD_LABELS.trying).toBe("Skúša Tester");
    expect(CARD_LABELS.later).toBe("Tester sa vráti");
    expect(TESTER_ROLE).toBe("Prístup len do UAT");
  });
});
