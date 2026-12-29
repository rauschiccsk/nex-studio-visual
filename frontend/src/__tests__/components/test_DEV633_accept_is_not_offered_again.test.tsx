/**
 * DEV-633 — „Akceptovať“ in a customer's UAT row is not offered for a version already accepted: the row says
 * „Akceptované ✓“ and the button says why it is off. A version not accepted yet keeps it.
 *
 * 05.12.2026 NEX Manager 1.8.0: SKIT o.z. was accepted and its row still offered „Akceptovať“. The Director: „…nevidno,
 * že test je urobený a všetko je v poriadku.“
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

import DeployMatrixPage from "@/components/deploy/DeployMatrixPage";
import { getDeployMatrix, getUatChecks } from "@/services/api/deploy";
import type { DeployMatrix, UatProgress } from "@/types/deploy";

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
  getUatChecks: vi.fn(),
}));

const contextMock = { selectedProject: { slug: "nex-manager", name: "NEX Manager" } };
vi.mock("@/store/activeContextStore", () => ({
  useActiveContextStore: (selector: (s: typeof contextMock) => unknown) => selector(contextMock),
}));

function row(id: string, name: string, accepted: string[]) {
  return {
    customer_id: id,
    customer_name: name,
    customer_slug: id,
    subdomain: id,
    uat_version: "1.8.0",
    prod_version: "1.7.0",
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
    accepted_versions: accepted,
    uat_versions_to_test: accepted.includes("1.8.0") ? [] : ["1.8.0"],
    uat_url: null,
    prod_url: null,
  };
}

const MATRIX = {
  project_slug: "nex-manager",
  auth_mode: "password",
  verified_versions: ["1.8.0", "1.7.0"],
  deployability: { cause: "ok", version_number: null, version_id: null, can_reverify: false },
  can_accept: true,
  can_deploy_prod: true,
  can_deploy: true,
  rows: [row("skit", "SKIT o.z.", ["1.7.0", "1.8.0"]), row("icc", "ICC s.r.o.", ["1.7.0"])],
} as unknown as DeployMatrix;

beforeEach(() => {
  vi.mocked(getDeployMatrix).mockReset().mockResolvedValue(MATRIX);
  vi.mocked(getUatChecks)
    .mockReset()
    .mockResolvedValue({ version_number: "1.8.0", items: [], checks: [], tested: 0, total: 8, untested: [], broken: [] } as unknown as UatProgress);
});

function rowOf(name: string): HTMLElement {
  return screen.getByText(name, { selector: "div" }).closest("tr") as HTMLElement;
}

describe("Akceptovať in the UAT row (DEV-633)", () => {
  it("is off for the accepted version, with the reason, and on for one not accepted", async () => {
    render(<DeployMatrixPage environment="uat" />);
    await screen.findAllByText("Akceptované ✓");

    const skit = within(rowOf("SKIT o.z.")).getByRole("button", { name: /Akceptovať/ });
    expect(skit).toBeDisabled();
    expect(skit).toHaveAttribute("title", "Verzia 1.8.0 je už akceptovaná");

    const icc = within(rowOf("ICC s.r.o.")).getByRole("button", { name: /Akceptovať/ });
    expect(icc).toBeEnabled();
    expect(icc).toHaveAttribute("title", "Akceptovať UAT verziu 1.8.0");
  });
});
