/**
 * DEV-694 — a UAT test begun and not finished stands in the strip „Rozpracované“; one click leads back to the UAT page
 * at that customer's cards, and the customer picked on the UAT page stays on the way back (DEV-982: the cards replaced
 * Sprievodca, so the customer is all there is to remember).
 *
 * 09.12.2026 the Director: „…v lište rozpracované bol zobrazený aj projekt kde beží sprievodca, aby som sa mohol vrátiť
 * do neho na tom mieste, kde sme skončili.“
 * DEV-976 — since 28.12.2026 the test is the project's one tab while its newest version is on one customer's UAT.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import "@testing-library/jest-dom/vitest";

const { getStanding, deploy } = vi.hoisted(() => ({
  getStanding: vi.fn(),
  deploy: { getUatGuide: vi.fn(), getUatChecks: vi.fn(), setUatCheck: vi.fn() },
}));
vi.mock("@/services/api/standing", () => ({ getStandingApi: getStanding }));
vi.mock("@/services/api/journeys", () => ({ listJourneysApi: vi.fn(() => Promise.resolve([])) }));
vi.mock("@/hooks/useOpenVersionCockpit", () => ({ useOpenVersionCockpit: () => vi.fn() }));
vi.mock("@/services/api/deploy", () => deploy);

import OpenVersionsStrip from "@/components/layout/OpenVersionsStrip";
import UatCards from "@/components/deploy/UatCards";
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
const SKIT = { ...ROW, customer_id: "c-skit", customer_name: "SKIT o.z." } as DeployMatrixRow;

const cards = () =>
  render(
    <UatCards
      appName="NEX Finance"
      byTicket={false}
      slug="nex-finance"
      rows={[SKIT, ROW]}
      onAccept={vi.fn()}
      onProd={vi.fn()}
    />,
  );

beforeEach(() => {
  for (const fn of [getStanding, ...Object.values(deploy)]) fn.mockReset();
  window.sessionStorage.clear();
  useActiveContextStore.setState({ selectedProject: null, selectedVersion: null });
  deploy.getUatGuide.mockResolvedValue({ source: "guide", sections: [], addresses: [], logins: [] });
  deploy.getUatChecks.mockResolvedValue({
    version_number: "0.2.0",
    items: [],
    checks: [],
    tested: 0,
    total: 0,
    untested: [],
    broken: [],
  });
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
    expect(useActiveContextStore.getState().selectedProject).toMatchObject({
      slug: "nex-finance",
      name: "NEX Finance",
    });
    expect(window.sessionStorage.getItem("nex-uat-customer:nex-finance")).toBe("c-mager");
  });

  it("the UAT page shows the cards of the customer the strip led to", async () => {
    window.sessionStorage.setItem("nex-uat-customer:nex-finance", "c-mager");
    cards();

    expect(screen.getByLabelText("Zákazník, u ktorého skúšaš")).toHaveValue("c-mager");
    await vi.waitFor(() => expect(deploy.getUatChecks).toHaveBeenCalledWith("c-mager", "0.2.0"));
    expect(deploy.getUatChecks).not.toHaveBeenCalledWith("c-skit", "0.2.0");
  });

  it("the customer picked on the UAT page is remembered", async () => {
    cards();
    expect(screen.getByLabelText("Zákazník, u ktorého skúšaš")).toHaveValue("c-skit");

    fireEvent.change(screen.getByLabelText("Zákazník, u ktorého skúšaš"), { target: { value: "c-mager" } });

    expect(window.sessionStorage.getItem("nex-uat-customer:nex-finance")).toBe("c-mager");
    await vi.waitFor(() => expect(deploy.getUatChecks).toHaveBeenCalledWith("c-mager", "0.2.0"));
  });
});
