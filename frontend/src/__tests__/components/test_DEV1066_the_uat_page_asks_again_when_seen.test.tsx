/**
 * DEV-1066 — the UAT page asks again for the run and the cards the moment it is seen again.
 *
 * 29.12.2026 15:26 UTC the Director's UAT page of Chat Desk showed cards 8, 10, 11 and 12 red, though Tester had
 * passed them between 15:21 and 15:26; the cockpit's log shows one page asking every 5 s — Tibor's — and none other:
 * the Director's tab, in the background, had been frozen by the browser and showed the cards as they were.
 */
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, render, screen, waitFor } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

const { skusac } = vi.hoisted(() => ({
  skusac: {
    getSkusacRun: vi.fn(),
    startSkusac: vi.fn(),
    stopSkusac: vi.fn(),
    skusacScreenshotPath: (id: string) => `/skusac/results/${id}/screenshot`,
  },
}));
vi.mock("@/services/api/skusac", () => skusac);
vi.mock("@/services/api", () => ({ fetchBlob: vi.fn() }));
vi.mock("@/services/api/deploy", () => ({ getUatGuide: vi.fn(), getUatChecks: vi.fn(), setUatCheck: vi.fn() }));

import UatCards from "@/components/deploy/UatCards";
import { getUatChecks, getUatGuide } from "@/services/api/deploy";
import type { DeployMatrixRow, UatGuide, UatProgress } from "@/types/deploy";
import { asTheServerAnswers } from "@/__tests__/skusacRunAnswer";

const ROW = {
  customer_id: "tibi",
  customer_name: "Tibor",
  uat_version: "0.2.0",
  uat_versions_to_test: ["0.2.0"],
} as unknown as DeployMatrixRow;

const GUIDE = {
  version_number: "0.2.0",
  source: "guide",
  sections: [{ title: "Dátum v hľadaní", steps: ["Hľadaj."], expected: ["Nájde."] }],
  nothing_to_test: null,
  changes: [],
  logins: [],
} as unknown as UatGuide;

const PROGRESS = {
  version_number: "0.2.0",
  items: ["Dátum v hľadaní"],
  checks: [],
  tested: 0,
  total: 1,
  untested: ["Dátum v hľadaní"],
  broken: [],
} as unknown as UatProgress;

const RUN = asTheServerAnswers({
  id: "run-2",
  customer_id: "tibi",
  version_number: "0.2.0",
  status: "running",
  cards: ["Dátum v hľadaní"],
  current: "Dátum v hľadaní",
  started_by: "Tibor",
  error: null,
  created_at: "2026-12-29T15:07:00Z",
  started_at: "2026-12-29T15:07:03Z",
  finished_at: null,
  steps: [],
  results: [],
  come_backs: [],
});

function setVisibility(state: "visible" | "hidden") {
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => state });
  document.dispatchEvent(new Event("visibilitychange"));
}

afterEach(() => {
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => "visible" });
});

describe("the UAT page asks again when it is seen again", () => {
  it("asks for the run and the cards at once when the tab comes back, without waiting for the next poll", async () => {
    // Real timers: the poll is every 5 s and the test is over in well under one — a new call can only be the return.
    vi.mocked(getUatGuide).mockResolvedValue(GUIDE);
    vi.mocked(getUatChecks).mockResolvedValue(PROGRESS);
    skusac.getSkusacRun.mockResolvedValue(RUN);
    render(
      <UatCards
        appName="Chat Desk"
        byTicket={false}
        slug="chat-desk"
        rows={[ROW]}
        tester={false}
        onAccept={vi.fn()}
        onProd={vi.fn()}
      />,
    );
    await waitFor(() => expect(screen.getByText(/Skúša kartu/)).toBeInTheDocument());
    const runs = skusac.getSkusacRun.mock.calls.length;
    const checks = vi.mocked(getUatChecks).mock.calls.length;

    act(() => setVisibility("hidden"));
    expect(skusac.getSkusacRun.mock.calls.length).toBe(runs);
    act(() => setVisibility("visible"));

    await waitFor(() => expect(skusac.getSkusacRun.mock.calls.length).toBe(runs + 1), { timeout: 1000 });
    expect(vi.mocked(getUatChecks).mock.calls.length).toBeGreaterThan(checks);
  });
});
