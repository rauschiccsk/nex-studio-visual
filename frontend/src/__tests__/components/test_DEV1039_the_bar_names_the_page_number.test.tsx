/**
 * DEV-1039 — the Tester bar names the card it tries by its number on the UAT page.
 *
 * 29.12.2026 (NEX DualBook 0.8.2 at MÁGERSTAV) the Director: „testovací agent preskakuje niektoré testy - prečo sa to
 * deje, prečo neide v navrhnutom poradí?“ The bar said „(4 z 40)“ — the place in the run, which skips the cards that
 * cannot be tried now — while the page numbers every card. Now it says the page's number, and the run's count beside it.
 */
import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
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
import { runSummary } from "@/lib/skusac";
import { getUatChecks, getUatGuide } from "@/services/api/deploy";
import type { DeployMatrixRow, SkusacRun, UatGuide, UatProgress } from "@/types/deploy";
import { asTheServerAnswers } from "@/__tests__/skusacRunAnswer";

const ROW = {
  customer_id: "mager",
  customer_name: "MÁGERSTAV s.r.o.",
  uat_version: "0.8.2",
  uat_versions_to_test: ["0.8.1", "0.8.2"],
} as unknown as DeployMatrixRow;

const guide = (version: string, titles: string[]) =>
  ({
    version_number: version,
    source: "guide",
    sections: titles.map((title) => ({ title, steps: ["Klikni."], expected: ["Ide to."] })),
    nothing_to_test: null,
    changes: [],
    logins: [],
  }) as unknown as UatGuide;

const progress = (version: string, items: string[], waiting: Record<string, string> = {}) =>
  ({
    version_number: version,
    items,
    checks: [],
    waiting,
    tested: 0,
    total: items.length,
    untested: items,
    broken: [],
  }) as unknown as UatProgress;

const RUN: SkusacRun = asTheServerAnswers({
  id: "run-1",
  customer_id: "mager",
  version_number: "0.8.2",
  status: "running",
  // The run skips „Banka“, which waits — its second card is the page's third.
  cards: ["Uzávierka DPH", "Spárovanie platby"],
  current: "Spárovanie platby",
  started_by: "Manažér",
  error: null,
  created_at: "2026-12-29T14:00:00Z",
  started_at: "2026-12-29T14:00:01Z",
  finished_at: null,
  steps: [],
  results: [
    {
      id: "res-1",
      item: "Uzávierka DPH",
      outcome: "tested",
      said: "Ide.",
      quote: null,
      url: null,
      has_screenshot: false,
      steps: 3,
      seconds: 40,
      ticket: null,
      ticket_error: null,
      for_cockpit: false,
      created_at: "2026-12-29T14:01:00Z",
    },
  ],
  come_backs: [],
});

describe("the Tester bar names the card by its number on the UAT page", () => {
  it("says the page's number of a carried card after a card that waits, and the run's count beside it", async () => {
    vi.mocked(getUatGuide).mockImplementation(async (_slug: string, v: string) =>
      v === "0.8.2" ? guide(v, ["Uzávierka DPH", "Banka"]) : guide(v, ["Spárovanie platby", "Už zelená"]),
    );
    vi.mocked(getUatChecks).mockImplementation(async (_customer: string, v: string) =>
      v === "0.8.2"
        ? progress(v, ["Uzávierka DPH", "Banka"], { Banka: "Teraz sa nedá — banka nie je napojená." })
        : progress(v, ["Spárovanie platby"]),
    );
    skusac.getSkusacRun.mockResolvedValue(RUN);

    render(
      <UatCards
        appName="NEX DualBook"
        byTicket={false}
        slug="nex-dualbook"
        rows={[ROW]}
        tester={false}
        onAccept={vi.fn()}
        onProd={vi.fn()}
      />,
    );

    expect(
      await screen.findByText("Skúša kartu 3. „Spárovanie platby“ — 2. z 2 v tomto behu."),
    ).toBeInTheDocument();
  });

  it("keeps the run's own count when the page does not know the card", () => {
    expect(runSummary(RUN, () => undefined)).toBe("Skúša kartu „Spárovanie platby“ (2 z 2).");
    expect(runSummary(RUN)).toBe("Skúša kartu „Spárovanie platby“ (2 z 2).");
  });
});
