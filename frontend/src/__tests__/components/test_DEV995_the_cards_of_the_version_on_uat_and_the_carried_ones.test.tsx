/**
 * DEV-995 — the UAT test shows the cards of the version on UAT, numbered from 1, then the cards of the earlier versions
 * the server says were carried into it (not green when it came): each with its version, waiting to be tried again, its
 * earlier result kept as its history; Tester UAT, which runs the version on UAT, tries them too.
 * DEV-993 — every row in the colour of its state, with its sign before the title.
 *
 * 29.12.2026 the Director: „Karty sú rozbité podľa verzie, ja nevidím v tom veľký zmyseľ … Ak po automatickom testovaní
 * zostanú nejaké nezelené karty, tie treba prenášať do ďaľšej verzie. Vždy ukazáť len karty poslednej nasadenej verzie.
 * Pre každú verziu chcem číslovať testovacie karty od 1.“ — „Chcel by som aby celý riadok mal príslušnú farbu v akom
 * stave sa nachádza. Okrem toho chcel by som malé ikonky pred tiež intuitívne ukazujú stav danej karty…“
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
import { CARD_ICONS, CARD_ROWS } from "@/lib/uatCards";
import { getUatChecks, getUatGuide } from "@/services/api/deploy";
import type { DeployMatrixRow, UatGuide, UatProgress } from "@/types/deploy";
import { asTheServerAnswers, type RunWithoutLeft } from "@/__tests__/skusacRunAnswer";

const DETAIL = "Detail faktúry v Chrome 109";
const ISDOC = "Objednávkový kód z ISDOC";
const EXPORT = "Export do CSV";
const SEARCH = "Rýchlejšie hľadanie";

const ROW = {
  customer_id: "c1",
  customer_name: "MÁGERSTAV",
  uat_url: "https://uat-magerstav-inbox.icc.sk",
  uat_version: "0.3.0",
  uat_versions_to_test: ["0.2.0", "0.3.0"],
} as unknown as DeployMatrixRow;

function guide(version: string, titles: string[]): UatGuide {
  return {
    version_number: version,
    source: "guide",
    sections: titles.map((title) => ({ title, steps: ["Skús."], expected: ["Funguje."] })),
    nothing_to_test: null,
    changes: [],
    logins: [],
  } as unknown as UatGuide;
}

const GUIDES: Record<string, UatGuide> = {
  "0.2.0": guide("0.2.0", [DETAIL, ISDOC]),
  "0.3.0": guide("0.3.0", [EXPORT, SEARCH]),
};

/** What the server says: of 0.2.0 only ISDOC was carried (DETAIL was green when 0.3.0 came); it did not work then. */
const PROGRESS: Record<string, UatProgress> = {
  "0.2.0": {
    version_number: "0.2.0",
    items: [ISDOC],
    checks: [],
    previous: [
      { item: ISDOC, status: "broken", note: "Kód chýba.", checked_by: "Mária", updated_at: "2026-12-28T10:00:00Z" },
    ],
    tested: 0,
    total: 1,
    untested: [ISDOC],
    broken: [],
    waiting: {},
  } as unknown as UatProgress,
  "0.3.0": {
    version_number: "0.3.0",
    items: [EXPORT, SEARCH],
    checks: [
      { item: EXPORT, status: "tested", note: null, checked_by: "Mária", updated_at: "2026-12-29T10:00:00Z" },
      { item: SEARCH, status: "broken", note: "Pomalé.", checked_by: "Mária", updated_at: "2026-12-29T10:00:00Z" },
    ],
    tested: 1,
    total: 2,
    untested: [],
    broken: [SEARCH],
    waiting: {},
  } as unknown as UatProgress,
};

function cards() {
  return render(
    <MemoryRouter>
      <UatCards appName="NEX Inbox" byTicket={false} slug="nex-inbox" rows={[ROW]} onAccept={vi.fn()} onProd={vi.fn()} />
    </MemoryRouter>,
  );
}

const rows = () => within(screen.getByRole("list", { name: "Karty skúšky verzie 0.3.0" })).getAllByRole("listitem");

beforeEach(() => {
  skusac.getSkusacRun.mockReset().mockResolvedValue(null);
  vi.mocked(getUatGuide)
    .mockReset()
    .mockImplementation((_slug, version) => Promise.resolve(GUIDES[version] as UatGuide));
  vi.mocked(getUatChecks)
    .mockReset()
    .mockImplementation((_c, version) => Promise.resolve(PROGRESS[version] as UatProgress));
  window.localStorage.clear();
  window.sessionStorage.clear();
});

describe("the cards of the version on UAT and the carried ones (DEV-995)", () => {
  it("numbers the version's own cards from 1 and puts only the carried cards of the earlier version after them", async () => {
    cards();

    await screen.findByRole("button", { name: new RegExp(ISDOC) });
    expect(screen.getAllByRole("button", { expanded: false }).map((b) => b.textContent)).toEqual([
      `✅1. ${EXPORT}Vyskúšané`,
      `❌2. ${SEARCH}Nefunguje`,
      `⏳3. ${ISDOC}z verzie 0.2.0Čaká`,
    ]);
    expect(screen.queryByRole("button", { name: new RegExp(DETAIL) })).not.toBeInTheDocument();
    expect(screen.getByText("Vyskúšané 1 · Nefunguje 1 · Čaká 1")).toBeInTheDocument();
  });

  it("a carried card waits and keeps what was found before the version came as its history", async () => {
    cards();

    const button = await screen.findByRole("button", { name: new RegExp(ISDOC) });
    fireEvent.click(button);

    expect(
      within(button.closest("li") as HTMLElement).getByText(
        /^Predošlý výsledok, pred nasadením verzie 0\.3\.0: Nefunguje — Kód chýba \(zapísal Mária .+\)\. Nová verzia ju mohla zmeniť — skúša sa znova\.$/,
      ),
    ).toBeInTheDocument();
  });

  it("Tester's run of the version on UAT gives a carried card its state", async () => {
    // A partial answer — what the page reads of it, ``left`` as the server gives it (DEV-1092).
    skusac.getSkusacRun.mockResolvedValue(asTheServerAnswers({
      id: "r1",
      version_number: "0.3.0",
      status: "running",
      current: ISDOC,
      cards: [EXPORT, SEARCH, ISDOC],
      results: [],
      steps: [],
    } as unknown as RunWithoutLeft));
    cards();

    expect(await screen.findByRole("button", { name: new RegExp(`${ISDOC}z verzie 0.2.0Skúša Tester`) })).toBeVisible();
  });
});

describe("every row in the colour of its state, its sign before the title (DEV-993)", () => {
  it("colours the whole row and signs it by the state it is in", async () => {
    cards();

    await screen.findByRole("button", { name: new RegExp(ISDOC) });
    expect(rows().map((li) => li.getAttribute("data-state"))).toEqual(["tested", "broken", "open"]);
    for (const li of rows()) {
      const state = li.getAttribute("data-state") as keyof typeof CARD_ROWS;
      for (const cls of CARD_ROWS[state].split(" ")) expect(li).toHaveClass(cls);
      expect(within(li).getByRole("button").textContent?.startsWith(CARD_ICONS[state])).toBe(true);
    }
    expect(new Set(Object.values(CARD_ICONS)).size).toBe(Object.keys(CARD_ICONS).length);
  });
});
