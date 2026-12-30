/**
 * DEV-1124 — the UAT page lists only the cards to try now: a card the server does not name to try (replaced by a newer
 * version) is not there, a card tried at the deployment to PROD stands in a grey part at the end — numbered on, with no
 * buttons, not in the count — and „Akceptovať“ of a version tried through follows the server's sentence (DEV-1130).
 *
 * 30.12.2026, NEX DualBook 0.8.3 at ICC s.r.o.: 26 cards „Teraz sa nedá“ that nobody tries and nobody can do anything
 * with. The Director: „Ak neskúšajú a ani sa nedá potom aký zmyseľ je v tom, že dávame ich do zoznamu?“ — on the
 * proposal: „Súhlasím“.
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

import UatCards, { AT_DEPLOY_APART } from "@/components/deploy/UatCards";
import { getUatChecks, getUatGuide } from "@/services/api/deploy";
import type { DeployMatrixRow, UatGuide, UatProgress } from "@/types/deploy";

const PLAIN = "Cenový strop je v eurách";
const REPLACED = "Správa sa otvorí";
const AT_DEPLOY = "Interval sťahovania pošty sa preniesol";

const ROW = {
  customer_id: "icc",
  customer_name: "ICC s.r.o.",
  uat_url: "https://uat-icc-dualbook.icc.sk",
  uat_version: "0.8.3",
  uat_versions_to_test: ["0.8.3"],
  accepted_versions: [],
} as unknown as DeployMatrixRow;

const GUIDE = {
  version_number: "0.8.3",
  source: "guide",
  sections: [
    { title: PLAIN, steps: ["Otvor cenník."], expected: ["Strop je v eurách."] },
    { title: REPLACED, steps: ["Otvor Správu."], expected: ["Otvorí sa."] },
    { title: AT_DEPLOY, steps: ["Pred nasadením nastav interval."], expected: ["Po nasadení ostal."], at_deploy: true },
  ],
  nothing_to_test: null,
  changes: [],
  logins: [],
} as unknown as UatGuide;

function progress(over: Partial<UatProgress> = {}): UatProgress {
  return {
    version_number: "0.8.3",
    items: [PLAIN],
    checks: [],
    previous: [],
    tested: 0,
    total: 1,
    untested: [PLAIN],
    broken: [],
    waiting: {},
    at_deploy: [AT_DEPLOY],
    ...over,
  } as unknown as UatProgress;
}

const TESTED = { item: PLAIN, status: "tested", note: null, checked_by: "Manažér", updated_at: "2026-12-30T10:00:00Z" };

function cards(row: DeployMatrixRow = ROW) {
  return render(
    <MemoryRouter>
      <UatCards appName="NEX DualBook" byTicket={false} slug="nex-dualbook" rows={[row]} onAccept={vi.fn()} onProd={vi.fn()} />
    </MemoryRouter>,
  );
}

const mainList = () => screen.getByRole("list", { name: "Karty skúšky verzie 0.8.3" });
const greyList = () => screen.getByRole("list", { name: "Karty skúšané pri nasadení na PROD" });
const titlesIn = (list: HTMLElement) =>
  within(list)
    .getAllByRole("heading")
    .map((h) => h.textContent);

beforeEach(() => {
  skusac.getSkusacRun.mockReset().mockResolvedValue(null);
  vi.mocked(getUatGuide).mockReset().mockResolvedValue(GUIDE);
  vi.mocked(getUatChecks).mockReset().mockResolvedValue(progress());
  window.localStorage.clear();
  window.sessionStorage.clear();
});

describe("the UAT list holds only the cards to try now (DEV-1124)", () => {
  it("leaves out the card the server does not name to try and puts the one tried at the deployment apart, in grey", async () => {
    cards();

    await screen.findByText("Čaká 1");
    expect(titlesIn(mainList())).toEqual([`⏳1. ${PLAIN}Čaká`]);
    expect(titlesIn(greyList())).toEqual([`🚀2. ${AT_DEPLOY}Pri nasadení do PROD`]);
    expect(screen.getByText(AT_DEPLOY_APART)).toBeInTheDocument();
    expect(screen.queryByText(new RegExp(REPLACED))).not.toBeInTheDocument();
  });

  it("a card tried at the deployment has nothing to record in UAT", async () => {
    cards();

    fireEvent.click(await within(await screen.findByRole("list", { name: /pri nasadení/ })).findByRole("button"));

    const card = within(greyList());
    expect(card.getByText("Skúša sa pri nasadení na PROD — tu v UAT sa nezapisuje.")).toBeInTheDocument();
    expect(card.queryByRole("checkbox")).not.toBeInTheDocument();
    expect(card.queryByRole("button", { name: "Nefunguje" })).not.toBeInTheDocument();
  });

  it("before the server names the cards, the guide's card tried at the deployment already stands apart", async () => {
    vi.mocked(getUatChecks).mockReset().mockReturnValue(new Promise(() => {}));
    cards();

    await screen.findByRole("list", { name: /pri nasadení/ });
    expect(titlesIn(greyList())).toEqual([`🚀3. ${AT_DEPLOY}Pri nasadení do PROD`]);
    expect(within(mainList()).queryByText(new RegExp(AT_DEPLOY))).not.toBeInTheDocument();
  });

  it("everything to try is green: „Akceptovať“ goes, unless the server still says why not", async () => {
    vi.mocked(getUatChecks).mockResolvedValue(progress({ checks: [TESTED], tested: 1, untested: [] } as Partial<UatProgress>));
    const { unmount } = cards();

    const accept = await screen.findByRole("button", { name: /Akceptovať — 0\.8\.3/ });
    expect(accept).toBeEnabled();
    unmount();

    const why = "Akceptovať sa dá, až keď sú v UAT všetky karty vyskúšané — zostáva 1 z 1: neotestované 1.";
    cards({ ...ROW, acceptance_refusal: why } as DeployMatrixRow);
    const greyed = await screen.findByRole("button", { name: /Akceptovať — 0\.8\.3/ });
    expect(greyed).toBeDisabled();
    expect(greyed).toHaveAttribute("title", why);
  });
});
