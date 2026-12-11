/**
 * DEV-634 — on the UAT tab a change the same at every customer, tried at one customer, is said once as verified there at
 * the others — not offered to try again; only what depends on the customer is offered at each.
 *
 * 05.12.2026 NEX Manager 1.8.0 at three customers: 6 of its 8 changes were the same code tried again at each. The
 * Director: „…pre ďaľšie firmy ponúkať len to čo skutočne závisí od zákazníka.“ — „Súhlasím“.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render as rtlRender, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { useState, type ReactElement } from "react";
import "@testing-library/jest-dom/vitest";

const { deploy, poradca } = vi.hoisted(() => ({
  deploy: { getUatGuide: vi.fn(), getUatChecks: vi.fn(), setUatCheck: vi.fn() },
  poradca: { askPoradcaApi: vi.fn(), createPoradcaConversationApi: vi.fn(), getPoradcaStatusApi: vi.fn() },
}));
vi.mock("@/services/api/deploy", () => deploy);
vi.mock("@/services/api/planeTickets", () => ({ filePreparedTicketApi: vi.fn() }));
vi.mock("@/services/api/poradca", () => poradca);
vi.mock("@/hooks/usePoradcaConversation", () => ({
  usePoradcaConversation: () => {
    const [detail, setDetail] = useState<unknown>(null);
    return { detail, setDetail, error: null, reload: vi.fn() };
  },
}));
vi.mock("@/components/poradca/PoradcaAnswer", () => ({ default: () => null }));
vi.mock("@/components/poradca/PoradcaComposer", () => ({ default: () => <div>pole Poradcu</div> }));

import UatGuidePanel from "@/components/deploy/UatGuidePanel";
import UatWalkthrough from "@/components/deploy/UatWalkthrough";
import { acceptanceTesting } from "@/lib/uatTesting";
import type { DeployMatrixRow, UatGuide, UatProgress } from "@/types/deploy";

const SAME = "Spustená aplikácia sa otvorí na celú obrazovku";
const DEPENDS = "Pred nasadením: kód predplatného Claude pri zákazníkovi";

const GUIDE: UatGuide = {
  version_number: "1.8.0",
  source: "guide",
  sections: [
    { title: SAME, screen: "Prehľad", data: null, steps: ["Klikni Spustiť."], expected: ["Okno vyplní obrazovku."], same_for_all: true },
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
    checks: [{ item: SAME, status, note, checked_by: "Z", updated_at: "2026-12-05T11:20:00Z", from_customer: "SKIT o.z." }],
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

function changeItem(title: string): HTMLElement {
  return screen.getByRole("heading", { name: title }).closest("li") as HTMLElement;
}

beforeEach(() => {
  for (const fn of [...Object.values(deploy), ...Object.values(poradca)]) fn.mockReset();
  window.sessionStorage.clear();
  deploy.getUatGuide.mockResolvedValue(GUIDE);
  poradca.getPoradcaStatusApi.mockResolvedValue({ ready: true, problems: [] });
});

describe("„Čo otestovať“ at the second customer", () => {
  it("the change tried at SKIT is verified there; only the one depending on ICC is offered", async () => {
    deploy.getUatChecks.mockResolvedValue(progress("tested"));
    render(<UatGuidePanel appName="NEX Inbox" slug="nex-manager" versions={["1.8.0"]} rows={[ICC]} byTicket={false} />);

    await screen.findByRole("heading", { name: SAME });
    const same = changeItem(SAME);
    expect(await within(same).findByText("✓ Overené u SKIT o.z. — rovnaké pre všetkých zákazníkov.")).toBeInTheDocument();
    expect(within(same).queryByRole("checkbox")).not.toBeInTheDocument();
    expect(within(same).queryByRole("button", { name: "Nefunguje" })).not.toBeInTheDocument();
    expect(within(same).queryByText("Klikni Spustiť.")).not.toBeInTheDocument();

    const depends = changeItem(DEPENDS);
    expect(within(depends).getByText("Závisí od zákazníka: vlastný kód predplatného Claude — skúša sa u každého.")).toBeInTheDocument();
    expect(within(depends).getByRole("checkbox")).not.toBeChecked();
    expect(within(depends).getByRole("button", { name: "Nefunguje" })).toBeInTheDocument();
  });

  it("a change the same for all that does not work at SKIT does not work here either", async () => {
    deploy.getUatChecks.mockResolvedValue(progress("broken", "Okno ostalo malé."));
    render(<UatGuidePanel appName="NEX Inbox" slug="nex-manager" versions={["1.8.0"]} rows={[ICC]} byTicket={false} />);

    await screen.findByRole("heading", { name: SAME });
    expect(
      await within(changeItem(SAME)).findByText(
        "Nefunguje — zistené u SKIT o.z.: Okno ostalo malé. Rovnaké pre všetkých zákazníkov.",
      ),
    ).toBeInTheDocument();
  });

  it("a change the guide calls the same for all, tried nowhere yet, says it is enough to try it once", async () => {
    deploy.getUatChecks.mockResolvedValue({ ...progress("tested"), checks: [], tested: 0, untested: [SAME, DEPENDS] });
    render(<UatGuidePanel appName="NEX Inbox" slug="nex-manager" versions={["1.8.0"]} rows={[ICC]} byTicket={false} />);

    await screen.findByRole("heading", { name: SAME });
    expect(within(changeItem(SAME)).getByText("Rovnaké pre všetkých zákazníkov — stačí vyskúšať u jedného.")).toBeInTheDocument();
    expect(await within(changeItem(SAME)).findByRole("checkbox")).toBeInTheDocument();
  });
});

describe("the guided test at the second customer", () => {
  it("skips the change tried at SKIT and counts it in the summary", async () => {
    deploy.getUatChecks.mockResolvedValue(progress("tested"));
    render(<UatWalkthrough appName="NEX Inbox" byTicket={false} slug="nex-manager" row={ICC} version="1.8.0" onAccept={vi.fn()} />);

    expect(await screen.findByText("Zmena 2 z 2")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: DEPENDS })).toBeInTheDocument();
  });

  it("the summary names what was tried at another customer", async () => {
    deploy.getUatChecks.mockResolvedValue({
      ...progress("tested"),
      checks: [
        ...(progress("tested").checks ?? []),
        { item: DEPENDS, status: "tested", note: null, checked_by: "Z", updated_at: "2026-12-05T13:00:00Z", from_customer: null },
      ],
      tested: 2,
      untested: [],
    });
    render(<UatWalkthrough appName="NEX Inbox" byTicket={false} slug="nex-manager" row={ICC} version="1.8.0" onAccept={vi.fn()} />);

    expect(await screen.findByText("Súhrn skúšky")).toBeInTheDocument();
    expect(
      screen.getByText("Z toho overené u iného zákazníka (rovnaké pre všetkých): 1 — " + SAME + " (SKIT o.z.)."),
    ).toBeInTheDocument();
  });
});

describe("the acceptance question", () => {
  it("says how many were tried at another customer, right after the count — as the record does", () => {
    expect(acceptanceTesting({ ...progress("tested"), tested: 1 })).toBe(
      "Otestované 1 z 2. Z toho overené u iného zákazníka (rovnaké pre všetkých): 1. Neotestované: " + DEPENDS + ". ",
    );
  });
});
