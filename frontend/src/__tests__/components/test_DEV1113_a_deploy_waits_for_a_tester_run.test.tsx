/**
 * DEV-1113 — on the UAT page every action that restarts the customer's installation is greyed out with a sentence while
 * it would cut off the run of Tester UAT going there, and lights up again by itself when the run ends.
 *
 * The Director, 30.12.2026: „Kým beží Tester UAT u zákazníka, tlačidlo Nasadiť pre tú istú aplikáciu u toho istého
 * zákazníka má byť zašednuté s vetou prečo.“ The sentence comes from the server (``uat_tester_busy``), which refuses the
 * same deploy with it; PROD is not held.
 */

import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

import DeployMatrixPage from "@/components/deploy/DeployMatrixPage";
import { SETTINGS } from "@/config/settings";
import { getDeployMatrix, getInstallationDrift, type InstallationDrift } from "@/services/api/deploy";
import { useAuthStore } from "@/store/authStore";
import type { DeployMatrix } from "@/types/deploy";

vi.mock("react-router-dom", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react-router-dom")>();
  return { ...actual, useNavigate: () => vi.fn() };
});
vi.mock("@/services/api/deploy", () => ({
  getDeployMatrix: vi.fn(),
  getInstallationDrift: vi.fn(),
  takeInstallationDrift: vi.fn(),
  deployCustomer: vi.fn(),
  acceptCustomerUat: vi.fn(),
  uatLaunch: vi.fn(),
  getAdoptionPreview: vi.fn(() => new Promise(() => {})),
  getDeployProgress: vi.fn(() => Promise.resolve({ bezi: false, krok: null, trva_sekund: 0, krok_trva_sekund: 0 })),
  getUatGuide: vi.fn(() => new Promise(() => {})),
  getUatChecks: vi.fn(() => Promise.reject(new Error("not in this test"))),
}));
const contextMock = { selectedProject: { slug: "nex-inbox", name: "NEX Inbox" } };
vi.mock("@/store/activeContextStore", () => ({
  useActiveContextStore: (selector: (s: typeof contextMock) => unknown) => selector(contextMock),
}));

const BUSY =
  "Teraz sa nedá — Tester UAT práve skúša NEX Inbox 2.5.1 u MÁGERSTAV s.r.o. (karta 11 z 19); nasadenie by ho prerušilo.";
const MANAZER = { id: "m1", username: "manazer", email: "manazer@example.com", role: "ri", uat_tester: false };

/** One customer whose UAT runs 2.5.1 and whose last attempt failed — every action that restarts it is on the row. */
function matrix(busy: string | null): DeployMatrix {
  return {
    project_slug: "nex-inbox",
    auth_mode: "password",
    verified_versions: ["2.5.1"],
    deployability: { cause: "ok", version_number: null, version_id: null, can_reverify: false },
    can_accept: true,
    can_deploy_prod: true,
    can_deploy: true,
    rows: [
      {
        customer_id: "cust-1",
        customer_name: "MÁGERSTAV s.r.o.",
        customer_slug: "magerstav",
        subdomain: "magerstav",
        uat_version: "2.5.1",
        prod_version: "2.5.0",
        uat_last_attempt_failed: true,
        prod_last_attempt_failed: false,
        uat_last_deploy_at: "2026-12-30T08:00:00Z",
        uat_last_deploy_detail: "OK",
        uat_last_deploy_warnings: [],
        prod_last_deploy_at: "2026-12-20T08:00:00Z",
        prod_last_deploy_detail: "OK",
        prod_last_deploy_warnings: [],
        uat_last_deploy_information: [],
        prod_last_deploy_information: [],
        accepted_versions: ["2.5.1"],
        uat_url: null,
        prod_url: null,
        uat_tester_busy: busy,
      },
    ],
  } as DeployMatrix;
}

const DRIFT: InstallationDrift = {
  compared: true,
  version: "2.5.1",
  services: [{ service: "prepare-storage", said: "Služba prepare-storage má iný spúšťací príkaz.", preview: "" }],
  unreadable: null,
  can_take: true,
  why_not: null,
  fingerprint: "seen-1",
};

const ACTIONS = ["Nasadiť znova", "Postaviť nanovo", "Prevziať inštaláciu…", "Prevziať nastavenie verzie 2.5.1…"];

beforeEach(() => {
  vi.mocked(getDeployMatrix).mockReset();
  vi.mocked(getInstallationDrift).mockReset().mockResolvedValue(DRIFT);
  useAuthStore.setState({ token: "t", user: MANAZER as never });
});

afterEach(() => vi.useRealTimers());

describe("a deploy waits for the run of Tester UAT (DEV-1113)", () => {
  it("greys out every action that restarts the installation, with the sentence", async () => {
    vi.mocked(getDeployMatrix).mockResolvedValue(matrix(BUSY));

    render(<DeployMatrixPage environment="uat" />);

    await screen.findByRole("button", { name: "Prevziať nastavenie verzie 2.5.1…" });
    for (const name of ACTIONS) {
      const action = screen.getByRole("button", { name });
      expect(action, name).toBeDisabled();
      expect(action, name).toHaveAttribute("title", BUSY);
    }
    // The sentence is on the screen, not only in a title of a disabled button (browsers hide those).
    expect(screen.getAllByText(BUSY).length).toBeGreaterThanOrEqual(2);
  });

  it("leaves the actions live when nothing would be cut off", async () => {
    vi.mocked(getDeployMatrix).mockResolvedValue(matrix(null));

    render(<DeployMatrixPage environment="uat" />);

    await screen.findByRole("button", { name: "Prevziať nastavenie verzie 2.5.1…" });
    for (const name of ACTIONS) expect(screen.getByRole("button", { name }), name).toBeEnabled();
    expect(screen.queryByText(BUSY)).not.toBeInTheDocument();
  });

  it("lights the actions up again without a reload when the run ends", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.mocked(getDeployMatrix).mockResolvedValueOnce(matrix(BUSY)).mockResolvedValue(matrix(null));

    render(<DeployMatrixPage environment="uat" />);
    expect(await screen.findByRole("button", { name: "Nasadiť znova" })).toBeDisabled();

    await vi.advanceTimersByTimeAsync(SETTINGS.UAT_TESTER_BUSY_POLL_MS);

    await waitFor(() => expect(screen.getByRole("button", { name: "Nasadiť znova" })).toBeEnabled());
    expect(screen.queryByText(BUSY)).not.toBeInTheDocument();
  });

  it("does not hold PROD", async () => {
    vi.mocked(getDeployMatrix).mockResolvedValue(matrix(BUSY));

    render(<DeployMatrixPage environment="prod" />);

    expect(await screen.findByRole("button", { name: /^Nasadiť/ })).toBeEnabled();
    expect(screen.queryByText(BUSY)).not.toBeInTheDocument();
  });
});
