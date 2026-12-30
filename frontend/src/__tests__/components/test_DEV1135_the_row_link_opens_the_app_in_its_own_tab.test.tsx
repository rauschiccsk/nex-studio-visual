/**
 * DEV-1135 — the customer's row on the UAT and PROD page opens the app in its one tab, as every other opening of an
 * app from the cockpit does (DEV-702, DEV-780): a second click brings the tab opened before forward, it never opens
 * another one.
 *
 * 30.12.2026 the NEX Manager card „Druhé otvorenie z NEX Studio Visual nájde tú istú kartu“ tried in Chromium: the link
 * „Otvoriť NEX Manager v UAT“ of the test panel kept one tab for three clicks, the row's „Otvoriť aplikáciu“ opened
 * three — a plain ``target="_blank"`` link. The Director: „súhlasím“ (fix it in package 6.10.0).
 */

import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

import DeployMatrixPage from "@/components/deploy/DeployMatrixPage";
import { forgetAppTabs } from "@/lib/appTab";
import { getDeployMatrix } from "@/services/api/deploy";
import type { DeployMatrix, DeployMatrixRow } from "@/types/deploy";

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

const contextMock = { selectedProject: { slug: "nex-manager", name: "NEX Manager" } };
vi.mock("@/store/activeContextStore", () => ({
  useActiveContextStore: (selector: (s: typeof contextMock) => unknown) => selector(contextMock),
}));

const UAT_URL = "https://uat-icc-manager.icc.sk";
const PROD_URL = "https://icc-manager.icc.sk";

function matrix(row: Partial<DeployMatrixRow> = {}): DeployMatrix {
  return {
    project_slug: "nex-manager",
    auth_mode: "password",
    verified_versions: ["1.12.1"],
    deployability: { cause: "ok", version_number: null, version_id: null, can_reverify: false },
    can_accept: true,
    can_deploy_prod: true,
    can_deploy: true,
    rows: [
      {
        customer_id: "cust-1",
        customer_name: "ICC s.r.o.",
        customer_slug: "icc",
        subdomain: "icc",
        uat_version: "1.12.1",
        prod_version: "1.12.0",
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
        accepted_versions: [],
        uat_url: UAT_URL,
        prod_url: PROD_URL,
        ...row,
      },
    ],
  };
}

let open: ReturnType<typeof vi.fn>;
beforeEach(() => {
  vi.mocked(getDeployMatrix).mockReset();
  forgetAppTabs();
  open = vi.fn(() => ({ closed: false, location: { href: "" }, focus: vi.fn() }));
  vi.stubGlobal("open", open);
});

describe("DEV-1135 — the row's link keeps the app in one tab", () => {
  it.each([
    ["uat", UAT_URL, "nex-app-uat-icc-manager.icc.sk"],
    ["prod", PROD_URL, "nex-app-icc-manager.icc.sk"],
  ] as const)("„Otvoriť aplikáciu“ on the %s page opens one tab for two clicks", async (environment, url, name) => {
    vi.mocked(getDeployMatrix).mockResolvedValue(matrix());
    render(<DeployMatrixPage environment={environment} />);

    const link = await screen.findByRole("link", { name: /Otvoriť aplikáciu/ });
    expect(link).toHaveAttribute("href", url);
    expect(link).toHaveAttribute("target", name);
    fireEvent.click(link);
    fireEvent.click(link);

    expect(open).toHaveBeenCalledTimes(1);
    expect(open).toHaveBeenCalledWith(url, name);
  });

  it("each frontend of a Web project keeps its own one tab", async () => {
    const admin = "https://uat-mpe-orthodox-register-admin.icc.sk";
    const web = "https://uat-mpe-orthodox-register.icc.sk";
    vi.mocked(getDeployMatrix).mockResolvedValue(
      matrix({ uat_urls: [{ label: "Administrácia", url: admin }, { label: "Web", url: web }] }),
    );
    render(<DeployMatrixPage environment="uat" />);

    const adminLink = await screen.findByRole("link", { name: /Otvoriť: Administrácia/ });
    const webLink = screen.getByRole("link", { name: /Otvoriť: Web/ });
    fireEvent.click(adminLink);
    fireEvent.click(webLink);
    fireEvent.click(adminLink);
    fireEvent.click(webLink);

    expect(open.mock.calls).toEqual([
      [admin, "nex-app-uat-mpe-orthodox-register-admin.icc.sk"],
      [web, "nex-app-uat-mpe-orthodox-register.icc.sk"],
    ]);
  });
});
