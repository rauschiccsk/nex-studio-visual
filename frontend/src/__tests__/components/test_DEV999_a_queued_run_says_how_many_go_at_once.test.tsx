/**
 * DEV-999 — a run of Tester UAT waiting in the queue says how many runs go at once and where that is set.
 *
 * 29.12.2026 the Manažér of Chat Desk read „Čaká v rade — naraz beží len toľko behov, koľko NEX Studio Visual dovolí.“
 * — it did not say how many, nor where to change it. Runs now go at once, as many as the setting „Tester UAT — behy
 * naraz“ in Nastavenia says; a queued run carries that number.
 */

import { describe, it, expect } from "vitest";

import { runSummary } from "@/lib/skusac";
import type { SkusacRun } from "@/types/deploy";
import { asTheServerAnswers } from "@/__tests__/skusacRunAnswer";

function queued(runs_at_once: number | null): SkusacRun {
  return asTheServerAnswers({
    id: "run-1",
    customer_id: "tibi",
    version_number: "0.2.0",
    status: "queued",
    cards: ["Dátum v hľadaní"],
    current: null,
    started_by: "Manažér",
    error: null,
    created_at: "2026-12-29T12:31:00Z",
    started_at: null,
    finished_at: null,
    runs_at_once,
    steps: [],
    results: [],
    come_backs: [],
  });
}

describe("a queued run of Tester says how many go at once (DEV-999)", () => {
  it("names the number in its Slovak form and the setting", () => {
    expect([1, 3, 8].map((n) => runSummary(queued(n)))).toEqual([
      "Čaká v rade — naraz beží najviac 1 beh Testera (Nastavenia → „Tester UAT — behy naraz“).",
      "Čaká v rade — naraz bežia najviac 3 behy Testera (Nastavenia → „Tester UAT — behy naraz“).",
      "Čaká v rade — naraz beží najviac 8 behov Testera (Nastavenia → „Tester UAT — behy naraz“).",
    ]);
  });

  it("a run read without the number keeps the general sentence", () => {
    expect(runSummary(queued(null))).toBe("Čaká v rade — naraz beží len toľko behov, koľko NEX Studio Visual dovolí.");
  });
});
