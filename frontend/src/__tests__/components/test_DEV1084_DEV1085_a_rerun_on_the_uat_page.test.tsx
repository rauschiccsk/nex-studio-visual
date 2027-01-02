/**
 * DEV-1084, DEV-1085 — on the UAT page, while Tester UAT runs the cards again: the card it tries is marked over its
 * earlier result, the cards it has yet to try wait, and a card a person marked „Vyskúšané“ (the run leaves it) stays
 * green. An opened card that waits says what it had as its earlier result, not as its result.
 *
 * 29.12.2026 the Director: „Nevidím ktorú kartu agent práve robí, dá sa to zistiť len z textu hore.“ — „Bolo by dobre
 * pri opakovanom teste najprv vynulovať (odstrániť farebné označenie) kariet a nastaviť stav na "čaká"…“
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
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
vi.mock("@/services/api/deploy", () => ({ getUatGuide: vi.fn(), getUatChecks: vi.fn(), setUatCheck: vi.fn() }));

import UatCards from "@/components/deploy/UatCards";
import { getUatChecks, getUatGuide } from "@/services/api/deploy";
import type { DeployMatrixRow, UatGuide, UatProgress } from "@/types/deploy";
import { asTheServerAnswers, type RunWithoutLeft } from "@/__tests__/skusacRunAnswer";

const EXPORT = "Export do CSV";
const SEARCH = "Rýchlejšie hľadanie";
const PRINT = "Tlač faktúry";

const ROW = {
  customer_id: "c1",
  customer_name: "MÁGERSTAV",
  uat_url: "https://uat-magerstav-inbox.icc.sk",
  uat_version: "0.3.0",
  uat_versions_to_test: ["0.3.0"],
} as unknown as DeployMatrixRow;

const GUIDE = {
  version_number: "0.3.0",
  source: "guide",
  sections: [EXPORT, SEARCH, PRINT].map((title) => ({ title, steps: ["Skús."], expected: ["Funguje."] })),
  nothing_to_test: null,
  changes: [],
  logins: [],
} as unknown as UatGuide;

/** An earlier run of Tester found EXPORT working and SEARCH broken; a person tried PRINT and marked it green. */
const PROGRESS = {
  version_number: "0.3.0",
  items: [EXPORT, SEARCH, PRINT],
  checks: [
    { item: EXPORT, status: "tested", note: "Súbor sa stiahol.", checked_by: "Tester UAT", skusac_result_id: "e",
      updated_at: "2026-12-29T12:00:00Z" },
    { item: SEARCH, status: "broken", note: "Pomalé.", checked_by: "Tester UAT", skusac_result_id: "s",
      updated_at: "2026-12-29T12:00:00Z" },
    { item: PRINT, status: "tested", note: null, checked_by: "Mária", skusac_result_id: null,
      updated_at: "2026-12-29T12:30:00Z" },
  ],
  tested: 2,
  total: 3,
  untested: [],
  broken: [SEARCH],
  waiting: {},
} as unknown as UatProgress;

/** The run again: PRINT is not among its cards — the run leaves a person's green (DEV-1085). */
const RUN: RunWithoutLeft = {
  id: "r2",
  customer_id: "c1",
  version_number: "0.3.0",
  status: "running",
  cards: [EXPORT, SEARCH],
  current: EXPORT,
  started_by: "Manažér",
  error: null,
  created_at: "2026-12-29T21:45:00Z",
  started_at: "2026-12-29T21:45:00Z",
  finished_at: null,
  steps: [],
  results: [],
  come_backs: [],
};

function cards() {
  return render(
    <MemoryRouter>
      <UatCards appName="NEX Inbox" byTicket={false} slug="nex-inbox" rows={[ROW]} onAccept={vi.fn()} onProd={vi.fn()} />
    </MemoryRouter>,
  );
}

const row = (title: string) => screen.getByRole("button", { name: new RegExp(title) }).closest("li") as HTMLElement;

beforeEach(() => {
  skusac.getSkusacRun.mockReset().mockResolvedValue(asTheServerAnswers(RUN));
  vi.mocked(getUatGuide).mockReset().mockResolvedValue(GUIDE);
  vi.mocked(getUatChecks).mockReset().mockResolvedValue(PROGRESS);
  window.localStorage.clear();
  window.sessionStorage.clear();
});

