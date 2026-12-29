/**
 * DEV-650 — „Prevziať inštaláciu…“ on PROD offers only a version the PROD gate takes: with a version the customer has
 * not accepted in UAT it is grey and says the reason of „Nasadiť“; what the customer lacks does not hold it back (the
 * adoption may carry it over from the installation that runs).
 *
 * 07.12.2026, NEX Manager for ANDROS s.r.o.: the row's version was the newest verified 1.9.0, accepted was 1.8.0 only;
 * „Nasadiť“ was grey („čaká na akceptáciu UAT“), the adoption offered „Prevziať a nasadiť 1.9.0“ and the server refused it
 * after the click. Director: „pozri snímok“; on the ticket: „Súhlasím“.
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

import DeployMatrixPage from "@/components/deploy/DeployMatrixPage";
import { getDeployMatrix } from "@/services/api/deploy";
import type { DeployMatrix } from "@/types/deploy";

vi.mock("react-router-dom", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react-router-dom")>();
  return { ...actual, useNavigate: () => vi.fn() };
});
vi.mock("@/services/api/deploy", () => ({
  getInstallationDrift: vi.fn(() => new Promise(() => {})),
  getDeployMatrix: vi.fn(),
  getDeployProgress: vi.fn(() => Promise.resolve({ bezi: false, krok: null, trva_sekund: 0, krok_trva_sekund: 0 })),
  deployCustomer: vi.fn(),
  acceptCustomerUat: vi.fn(),
  uatLaunch: vi.fn(),
  getAdoptionPreview: vi.fn(() => new Promise(() => {})),
}));
const contextMock = { selectedProject: { slug: "nex-manager", name: "NEX Manager" } };
vi.mock("@/store/activeContextStore", () => ({
  useActiveContextStore: (selector: (s: typeof contextMock) => unknown) => selector(contextMock),
}));

const NOTHING_MISSING = { settings: [], admin_password: false, apps: [], said: [] };

function matrix(over: object = {}): DeployMatrix {
  return {
    project_slug: "nex-manager",
    auth_mode: "password",
    verified_versions: ["1.9.0", "1.8.0"],
    deployability: { cause: "ok", version_number: null, version_id: null, can_reverify: false },
    can_accept: true,
    can_deploy_prod: true,
    can_deploy: true,
    rows: [
      {
        customer_id: "andros",
        customer_name: "ANDROS s.r.o.",
        customer_slug: "andros",
        subdomain: "andros",
        uat_version: "1.8.0",
        prod_version: null,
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
        accepted_versions: ["1.8.0"],
        uat_url: null,
        prod_url: null,
        prod_missing: NOTHING_MISSING,
        ...over,
      },
    ],
  } as unknown as DeployMatrix;
}

const adoption = () => screen.getByRole("button", { name: "Prevziať inštaláciu…" });
const deploy = () => screen.getByRole("button", { name: /Nasadiť/ });

beforeEach(() => vi.mocked(getDeployMatrix).mockReset());

describe("the adoption on PROD", () => {
  it("⚠️ is grey with the reason of „Nasadiť“ while the version is not accepted in UAT", async () => {
    vi.mocked(getDeployMatrix).mockResolvedValue(matrix());
    render(<DeployMatrixPage environment="prod" />);
    await screen.findByText("ANDROS s.r.o.");

    expect(deploy()).toBeDisabled();
    expect(adoption()).toBeDisabled();
    expect(adoption().getAttribute("title")).toBe(deploy().getAttribute("title"));
    expect(adoption().getAttribute("title")).toMatch(/akcept/);
  });

  it("is offered once the accepted version is chosen", async () => {
    vi.mocked(getDeployMatrix).mockResolvedValue(matrix());
    render(<DeployMatrixPage environment="prod" />);
    await screen.findByText("ANDROS s.r.o.");

    const row = screen.getByText("ANDROS s.r.o.").closest("tr")!;
    fireEvent.change(within(row).getByRole("combobox"), { target: { value: "1.8.0" } });

    expect(adoption()).toBeEnabled();
    fireEvent.click(adoption());
    expect(await screen.findByRole("dialog")).toBeInTheDocument();
  });

  it("what the customer lacks does not hold the adoption back — it may carry it over", async () => {
    vi.mocked(getDeployMatrix).mockResolvedValue(
      matrix({
        prod_missing: { ...NOTHING_MISSING, settings: [{ key: "SMTP", kind: "customer", label: "Server pošty" }], said: ["Chýba Server pošty."] },
      }),
    );
    render(<DeployMatrixPage environment="prod" />);
    await screen.findByText("ANDROS s.r.o.");

    const row = screen.getByText("ANDROS s.r.o.").closest("tr")!;
    fireEvent.change(within(row).getByRole("combobox"), { target: { value: "1.8.0" } });

    expect(deploy()).toBeDisabled();
    expect(deploy().getAttribute("title")).toBe("Chýba Server pošty.");
    expect(adoption()).toBeEnabled();
  });
});
