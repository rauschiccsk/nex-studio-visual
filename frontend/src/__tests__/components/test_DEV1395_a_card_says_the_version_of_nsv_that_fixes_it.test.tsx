/**
 * DEV-1395 — a card for a new version of NEX Studio Visual says which version fixes it, once its fault's ticket carries
 * the label „Verzia: NEX Studio Visual X.Y.Z“, and changes by itself once this cockpit runs that version: Tester tries
 * it again.
 *
 * 02.01.2027 the Director: „…chcel by som, aby tiket na chybu NSV by sa zmenil v momente, keď už začneš pracovať nad
 * daným tiketom s informáciou, v ktorej verzie bude problém odstránený, taktiež zmeniť kartu, keď nová verzia bude
 * vydaná.“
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
import { cardState, cockpitFixSaid, stateCounts } from "@/lib/uatCards";
import { getUatChecks, getUatGuide } from "@/services/api/deploy";
import type { DeployMatrixRow, SkusacResult, SkusacRun, UatGuide, UatProgress } from "@/types/deploy";
import { asTheServerAnswers, type RunWithoutLeft } from "@/__tests__/skusacRunAnswer";

const TAKEN_CARD = "Posledný schválený člen vedenia";
const DATA_CARD = "Zápis krstu";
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

describe("the version of NEX Studio Visual that fixes a card", () => {
  it("says three things: no version yet, a version to come, a version that runs", () => {
    expect(cockpitFixSaid({ cockpit_fix: null })).toBe("Verzia NEX Studio Visual s opravou ešte nie je určená.");
    expect(cockpitFixSaid({ cockpit_fix: { version: "6.20.0", released: false } })).toBe(
      "Oprava vyjde v NEX Studio Visual 6.20.0.",
    );
    expect(cockpitFixSaid({ cockpit_fix: { version: "6.20.0", released: true } })).toBe(
      "Opravené v NEX Studio Visual 6.20.0 — spusti Testera znova, kartu už vyskúša.",
    );
  });

  it("is a state of its own once the version runs — counted apart, not as waiting for the fix", () => {
    const fixed = run({ results: [result({ cockpit_fix: { version: "6.20.0", released: true } }), DATA] });
    const coming = run({ results: [result({ cockpit_fix: { version: "6.20.0", released: false } }), DATA] });

    expect(cardState(undefined, undefined, fixed, "0.4.0", TAKEN_CARD)).toBe("cockpit_fixed");
    expect(cardState(undefined, undefined, coming, "0.4.0", TAKEN_CARD)).toBe("for_cockpit");
    expect(cardState(undefined, undefined, run(), "0.4.0", TAKEN_CARD)).toBe("for_cockpit");
    expect(stateCounts(["cockpit_fixed", "for_cockpit", "human"])).toBe(
      "Pre človeka 1 · Na opravu v NEX Studio Visual 1 · Opravené v NEX Studio Visual 1",
    );
  });

  it("opened, a card whose fix is to come says the version", async () => {
    skusac.getSkusacRun.mockResolvedValue(
      run({ results: [result({ cockpit_fix: { version: "6.20.0", released: false } }), DATA] }),
    );
    render(page());

    await waitFor(() => expect(badge(TAKEN_CARD)).toHaveTextContent("Na opravu v NEX Studio Visual"));
    fireEvent.click(badge(TAKEN_CARD));
    expect(screen.getByText("Oprava vyjde v NEX Studio Visual 6.20.0.")).toBeInTheDocument();
    expect(
      screen.getByText(
        `Tester UAT ju zatiaľ vyskúšať nevie — na opravu v novej verzii NEX Studio Visual: ${TAKEN_SAID}`,
      ),
    ).toBeInTheDocument();
  });

  it("opened, a card whose fix runs says it is fixed and Tester tries it again", async () => {
    skusac.getSkusacRun.mockResolvedValue(
      run({ results: [result({ cockpit_fix: { version: "6.20.0", released: true } }), DATA] }),
    );
    render(page());

    await waitFor(() => expect(badge(TAKEN_CARD)).toHaveTextContent("Opravené v NEX Studio Visual"));
    expect(badge(TAKEN_CARD)).not.toHaveTextContent("Na opravu");
    fireEvent.click(badge(TAKEN_CARD));
    expect(
      screen.getByText("Opravené v NEX Studio Visual 6.20.0 — spusti Testera znova, kartu už vyskúša."),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        `Tester UAT ju v poslednom behu vyskúšať nevedel — na opravu v novej verzii NEX Studio Visual: ${TAKEN_SAID}`,
      ),
    ).toBeInTheDocument();
  });

  it("a card for a person says nothing of NEX Studio Visual", async () => {
    skusac.getSkusacRun.mockResolvedValue(run());
    render(page());

    await waitFor(() => expect(badge(DATA_CARD)).toHaveTextContent("Pre človeka"));
    fireEvent.click(badge(DATA_CARD));
    expect(screen.queryByText(/Verzia NEX Studio Visual s opravou/)).not.toBeInTheDocument();
    fireEvent.click(badge(TAKEN_CARD));
    expect(screen.getByText("Verzia NEX Studio Visual s opravou ešte nie je určená.")).toBeInTheDocument();
  });
});
