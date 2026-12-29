/**
 * DEV-955 — the installation's card says how it differs from the version it runs, and takes the version's settings.
 *
 * An installation raised before NEX Studio Visual 5.52.0 may carry the old shape of a service under the new number (NEX
 * Archive on the UAT of ICC, DEV-951). The card says the difference in sentences — a variable by its name, never its
 * value — and „Prevziať nastavenie verzie…“ shows the preview of what changes; „Prevziať a reštartovať“ takes it. A
 * version the project's git has no tag of is one sentence and no action; a tester is not offered it (on PROD it is a
 * deploy of the customer's live application).
 */

import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

import DeployMatrixPage from "@/components/deploy/DeployMatrixPage";
import { COMPARE_FAILED } from "@/components/deploy/InstallationDriftNotice";
import { KEPT_SENTENCE } from "@/components/deploy/TakeVersionSettingsDialog";
import {
  getDeployMatrix,
  getInstallationDrift,
  takeInstallationDrift,
  type InstallationDrift,
} from "@/services/api/deploy";
import { useAuthStore } from "@/store/authStore";
import type { DeployEnvironment, DeployMatrix, DeployResult } from "@/types/deploy";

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
  getDeployProgress: vi.fn(() => Promise.resolve({ bezi: false, krok: null, trva_sekund: 0, krok_trva_sekund: 0 })),
  getUatGuide: vi.fn(() => new Promise(() => {})),
  getUatChecks: vi.fn(() => Promise.reject(new Error("not in this test"))),
}));

const contextMock = { selectedProject: { slug: "nex-archive", name: "NEX Archive" } };
vi.mock("@/store/activeContextStore", () => ({
  useActiveContextStore: (selector: (s: typeof contextMock) => unknown) => selector(contextMock),
}));

const SAID = "prepare-storage: iný spúšťací príkaz; chýba pripojenie /archive";
const PREVIEW = "prepare-storage: spúšťací príkaz sa nastaví ako vo verzii 0.2.1; pribudne pripojenie /archive";
const NO_TAG =
  "Projekt nemá v gite značku verzie 0.2.1, na ktorej inštalácia beží — NEX Studio Visual preto nevie porovnať jej " +
  "nastavenie s tým, ako túto verziu zapisuje.";
const NOT_ACCEPTED =
  "Verzia 0.2.1 nemá u zákazníka akceptovaný UAT — prevzatie nastavenia je nasadenie do PROD a to sa bez akceptácie " +
  "nerobí.";

function matrix(): DeployMatrix {
  return {
    project_slug: "nex-archive",
    auth_mode: "password",
    verified_versions: ["0.2.1"],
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
        uat_version: "0.2.1",
        prod_version: "0.2.1",
        uat_last_attempt_failed: false,
        prod_last_attempt_failed: false,
        uat_last_deploy_at: "2026-12-20T08:00:00Z",
        uat_last_deploy_detail: "OK",
        uat_last_deploy_warnings: [],
        prod_last_deploy_at: "2026-12-20T08:00:00Z",
        prod_last_deploy_detail: "OK",
        prod_last_deploy_warnings: [],
        uat_last_deploy_information: [],
        prod_last_deploy_information: [],
        accepted_versions: ["0.2.1"],
        uat_url: null,
        prod_url: null,
      },
    ],
  } as DeployMatrix;
}

function drift(found: Partial<InstallationDrift> = {}): InstallationDrift {
  return {
    compared: true,
    version: "0.2.1",
    services: [{ service: "prepare-storage", said: SAID, preview: PREVIEW }],
    unreadable: null,
    can_take: true,
    why_not: null,
    fingerprint: "seen-1",
    ...found,
  };
}

function taken(env: DeployEnvironment): DeployResult {
  return {
    ok: true,
    event: {
      id: "evt-1",
      seq: 9,
      customer_id: "cust-1",
      project_id: "proj-1",
      version_number: "0.2.1",
      environment: env,
      event_type: "deploy",
      status: "ok",
      actor_id: "user-1",
      detail: "OK",
      warnings: [],
      created_at: "2026-12-28T08:00:00Z",
      updated_at: "2026-12-28T08:00:00Z",
    },
    url: null,
    bumped_to: null,
    warnings: [],
    // DEV-992 — what the taking took is information.
    information: ["NEX Studio Visual prevzalo do inštalácie nastavenie verzie 0.2.1: prepare-storage (spúšťací príkaz)."],
  };
}

const MANAZER = { id: "m1", username: "manazer", email: "manazer@example.com", role: "ri", uat_tester: false };
const TESTER = { id: "t1", username: "dedo", email: "dedo@example.com", role: "shu", uat_tester: true };

beforeEach(() => {
  vi.mocked(getDeployMatrix).mockReset().mockResolvedValue(matrix());
  vi.mocked(getInstallationDrift).mockReset();
  vi.mocked(takeInstallationDrift).mockReset();
  useAuthStore.setState({ token: "t", user: MANAZER as never });
});

