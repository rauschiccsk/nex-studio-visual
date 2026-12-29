/**
 * DEV-1068 — an app deployed before its customer's NEX Manager: its UAT row says, first and in yellow, that the NEX Manager
 * cannot open it yet and that „Nasadiť znova“ pairs it; the one button for it is the row's own.
 *
 * Chat Desk 0.2.0 went to Tibor's UAT on 24.12.2026, before his NEX Manager (28.12.2026); nothing said it stayed unpaired,
 * and „Spustiť“ ended in 503 until Chat Desk was deployed again. Director, approving the package 6.3.0: „Súhlasím“.
 */

import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

import DeployMatrixPage from "@/components/deploy/DeployMatrixPage";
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

const contextMock = { selectedProject: { slug: "chat-desk", name: "Chat Desk" } };
vi.mock("@/store/activeContextStore", () => ({
  useActiveContextStore: (selector: (s: typeof contextMock) => unknown) => selector(contextMock),
}));

const NOT_PAIRED =
  "Z NEX Managera sa nedá otvoriť: chat-desk: nasadili ju skôr než NEX Manager, takže s ním ešte nie je prepojená. " +
  "Aplikácie bežia — pokazené je otvorenie z NEX Managera; oprav ho tlačidlom „Nasadiť znova“ pri chat-desk.";
const BEFORE = "Aplikácia je nasadená a beží, ale spustenie jedným kliknutím (tlačidlo „Spustiť“) zatiaľ nefunguje.";

function matrix(row: Partial<DeployMatrixRow> = {}): DeployMatrix {
  return {
    project_slug: "chat-desk",
    auth_mode: "token",
    verified_versions: ["0.2.0"],
    deployability: { cause: "ok", version_number: null, version_id: null, can_reverify: false },
    can_accept: true,
    can_deploy_prod: true,
    can_deploy: true,
    rows: [
      {
        customer_id: "cust-1",
        customer_name: "Tibor",
        customer_slug: "tibi",
        subdomain: "tibi",
        uat_version: "0.2.0",
        prod_version: "0.2.0",
        uat_last_attempt_failed: false,
        prod_last_attempt_failed: false,
        uat_last_deploy_at: "2026-12-24T21:55:00Z",
        uat_last_deploy_detail: "OK",
        uat_last_deploy_warnings: [BEFORE],
        uat_last_deploy_information: [],
        prod_last_deploy_at: "2026-12-24T22:10:00Z",
        prod_last_deploy_detail: "OK",
        prod_last_deploy_warnings: [],
        prod_last_deploy_information: [],
        accepted_versions: ["0.2.0"],
        uat_url: "https://uat-tibi-chat-desk.icc.sk",
        prod_url: null,
        manager_uat_url: "https://uat-tibi-manager.icc.sk",
        uat_launch_pairing: NOT_PAIRED,
        ...row,
      },
    ],
  };
}

/** The row's warnings as the page draws them. */
function warnings() {
  return Array.from(document.querySelectorAll<HTMLElement>('[data-kind="warning"]')).map((line) => line.textContent);
}

beforeEach(() => {
  vi.mocked(getDeployMatrix).mockReset();
});

describe("an app deployed before its NEX Manager (DEV-1068)", () => {
  it("its UAT row says first that NEX Manager cannot open it yet, and its button deploys it again", async () => {
    vi.mocked(getDeployMatrix).mockResolvedValue(matrix());

    render(<DeployMatrixPage environment="uat" />);

    await screen.findByText(new RegExp("nasadili ju skôr než NEX Manager"));
    expect(warnings()).toEqual([`⚠ ${NOT_PAIRED}`, `⚠ ${BEFORE}`]);
    expect(screen.getByRole("button", { name: /^Nasadiť znova$/ })).toBeEnabled();
  });

  it("once it is deployed again the row says nothing of it", async () => {
    vi.mocked(getDeployMatrix).mockResolvedValue(matrix({ uat_launch_pairing: null, uat_last_deploy_warnings: [] }));

    render(<DeployMatrixPage environment="uat" />);

    await screen.findByRole("button", { name: /^Nasadiť znova$/ });
    expect(warnings()).toEqual([]);
  });

  it("the PROD page does not say what UAT's NEX Manager opens", async () => {
    vi.mocked(getDeployMatrix).mockResolvedValue(matrix());

    render(<DeployMatrixPage environment="prod" />);

    await screen.findByRole("button", { name: /^Nasadiť znova$/ });
    expect(warnings()).toEqual([]);
  });
});
