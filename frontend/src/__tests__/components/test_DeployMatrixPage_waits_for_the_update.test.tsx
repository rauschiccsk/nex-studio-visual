/**
 * DEV-579 — while NEX Studio Visual is being updated, Nasadiť waits: the restart would cut a deploy in half. The
 * backend refuses one too (`cockpit_update`); the screen says it before anybody clicks.
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render as rtlRender, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import "@testing-library/jest-dom/vitest";

import DeployMatrixPage from "@/components/deploy/DeployMatrixPage";
import { DEPLOY_WAITS_FOR_UPDATE, useCockpitUpdatingStore } from "@/pwa/cockpitUpdating";
import { getDeployMatrix } from "@/services/api/deploy";
import type { DeployMatrix } from "@/types/deploy";

vi.mock("react-router-dom", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react-router-dom")>();
  return { ...actual, useNavigate: () => vi.fn() };
});
vi.mock("@/services/api/deploy", () => ({
  getInstallationDrift: vi.fn(() => new Promise(() => {})),
  getDeployMatrix: vi.fn(),
  deployCustomer: vi.fn(),
  acceptCustomerUat: vi.fn(),
  uatLaunch: vi.fn(),
  getDeployProgress: vi.fn(() => Promise.resolve({ bezi: false, krok: null, trva_sekund: 0, krok_trva_sekund: 0 })),
  getUatGuide: vi.fn(() => new Promise(() => {})),
  getUatChecks: vi.fn(() => Promise.reject(new Error("not in this test"))),
}));
vi.mock("@/services/api/versions", () => ({
  getTaskPlan: vi.fn(() => Promise.resolve({ plan: [], epic_count: 0, feat_count: 0, task_count: 0 })),
}));
vi.mock("@/services/api/pipeline", () => ({ postPipelineActionApi: vi.fn() }));

const contextMock = { selectedProject: { slug: "nex-manager", name: "NEX Manager" } };
vi.mock("@/store/activeContextStore", () => ({
  useActiveContextStore: (selector: (s: typeof contextMock) => unknown) => selector(contextMock),
}));

const render = (ui: Parameters<typeof rtlRender>[0]) => rtlRender(ui, { wrapper: MemoryRouter });

const MATRIX = {
  project_slug: "nex-manager",
  auth_mode: "password",
  verified_versions: ["1.6.0"],
  deployability: { cause: "ok", version_number: null, version_id: null, can_reverify: false },
  can_accept: true,
  can_deploy_prod: true,
  can_deploy: true,
  rows: [
    {
      customer_id: "cust-skit",
      customer_name: "skit",
      customer_slug: "skit",
      subdomain: "skit",
      uat_version: "1.6.0",
      prod_version: "1.6.0",
      uat_last_attempt_failed: false,
      prod_last_attempt_failed: false,
      uat_last_deploy_at: null,
      uat_last_deploy_detail: null,
      uat_last_deploy_warnings: [],
      prod_last_deploy_at: null,
      prod_last_deploy_detail: null,
      prod_last_deploy_warnings: [],
      uat_last_deploy_information: [],
      prod_last_deploy_information: [],
      accepted_versions: ["1.6.0"],
      uat_older_versions: [],
      prod_older_versions: [],
      uat_url: null,
      prod_url: null,
    },
  ],
} as unknown as DeployMatrix;

describe("Nasadiť while NEX Studio Visual is being updated (DEV-579)", () => {
  beforeEach(() => {
    vi.mocked(getDeployMatrix).mockReset().mockResolvedValue(MATRIX);
    useCockpitUpdatingStore.setState({ updating: null, answered: true, newerVersion: false });
  });

  it("is open when nothing is being updated", async () => {
    render(<DeployMatrixPage environment="uat" />);

    expect(await screen.findByRole("button", { name: /Nasadiť/ })).toBeEnabled();
  });

  it.each(["announced", "restarting"] as const)("waits, and says why, when the update is %s", async (updating) => {
    useCockpitUpdatingStore.setState({ updating });
    render(<DeployMatrixPage environment="prod" />);

    const button = await screen.findByRole("button", { name: /Nasadiť/ });
    expect(button).toBeDisabled();
    expect(button).toHaveAttribute("title", DEPLOY_WAITS_FOR_UPDATE);
    expect(screen.getByText("NEX Studio Visual sa aktualizuje")).toBeInTheDocument();
  });
});
