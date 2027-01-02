/**
 * DEV-1385 — a card Tester UAT cannot try for a fault of NEX Studio Visual itself (its tool, or a card that took its
 * own account the way in) is not „Pre človeka“: no person tries it, a new version of NEX Studio Visual fixes it.
 *
 * 02.01.2027 the Director: „…nepíšme, že karta je pre človeka, ale niečo také, že pre opravu v novej verzii.“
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
vi.mock("@/services/api/deploy", () => ({
  getUatGuide: vi.fn(),
  getUatChecks: vi.fn(),
  setUatCheck: vi.fn(),
}));

import UatCards from "@/components/deploy/UatCards";
import { runSummary } from "@/lib/skusac";
import { cardState, stateCounts } from "@/lib/uatCards";
import { getUatChecks, getUatGuide } from "@/services/api/deploy";
import type { DeployMatrixRow, SkusacResult, SkusacRun, UatGuide, UatProgress } from "@/types/deploy";
import { asTheServerAnswers, type RunWithoutLeft } from "@/__tests__/skusacRunAnswer";

const TAKEN_CARD = "Posledný schválený člen vedenia";
const DATA_CARD = "Zápis krstu";
const GIVE_BACK = "Návrat prístupu kontu Testera";
const TAKEN_SAID =
  "Karta vzala Testerovi prístup ku kontu skusac-orthodox-register-pouzivatel — prihlásenie neprešlo. Tester ju preto " +
  "zatiaľ vyskúšať nevie; je to na opravu v novej verzii NEX Studio Visual.";

const MAGER = {
  customer_id: "mager",
  customer_name: "Farnosť",
  uat_version: "0.4.0",
  uat_versions_to_test: ["0.4.0"],
} as unknown as DeployMatrixRow;

const GUIDE = {
  version_number: "0.4.0",
  source: "guide",
  sections: [
    {
      title: TAKEN_CARD,
      steps: ["Vyraď člena."],
      expected: ["Posledného vyradiť nedá."],
    },
    {
      title: DATA_CARD,
      steps: ["Zapíš krst."],
      expected: ["Zápis je v matrike."],
    },
  ],
  nothing_to_test: null,
  changes: [],
  logins: [],
} as unknown as UatGuide;

const PROGRESS = {
  version_number: "0.4.0",
  items: [TAKEN_CARD, DATA_CARD],
  checks: [],
  tested: 0,
  total: 2,
  untested: [TAKEN_CARD, DATA_CARD],
  broken: [],
} as unknown as UatProgress;

function result(over: Partial<SkusacResult>): SkusacResult {
  return {
    id: "res-1",
    item: TAKEN_CARD,
    outcome: "human",
    said: TAKEN_SAID,
    quote: null,
    url: null,
    has_screenshot: false,
    steps: 3,
    seconds: 20,
    ticket: null,
    ticket_error: null,
    for_cockpit: true,
    reason_said: "na opravu v novej verzii NEX Studio Visual",
    created_at: "2027-01-02T08:47:00Z",
    ...over,
  };
}

const DATA = result({
  id: "res-2",
  item: DATA_CARD,
  said: "V UAT nie je matrika.",
  for_cockpit: false,
  reason_said: "chýbajú údaje či súbor",
});

function run(over: Partial<RunWithoutLeft> = {}): SkusacRun {
  return asTheServerAnswers({
    id: "run-1",
    customer_id: "mager",
    version_number: "0.4.0",
    status: "done",
    cards: [TAKEN_CARD, DATA_CARD],
    current: null,
    started_by: "Manažér",
    error: null,
    created_at: "2027-01-02T08:00:00Z",
    started_at: "2027-01-02T08:00:01Z",
    finished_at: "2027-01-02T08:55:00Z",
    steps: [],
    results: [result({}), DATA],
    come_backs: [],
    ...over,
  });
}

const page = () => (
  <UatCards
    appName="Orthodox Register"
    byTicket={false}
    slug="orthodox-register"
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

describe("a card for a new version of NEX Studio Visual", () => {
  it("is its own state, apart from a card for a person", () => {
    expect(cardState(undefined, undefined, run(), "0.4.0", TAKEN_CARD)).toBe("for_cockpit");
    expect(cardState(undefined, undefined, run(), "0.4.0", DATA_CARD)).toBe("human");
    expect(stateCounts(["for_cockpit", "human", "open"])).toBe(
      "Pre človeka 1 · Na opravu v NEX Studio Visual 1 · Čaká 1",
    );
  });

  it("is counted apart in the run's sentence, the name of NEX Studio Visual as it is written", () => {
    // the moment is in the local time of the machine — the counts are what this says
    expect(runSummary(run())).toMatch(
      /^Hotovo 02\.01\.2027 \d\d:55: pre človeka 1 · na opravu v NEX Studio Visual 1\.$/,
    );
  });

  it("opened, says Tester cannot try it yet and why, in the backend's words", async () => {
    skusac.getSkusacRun.mockResolvedValue(run());
    render(page());

    await waitFor(() => expect(badge(TAKEN_CARD)).toHaveTextContent("Na opravu v NEX Studio Visual"));
    expect(badge(TAKEN_CARD)).not.toHaveTextContent("Pre človeka");
    expect(badge(DATA_CARD)).toHaveTextContent("Pre človeka");
    fireEvent.click(badge(TAKEN_CARD));
    expect(
      screen.getByText(
        `Tester UAT ju zatiaľ vyskúšať nevie — na opravu v novej verzii NEX Studio Visual: ${TAKEN_SAID}`,
      ),
    ).toBeInTheDocument();
  });
});

describe("the turn that gives Tester's account the way in back", () => {
  it("is said by its name between the cards — never as a card of the run", () => {
    const giving = run({
      status: "running",
      current: GIVE_BACK,
      results: [result({})],
      finished_at: null,
    });
    expect(runSummary(giving)).toBe(`${GIVE_BACK} — potom Tester pokračuje v kartách.`);
    expect(cardState(undefined, undefined, giving, "0.4.0", DATA_CARD)).toBe("open");
  });
});
