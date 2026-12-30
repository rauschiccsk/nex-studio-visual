/**
 * DEV-1098 — a carried card a newer version replaced waits, and names the card that replaced it by its number on this
 * page and what happens once that card works (the server then leaves the replaced card out).
 *
 * 30.12.2026, NEX Finance 0.7.1 at MÁGERSTAV: cards 13 and 14 said only „nahradená zmenou … — skúša sa tá“ and went on
 * waiting although the cards of 0.7.1 that replaced them worked. The Director: „súhlasím“.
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
const REASON = `nahradená zmenou „${NEW}“ verzie 0.7.1 — skúša sa tá`;

const ROW = {
  customer_id: "c1",
  customer_name: "MÁGERSTAV",
  uat_url: "https://uat-mager-finance.icc.sk",
  uat_version: "0.7.1",
  uat_versions_to_test: ["0.7.0", "0.7.1"],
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
  "0.7.0": guide("0.7.0", [OTHER, OLD]),
  "0.7.1": guide("0.7.1", [SENTENCE, NEW]),
};

function progress(version: string, items: string[], over: Partial<UatProgress> = {}): UatProgress {
  return {
    version_number: version,
    items,
    checks: [],
    previous: [],
    tested: 0,
    total: items.length,
    untested: [],
    broken: [],
    waiting: {},
    replaced_by: {},
    ...over,
  } as unknown as UatProgress;
}

const PROGRESS: Record<string, UatProgress> = {
  "0.7.0": progress("0.7.0", [OTHER, OLD], {
    untested: [OTHER],
    waiting: { [OLD]: REASON },
    replaced_by: { [OLD]: NEW },
  }),
  "0.7.1": progress("0.7.1", [SENTENCE, NEW], { untested: [SENTENCE, NEW] }),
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

describe("a replaced card names the card that replaced it (DEV-1098)", () => {
  it("says the number of the card that replaced it and that it leaves once that card works", async () => {
    cards();

    const card = await opened(OLD);

    expect(
      card.getByText(`Teraz sa nedá vyskúšať — ${REASON}. Je to karta 2 — keď bude zelená, táto karta zmizne.`),
    ).toBeInTheDocument();
  });

  it("a card waiting for another reason says only the reason", async () => {
    PROGRESS["0.7.0"] = progress("0.7.0", [OTHER, OLD], {
      waiting: { [OTHER]: "skúša sa až od 1. 1. 2027", [OLD]: REASON },
      replaced_by: { [OLD]: NEW },
    });
    cards();

    const card = await opened(OTHER);

    expect(card.getByText("Teraz sa nedá vyskúšať — skúša sa až od 1. 1. 2027.")).toBeInTheDocument();
  });
});
