/**
 * DEV-999 — a run of Tester UAT waiting in the queue says how many runs go at once and where that is set.
 *
 * 29.12.2026 the Manažér of Chat Desk read „Čaká v rade — naraz beží len toľko behov, koľko NEX Studio Visual dovolí.“
 * — it did not say how many, nor where to change it. Runs now go at once, as many as the setting „Tester UAT — behy
 * naraz“ in Nastavenia says; a queued run carries that number.
 *
 * DEV-1112 (30.12.2026) — the runs wait in one queue and the UAT page says the run's place in it and why it waits: „V
 * rade — 3. — čaká na …“. A run waiting for a free place says how many go of how many; the list of runs in the top bar
 * says where that is set.
 */

import { describe, it, expect } from "vitest";

import { runSummary } from "@/lib/skusac";
import type { SkusacRun } from "@/types/deploy";
import { asTheServerAnswers } from "@/__tests__/skusacRunAnswer";

function queued(place: number | null, waitsFor: string | null): SkusacRun {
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
    runs_at_once: 8,
    queue_place: place,
    waits_for: waitsFor,
    steps: [],
    results: [],
    come_backs: [],
  });
}

describe("a queued run of Tester says how many go at once (DEV-999, DEV-1112)", () => {
  it("a run waiting for a free place names how many go of how many", () => {
    expect(runSummary(queued(4, "čaká na voľné miesto (8 z 8)"))).toBe("V rade — 4. — čaká na voľné miesto (8 z 8).");
  });

  it("a run the queue let in no longer waits", () => {
    expect(runSummary(queued(null, null))).toBe("Spúšťa sa — 1 karta na skúšku.");
  });
});