describe("a run again on the UAT page (DEV-1084, DEV-1085)", () => {
  it("marks the card it tries, lets the others wait and leaves a person's green", async () => {
    cards();

    await screen.findByRole("button", { name: new RegExp(`Skúša Tester`) });
    expect(screen.getAllByRole("button", { expanded: false }).map((b) => b.textContent)).toEqual([
      `🔄1. ${EXPORT}Skúša Tester`,
      `⏳2. ${SEARCH}Čaká`,
      `✅3. ${PRINT}Vyskúšané`,
    ]);
    expect(row(EXPORT)).toHaveAttribute("data-state", "trying");
    expect(row(SEARCH)).toHaveAttribute("data-state", "open");
    expect(screen.getByText("Vyskúšané 1 · Skúša Tester 1 · Čaká 1")).toBeInTheDocument();
  });

  it("an opened card that waits says its earlier result and that this run gives the result", async () => {
    cards();

    const button = await screen.findByRole("button", { name: new RegExp(`${SEARCH}Čaká`) });
    fireEvent.click(button);

    const card = row(SEARCH);
    expect(within(card).getByText(/^Predošlý výsledok: Nefunguje — Pomalé \(zapísal Tester UAT .+\)\.$/)).toBeInTheDocument();
    expect(within(card).getByText("Tester UAT ju v tomto behu skúša znova — výsledok dostane z neho.")).toBeInTheDocument();
    expect(within(card).queryByText(/^Nefunguje: /)).not.toBeInTheDocument();
    expect(within(card).queryByText("Ešte nikto nevyskúšal.")).not.toBeInTheDocument();
  });

  it("the card it tries says so too, with its earlier result", async () => {
    cards();

    fireEvent.click(await screen.findByRole("button", { name: new RegExp(`${EXPORT}Skúša Tester`) }));

    const card = row(EXPORT);
    expect(within(card).getByText(/^Predošlý výsledok: Vyskúšané — Súbor sa stiahol \(zapísal Tester UAT .+\)\.$/)).toBeInTheDocument();
    expect(within(card).getByText("Tester UAT túto kartu práve skúša znova.")).toBeInTheDocument();
  });

  it("when the run has a result for the card, the card shows it as its result again", async () => {
    skusac.getSkusacRun.mockResolvedValue(asTheServerAnswers({
      ...RUN,
      current: SEARCH,
      results: [{ id: "n", item: EXPORT, outcome: "tested", said: "Ok.", quote: null, url: null, has_screenshot: false,
        steps: 3, seconds: 40, ticket: null, ticket_error: null, for_cockpit: false, created_at: "2026-12-29T21:50:00Z" }],
    }));
    cards();

    await screen.findByRole("button", { name: new RegExp(`${SEARCH}Skúša Tester`) });
    expect(row(EXPORT)).toHaveAttribute("data-state", "tested");
    fireEvent.click(screen.getByRole("button", { name: new RegExp(`${EXPORT}Vyskúšané`) }));
    expect(within(row(EXPORT)).getByText("✓ Vyskúšané")).toBeInTheDocument();
    expect(within(row(EXPORT)).queryByText(/^Predošlý výsledok/)).not.toBeInTheDocument();
  });
});

describe("a card put off on the UAT page (DEV-1088)", () => {
  it("shows that Tester comes back to it, and opened says when and what it checks then", async () => {
    const at = new Date(2026, 11, 30, 0, 5).toISOString();
    skusac.getSkusacRun.mockResolvedValue(asTheServerAnswers({ ...RUN, come_backs: [{ card: SEARCH, at, check: "Výsledky do 2 s.", times: 1 }] }));
    cards();

    const button = await screen.findByRole("button", { name: new RegExp(`${SEARCH}Tester sa vráti`) });
    expect(button.textContent).toBe(`⏰2. ${SEARCH}Tester sa vráti`);
    expect(row(SEARCH)).toHaveAttribute("data-state", "later");
    fireEvent.click(button);

    const card = row(SEARCH);
    expect(within(card).getByText(/^Predošlý výsledok: Nefunguje — Pomalé/)).toBeInTheDocument();
    expect(
      within(card).getByText("Tester UAT kartu odložil a vráti sa k nej o 00:05 — vtedy overí: Výsledky do 2 s."),
    ).toBeInTheDocument();
  });
});