describe("DEV-955 — nastavenie verzie do inštalácie", () => {
  it.each(["uat", "prod"] as const)("the %s card says how the installation differs, by names only", async (env) => {
    vi.mocked(getInstallationDrift).mockResolvedValue(drift());

    render(<DeployMatrixPage environment={env} />);

    expect(await screen.findByText(SAID)).toBeInTheDocument();
    expect(
      screen.getByText(/Inštalácia beží na verzii 0\.2\.1, no tieto služby má nastavené inak/),
    ).toBeInTheDocument();
    expect(getInstallationDrift).toHaveBeenCalledWith("cust-1", env);
    expect(screen.getByRole("button", { name: "Prevziať nastavenie verzie 0.2.1…" })).toBeEnabled();
  });

  it("the preview says what changes, and taking it is one more click that restarts the installation", async () => {
    vi.mocked(getInstallationDrift).mockResolvedValueOnce(drift()).mockResolvedValue(drift({ services: [] }));
    vi.mocked(takeInstallationDrift).mockResolvedValue(taken("uat"));

    render(<DeployMatrixPage environment="uat" />);
    fireEvent.click(await screen.findByRole("button", { name: "Prevziať nastavenie verzie 0.2.1…" }));

    const dialog = await screen.findByRole("dialog");
    expect(dialog).toHaveTextContent(PREVIEW);
    expect(dialog).toHaveTextContent(KEPT_SENTENCE);
    expect(dialog).toHaveTextContent("Potom sa inštalácia reštartuje ako pri nasadení verzie 0.2.1.");
    expect(takeInstallationDrift).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Prevziať a reštartovať" }));

    await waitFor(() =>
      expect(takeInstallationDrift).toHaveBeenCalledWith("cust-1", { environment: "uat", fingerprint: "seen-1" }),
    );
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    await waitFor(() => expect(getDeployMatrix).toHaveBeenCalledTimes(2));
  });

  it("a refusal stays in the preview in the backend's own sentence", async () => {
    const { ApiError } = await import("@/services/api");
    vi.mocked(getInstallationDrift).mockResolvedValue(drift());
    vi.mocked(takeInstallationDrift).mockRejectedValue(
      new ApiError(409, "Inštalácia sa od náhľadu zmenila — nič sa neprevzalo.", {
        detail: "Inštalácia sa od náhľadu zmenila — nič sa neprevzalo.",
      }),
    );

    render(<DeployMatrixPage environment="uat" />);
    fireEvent.click(await screen.findByRole("button", { name: "Prevziať nastavenie verzie 0.2.1…" }));
    fireEvent.click(await screen.findByRole("button", { name: "Prevziať a reštartovať" }));

    expect(await screen.findByText(/Inštalácia sa od náhľadu zmenila — nič sa neprevzalo/)).toBeInTheDocument();
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });

  it("a version without its tag in git is one sentence and no action", async () => {
    vi.mocked(getInstallationDrift).mockResolvedValue(drift({ services: [], unreadable: NO_TAG, fingerprint: null }));

    render(<DeployMatrixPage environment="uat" />);

    expect(await screen.findByText(NO_TAG)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Prevziať nastavenie verzie/ })).not.toBeInTheDocument();
  });

  it("PROD without the acceptance says why and offers nothing", async () => {
    vi.mocked(getInstallationDrift).mockResolvedValue(drift({ can_take: false, why_not: NOT_ACCEPTED }));

    render(<DeployMatrixPage environment="prod" />);

    expect(await screen.findByText(NOT_ACCEPTED)).toBeInTheDocument();
    expect(screen.getByText(SAID)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Prevziať nastavenie verzie/ })).not.toBeInTheDocument();
  });

  it("a hand-written or matching installation shows nothing", async () => {
    vi.mocked(getInstallationDrift).mockResolvedValue({ ...drift({ services: [], fingerprint: null }), compared: false });

    render(<DeployMatrixPage environment="uat" />);

    await waitFor(() => expect(getInstallationDrift).toHaveBeenCalled());
    expect(screen.queryByText(/nastavené inak/)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Prevziať nastavenie verzie/ })).not.toBeInTheDocument();
  });

  it("a failed comparison is one line and the rest of the page works", async () => {
    vi.mocked(getInstallationDrift).mockRejectedValue(new Error("500"));

    render(<DeployMatrixPage environment="uat" />);

    expect(await screen.findByText(COMPARE_FAILED)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Nasadiť/ })).toBeInTheDocument();
  });

  it("a tester is not asked the difference at all", async () => {
    useAuthStore.setState({ token: "t", user: TESTER as never });
    vi.mocked(getInstallationDrift).mockResolvedValue(drift());

    render(<DeployMatrixPage environment="uat" />);

    await screen.findAllByText("ICC s.r.o.");
    expect(getInstallationDrift).not.toHaveBeenCalled();
    expect(screen.queryByText(SAID)).not.toBeInTheDocument();
  });
});
