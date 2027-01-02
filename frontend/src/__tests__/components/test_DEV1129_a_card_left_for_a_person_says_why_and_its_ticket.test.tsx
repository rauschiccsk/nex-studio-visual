/**
 * DEV-1129 — a card Tester UAT left for a person says on the UAT page the kind of its reason, and when its test data
 * or file is missing, the ticket „Chýba príprava v UAT“ it filed in the project's Plane — or why there is none.
 *
 * 30.12.2026 Tester left 60 cards „Pre človeka“, most for data UAT lacked, and the reason stayed in the result's text
 * only. Director: „Poďme analyzovať čo máme a ideme implementovať pretože čas ide a my nejako stojíme na mieste.“
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

const { skusac, api } = vi.hoisted(() => ({
  skusac: {
    getSkusacRun: vi.fn(),
    startSkusac: vi.fn(),
    stopSkusac: vi.fn(),
    skusacScreenshotPath: (id: string) => `/skusac/results/${id}/screenshot`,
  },
  api: { fetchBlob: vi.fn() },
}));
vi.mock("@/services/api/skusac", () => skusac);
vi.mock("@/services/api", () => api);
vi.mock("@/services/api/deploy", () => ({ getUatGuide: vi.fn(), getUatChecks: vi.fn(), setUatCheck: vi.fn() }));

import UatCards from "@/components/deploy/UatCards";
import { getUatChecks, getUatGuide } from "@/services/api/deploy";
import type { DeployMatrixRow, SkusacResult, SkusacRun, UatGuide, UatProgress } from "@/types/deploy";
import { asTheServerAnswers } from "@/__tests__/skusacRunAnswer";

const DATA_CARD = "Uzávierka DPH za skončené obdobie";
const PHONE_CARD = "Overenie cez SMS";

const MAGER = {
  customer_id: "mager",
  customer_name: "MÁGERSTAV s.r.o.",
  uat_version: "0.8.2",
  uat_versions_to_test: ["0.8.2"],
} as unknown as DeployMatrixRow;

const GUIDE = {
  version_number: "0.8.2",
  source: "guide",
  sections: [
    { title: DATA_CARD, steps: ["Otvor Uzávierky DPH."], expected: ["Obdobie je uzavreté."] },
    { title: PHONE_CARD, steps: ["Prihlás sa."], expected: ["Príde SMS."] },
  ],
  nothing_to_test: null,
  changes: [],
  logins: [],
} as unknown as UatGuide;

const PROGRESS = {
  version_number: "0.8.2",
  items: [DATA_CARD, PHONE_CARD],
  checks: [],
  tested: 0,
  total: 2,
  untested: [DATA_CARD, PHONE_CARD],
  broken: [],
} as unknown as UatProgress;

function result(over: Partial<SkusacResult>): SkusacResult {
  return {
    id: "res-1",
    item: DATA_CARD,
    outcome: "human",
    said: "V UAT nie je skončené obdobie DPH.",
    quote: null,
    url: null,
    has_screenshot: false,
    steps: 3,
    seconds: 20,
    ticket: null,
    ticket_error: null,
    for_cockpit: false,
    reason_said: null,
    created_at: "2026-12-30T16:12:00Z",
    ...over,
  };
}

function run(results: SkusacResult[]): SkusacRun {
  return asTheServerAnswers({
    id: "run-1",
    customer_id: "mager",
    version_number: "0.8.2",
    status: "done",
    cards: [DATA_CARD, PHONE_CARD],
    current: null,
    started_by: "Manažér",
    error: null,
    created_at: "2026-12-30T16:00:00Z",
    started_at: "2026-12-30T16:00:01Z",
    finished_at: "2026-12-30T16:20:00Z",
    steps: [],
    results,
    come_backs: [],
  });
}

const page = () => (
  <UatCards
    appName="NEX DualBook"
    byTicket={false}
    slug="nex-dualbook"
    rows={[MAGER]}
    tester={false}
    onAccept={vi.fn()}
    onProd={vi.fn()}
  />
);

const badge = (title: string) => screen.getByRole("button", { name: new RegExp(title) });

beforeEach(() => {
  Object.values(skusac).forEach((f) => typeof f === "function" && "mockReset" in f && f.mockReset());
  vi.mocked(getUatGuide).mockReset().mockResolvedValue(GUIDE);
  vi.mocked(getUatChecks).mockReset().mockResolvedValue(PROGRESS);
  window.sessionStorage.clear();
});

describe("a card Tester UAT left for a person", () => {
  it("says the kind of its reason and the ticket „Chýba príprava v UAT“ its missing data filed", async () => {
    skusac.getSkusacRun.mockResolvedValue(
      run([
        result({ reason_said: "chýbajú údaje či súbor", ticket: "NDB-41" }),
        result({
          id: "res-2",
          item: PHONE_CARD,
          said: "Treba telefón.",
          reason_said: "chýba zariadenie",
        }),
      ]),
    );
    render(page());

    await waitFor(() => expect(badge(DATA_CARD)).toHaveTextContent("Pre človeka"));
    fireEvent.click(badge(DATA_CARD));
    expect(
      screen.getByText("Tester UAT ju vyskúšať nevie — chýbajú údaje či súbor: V UAT nie je skončené obdobie DPH."),
    ).toBeInTheDocument();
    expect(screen.getByText("Tiket NDB-41 je v Plane tiketoch projektu.")).toBeInTheDocument();

    fireEvent.click(badge(PHONE_CARD));
    expect(screen.getByText("Tester UAT ju vyskúšať nevie — chýba zariadenie: Treba telefón.")).toBeInTheDocument();
    expect(screen.getAllByText(/je v Plane tiketoch projektu\./)).toHaveLength(1);
  });

  it("says why the ticket of its missing data was not filed", async () => {
    skusac.getSkusacRun.mockResolvedValue(
      run([
        result({
          reason_said: "chýbajú údaje či súbor",
          ticket_error: "Tiket nie je — beh už nemá Manažéra, v mene ktorého by sa založil.",
        }),
      ]),
    );
    render(page());

    await waitFor(() => expect(badge(DATA_CARD)).toHaveTextContent("Pre človeka"));
    fireEvent.click(badge(DATA_CARD));
    expect(
      screen.getByText("Tiket nie je — beh už nemá Manažéra, v mene ktorého by sa založil."),
    ).toBeInTheDocument();
  });
});
