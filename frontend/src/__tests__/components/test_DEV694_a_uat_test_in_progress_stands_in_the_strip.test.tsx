/**
 * DEV-694 — a UAT test begun and not finished stands in the strip „Rozpracované“; one click leads back to the UAT page
 * with Sprievodca open at that customer, and an open walkthrough stays open on the way back until it is closed.
 *
 * 09.12.2026 the Director: „…v lište rozpracované bol zobrazený aj projekt kde beží sprievodca, aby som sa mohol vrátiť
 * do neho na tom mieste, kde sme skončili.“
 * DEV-976 — since 28.12.2026 the test is the project's one tab while its newest version is on one customer's UAT.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { useState } from "react";
import "@testing-library/jest-dom/vitest";

const { getStanding, deploy, poradca } = vi.hoisted(() => ({
  getStanding: vi.fn(),
  deploy: { getUatGuide: vi.fn(), getUatChecks: vi.fn(), setUatCheck: vi.fn() },
  poradca: { askPoradcaApi: vi.fn(), createPoradcaConversationApi: vi.fn(), getPoradcaStatusApi: vi.fn() },
}));
vi.mock("@/services/api/standing", () => ({ getStandingApi: getStanding }));
vi.mock("@/services/api/journeys", () => ({ listJourneysApi: vi.fn(() => Promise.resolve([])) }));
vi.mock("@/hooks/useOpenVersionCockpit", () => ({ useOpenVersionCockpit: () => vi.fn() }));
vi.mock("@/services/api/deploy", () => deploy);
vi.mock("@/services/api/poradca", () => poradca);
vi.mock("@/hooks/usePoradcaConversation", () => ({
  usePoradcaConversation: () => {
    const [detail, setDetail] = useState<unknown>(null);
    return { detail, setDetail, error: null, reload: vi.fn() };
  },
}));
vi.mock("@/components/poradca/PoradcaAnswer", () => ({ default: () => null }));
vi.mock("@/components/poradca/PoradcaComposer", () => ({ default: () => <div>pole Poradcu</div> }));

import OpenVersionsStrip from "@/components/layout/OpenVersionsStrip";
import { UatWalkthroughSection } from "@/components/deploy/UatWalkthrough";
import { useActiveContextStore } from "@/store/activeContextStore";
import type { DeployMatrixRow } from "@/types/deploy";

const TEST = {
  project_id: "p-fin",
  project_name: "NEX Finance",
  project_slug: "nex-finance",
  version_id: "v-fin-020",
  version_number: "0.2.0",
  step: "uat_test",
  customers_on_uat: 1,
  customers_accepted: 0,
  customer_id: "c-mager",
  customer_name: "MÁGERSTAV s.r.o.",
  tested: 3,
  total: 25,
};
const ROW = {
  customer_id: "c-mager",
  customer_name: "MÁGERSTAV s.r.o.",
  uat_version: "0.2.0",
  uat_url: "https://uat-mager-finance.icc.sk",
  accepted_versions: [],
  uat_versions_to_test: ["0.2.0"],
} as unknown as DeployMatrixRow;

beforeEach(() => {
  for (const fn of [getStanding, ...Object.values(deploy), ...Object.values(poradca)]) fn.mockReset();
  window.sessionStorage.clear();
  useActiveContextStore.setState({ selectedProject: null, selectedVersion: null });
  deploy.getUatGuide.mockResolvedValue({ source: "guide", sections: [], addresses: [], logins: [] });
  deploy.getUatChecks.mockResolvedValue({ version_number: "0.2.0", items: [], checks: [], tested: 0, total: 0, untested: [], broken: [] });
  poradca.getPoradcaStatusApi.mockResolvedValue({ ready: true, problems: [] });
});

describe("a UAT test in progress in the strip (DEV-694)", () => {
  it("stands there with its project, version, customer and progress, and leads back to the UAT page", async () => {
    getStanding.mockResolvedValue({ projects: [], strip: [TEST] });
    render(
      <MemoryRouter initialEntries={["/projects/nex-inbox"]}>
        <Routes>
          <Route path="*" element={<OpenVersionsStrip />} />
        </Routes>
        <Routes>
          <Route path="/uat" element={<p>stránka UAT</p>} />
        </Routes>
      </MemoryRouter>,
    );

    const strip = await screen.findByRole("navigation", { name: "Rozpracované verzie" });
    const chip = within(strip).getByRole("button", { name: /NEX Finance 0\.2\.0/ });
    expect(chip).toHaveTextContent("NEX Finance 0.2.0Skúška v UAT MÁGERSTAV s.r.o. · otestované 3 z 25");
    fireEvent.click(chip);

    expect(await screen.findByText("stránka UAT")).toBeInTheDocument();
    expect(useActiveContextStore.getState().selectedProject).toMatchObject({ slug: "nex-finance", name: "NEX Finance" });
    expect(window.sessionStorage.getItem("nex-uat-walk:nex-finance")).toBe("c-mager");
  });

  it("the UAT page opens Sprievodca at the customer the strip led to", async () => {
    window.sessionStorage.setItem("nex-uat-walk:nex-finance", "c-mager");
    render(<UatWalkthroughSection appName="NEX Inbox" byTicket={false} slug="nex-finance" rows={[ROW]} onAccept={vi.fn()} onProd={vi.fn()} />);

    expect(await screen.findByRole("region", { name: "Skúška so Sprievodcom" })).toBeInTheDocument();
  });

  it("an open walkthrough is remembered until „Zavrieť skúšku“", async () => {
    render(<UatWalkthroughSection appName="NEX Inbox" byTicket={false} slug="nex-finance" rows={[ROW]} onAccept={vi.fn()} onProd={vi.fn()} />);

    fireEvent.click(screen.getByRole("button", { name: /Skúšať so Sprievodcom/ }));
    expect(window.sessionStorage.getItem("nex-uat-walk:nex-finance")).toBe("c-mager");
    fireEvent.click(await screen.findByRole("button", { name: "Zavrieť skúšku" }));

    expect(window.sessionStorage.getItem("nex-uat-walk:nex-finance")).toBeNull();
    expect(screen.queryByRole("region", { name: "Skúška so Sprievodcom" })).toBeNull();
  });
});
