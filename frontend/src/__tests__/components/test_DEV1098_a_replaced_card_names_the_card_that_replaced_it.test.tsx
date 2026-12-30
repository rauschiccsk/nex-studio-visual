/**
 * DEV-1098, changed by DEV-1124 — a card a newer version replaced is not on the UAT page at all (the server leaves it
 * out of the cards to try); the card that replaced it says which older card it replaces.
 *
 * 30.12.2026, NEX Finance 0.7.1 at MÁGERSTAV: cards 13 and 14 said only „nahradená zmenou … — skúša sa tá“ and went on
 * waiting although the cards of 0.7.1 that replaced them worked (DEV-1098: they named the card that replaced them).
 * 30.12.2026, NEX DualBook 0.8.3 at ICC s.r.o.: 25 replaced cards stood yellow „Teraz sa nedá“. The Director: „Ak
 * neskúšajú a ani sa nedá potom aký zmyseľ je v tom, že dávame ich do zoznamu?“ — on the proposal: „Súhlasím“.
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

const OLD = "Obrátené poradie dátumov v Archíve";
const NEW = "Obrátené poradie dátumov v Archíve filtruje podľa Od";
const SENTENCE = "Veta o obrátenom poradí dátumov v Archíve";
const OTHER = "Začiatok evidencie sa nastaví sám";

const ROW = {
  customer_id: "c1",
  customer_name: "MÁGERSTAV",
  uat_url: "https://uat-mager-finance.icc.sk",
  uat_version: "0.7.1",
  uat_versions_to_test: ["0.7.0", "0.7.1"],
} as unknown as DeployMatrixRow;

function guide(version: string, titles: string[], replaces: Record<string, { title: string; version: string }[]> = {}) {
  return {
    version_number: version,
    source: "guide",
    sections: titles.map((title) => ({ title, steps: ["Skús."], expected: ["Funguje."], replaces: replaces[title] ?? [] })),
    nothing_to_test: null,
    changes: [],
    logins: [],
  } as unknown as UatGuide;
}

const GUIDES: Record<string, UatGuide> = {
  "0.7.0": guide("0.7.0", [OTHER, OLD]),
  "0.7.1": guide("0.7.1", [SENTENCE, NEW], { [NEW]: [{ title: OLD, version: "0.7.0" }] }),
};

function progress(version: string, items: string[]): UatProgress {
  return {
    version_number: version,
    items,
    checks: [],
    previous: [],
    tested: 0,
    total: items.length,
    untested: items,
    broken: [],
    waiting: {},
    at_deploy: [],
  } as unknown as UatProgress;
}

// The server leaves the replaced card out of the cards to try (uat_checks.progress, DEV-1124).
const PROGRESS: Record<string, UatProgress> = {
  "0.7.0": progress("0.7.0", [OTHER]),
  "0.7.1": progress("0.7.1", [SENTENCE, NEW]),
};

function cards() {
  return render(
    <MemoryRouter>
      <UatCards appName="NEX Finance" byTicket={false} slug="nex-finance" rows={[ROW]} onAccept={vi.fn()} onProd={vi.fn()} />
    </MemoryRouter>,
  );
}

async function opened(title: string) {
  const button = await screen.findByRole("button", { name: new RegExp(`\\d+\\. ${title}(z verzie|$|[^ ])`) });
  fireEvent.click(button);
  return within(button.closest("li") as HTMLElement);
}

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

describe("a replaced card is not on the page; the card that replaced it says which (DEV-1098, DEV-1124)", () => {
  it("lists the cards to try without the replaced one", async () => {
    cards();

    await screen.findByRole("button", { name: /3\. Začiatok evidencie sa nastaví sám/ });
    expect(screen.queryByRole("button", { name: new RegExp(`\\d+\\. ${OLD}z verzie`) })).not.toBeInTheDocument();
    expect(screen.getAllByRole("listitem")).toHaveLength(3);
  });

  it("the card that replaced it names the older card and its version", async () => {
    cards();

    const card = await opened(NEW);

    expect(card.getByText(`Nahrádza kartu „${OLD}“ z verzie 0.7.0 — tá sa už neskúša.`)).toBeInTheDocument();
  });
});
