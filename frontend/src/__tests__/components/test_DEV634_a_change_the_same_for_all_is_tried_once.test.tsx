/**
 * DEV-634 — on the UAT tab a change the same at every customer, tried at one customer, is said once as verified there at
 * the others — not offered to try again; only what depends on the customer is offered at each. DEV-982 — on its card.
 *
 * 05.12.2026 NEX Manager 1.8.0 at three customers: 6 of its 8 changes were the same code tried again at each. The
 * Director: „…pre ďaľšie firmy ponúkať len to čo skutočne závisí od zákazníka.“ — „Súhlasím“.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render as rtlRender, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import type { ReactElement } from "react";
import "@testing-library/jest-dom/vitest";

const { deploy } = vi.hoisted(() => ({
  deploy: { getUatGuide: vi.fn(), getUatChecks: vi.fn(), setUatCheck: vi.fn() },
}));
vi.mock("@/services/api/deploy", () => deploy);
vi.mock("@/services/api/planeTickets", () => ({ filePreparedTicketApi: vi.fn() }));

import UatCards from "@/components/deploy/UatCards";
import { acceptanceTesting } from "@/lib/uatTesting";
import type { DeployMatrixRow, UatGuide, UatProgress } from "@/types/deploy";

const SAME = "Spustená aplikácia sa otvorí na celú obrazovku";
const DEPENDS = "Pred nasadením: kód predplatného Claude pri zákazníkovi";

const GUIDE: UatGuide = {
  version_number: "1.8.0",
  source: "guide",
  sections: [
    {
      title: SAME,
      screen: "Prehľad",
      data: null,
      steps: ["Klikni Spustiť."],
      expected: ["Okno vyplní obrazovku."],
      same_for_all: true,
    },
    {
      title: DEPENDS,
      screen: "NEX Studio Visual → zákazník",
      data: null,
      steps: ["Vlož kód a ulož."],
      expected: ["Nasadenie prebehne."],
      same_for_all: false,
      customer_reason: "vlastný kód predplatného Claude",
    },
  ],
  changes: [],
  logins: [],
  addresses: [],
} as unknown as UatGuide;

const ICC = {
  customer_id: "icc",
  customer_name: "ICC s.r.o.",
  uat_url: "https://uat-icc-manager.int.isnex.eu",
  uat_version: "1.8.0",
  uat_versions_to_test: ["1.8.0"],
} as unknown as DeployMatrixRow;

function progress(status: "tested" | "broken", note: string | null = null): UatProgress {
  return {
    version_number: "1.8.0",
    items: [SAME, DEPENDS],
    checks: [
      { item: SAME, status, note, checked_by: "Z", updated_at: "2026-12-05T11:20:00Z", from_customer: "SKIT o.z." },
    ],
    tested: status === "tested" ? 1 : 0,
    total: 2,
    untested: [DEPENDS],
    broken: status === "broken" ? [SAME] : [],
  } as unknown as UatProgress;
}

function render(ui: ReactElement) {
  return rtlRender(
    <MemoryRouter initialEntries={["/uat"]}>
      <Routes>
        <Route path="/uat" element={ui} />
      </Routes>
    </MemoryRouter>,
  );
}

/** The card of a change, opened. */
async function changeItem(title: string): Promise<HTMLElement> {
  const button = await screen.findByRole("button", { name: new RegExp(title) });
  if (button.getAttribute("aria-expanded") === "false") fireEvent.click(button);
  return button.closest("li") as HTMLElement;
}

const cards = () =>
  render(
    <UatCards
      appName="NEX Inbox"
      slug="nex-manager"
      rows={[ICC]}
      byTicket={false}
      onAccept={vi.fn()}
      onProd={vi.fn()}
    />,
  );

beforeEach(() => {
  for (const fn of Object.values(deploy)) fn.mockReset();
  window.sessionStorage.clear();
  deploy.getUatGuide.mockResolvedValue(GUIDE);
});

describe("the cards at the second customer", () => {
  it("the change tried at SKIT is verified there; only the one depending on ICC is offered", async () => {
    deploy.getUatChecks.mockResolvedValue(progress("tested"));
    cards();

    expect(await screen.findByRole("button", { name: new RegExp(SAME) })).toHaveTextContent("Vyskúšané");
    const same = await changeItem(SAME);
    expect(
      await within(same).findByText("✓ Overené u SKIT o.z. — rovnaké pre všetkých zákazníkov."),
    ).toBeInTheDocument();
    expect(within(same).queryByRole("checkbox")).not.toBeInTheDocument();
    expect(within(same).queryByRole("button", { name: "Nefunguje" })).not.toBeInTheDocument();

    const depends = await changeItem(DEPENDS);
    expect(
      within(depends).getByText("Závisí od zákazníka: vlastný kód predplatného Claude — skúša sa u každého."),
    ).toBeInTheDocument();
    expect(await within(depends).findByRole("checkbox")).not.toBeChecked();
    expect(within(depends).getByRole("button", { name: "Nefunguje" })).toBeInTheDocument();
  });

  it("a change the same for all that does not work at SKIT does not work here either", async () => {
    deploy.getUatChecks.mockResolvedValue(progress("broken", "Okno ostalo malé."));
    cards();

    expect(
      await within(await changeItem(SAME)).findByText(
        "Nefunguje — zistené u SKIT o.z.: Okno ostalo malé. Rovnaké pre všetkých zákazníkov.",
      ),
    ).toBeInTheDocument();
  });

  it("a change the guide calls the same for all, tried nowhere yet, says it is enough to try it once", async () => {
    deploy.getUatChecks.mockResolvedValue({ ...progress("tested"), checks: [], tested: 0, untested: [SAME, DEPENDS] });
    cards();

    const same = await changeItem(SAME);
    expect(within(same).getByText("Rovnaké pre všetkých zákazníkov — stačí vyskúšať u jedného.")).toBeInTheDocument();
    expect(await within(same).findByRole("checkbox")).toBeInTheDocument();
  });
});

describe("the acceptance question", () => {
  it("says how many were tried at another customer, right after the count — as the record does", () => {
    expect(acceptanceTesting({ ...progress("tested"), tested: 1 })).toBe(
      "Otestované 1 z 2. Z toho overené u iného zákazníka (rovnaké pre všetkých): 1. Neotestované: " + DEPENDS + ". ",
    );
  });
});
