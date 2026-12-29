/**
 * DEV-493 — the small fixes after the Director tried the unified flow (22.–28.11.2026): a red „Zrušiť verziu“, a
 * taken-over project's skipped steps said as information he can acknowledge, the whole report of the last deploy on
 * its row, and a refusal that stops pointing at a block no longer there.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

const { cancelVersion, getOwnChecks, acknowledgeSetup, getMatrix, deploy } = vi.hoisted(() => ({
  cancelVersion: vi.fn(),
  getOwnChecks: vi.fn(),
  acknowledgeSetup: vi.fn(),
  getMatrix: vi.fn(),
  deploy: vi.fn(),
}));
vi.mock("@/services/api/versions", () => ({ cancelVersionApi: cancelVersion }));
vi.mock("@/services/api/projectAdoption", () => ({ getOwnChecksApi: getOwnChecks, acknowledgeSetupApi: acknowledgeSetup }));
vi.mock("@/services/api/deploy", () => ({
  getInstallationDrift: vi.fn(() => new Promise(() => {})),
  getDeployMatrix: getMatrix,
  getDeployProgress: vi.fn(() => Promise.resolve({ bezi: false, krok: null, trva_sekund: 0, krok_trva_sekund: 0 })),
  deployCustomer: deploy,
  acceptCustomerUat: vi.fn(),
  uatLaunch: vi.fn(),
}));
vi.mock("react-router-dom", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react-router-dom")>();
  return { ...actual, useNavigate: () => vi.fn() };
});
const contextMock = { selectedProject: { slug: "nex-helpdesk", name: "NEX HelpDesk" } };
vi.mock("@/store/activeContextStore", () => ({
  useActiveContextStore: (selector: (s: typeof contextMock) => unknown) => selector(contextMock),
}));

import CancelVersion from "@/components/version/CancelVersion";
import AdoptionNote from "@/components/project/AdoptionNote";
import DeployMatrixPage from "@/components/deploy/DeployMatrixPage";
import { ApiError } from "@/services/api";
import type { DeployMatrix } from "@/types/deploy";
import type { Version } from "@/types/version";

beforeEach(() => {
  for (const m of [cancelVersion, getOwnChecks, acknowledgeSetup, getMatrix, deploy]) m.mockReset();
});

describe("„Zrušiť verziu“ is red", () => {
  it("the button that opens it says by its colour that the version goes away", () => {
    render(<CancelVersion version={{ id: "v", version_number: "2.0.0", status: "planned", cancellable: true } as Version} onCancelled={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Zrušiť verziu" })).toHaveClass("bg-[var(--color-danger-solid)]"); // DEV-684: the danger red of the theme
  });

  it("greyed when it cannot be cancelled — no red promise of a cancel that is refused", () => {
    render(
      <CancelVersion
        version={{ id: "v", version_number: "2.0.0", status: "active", cancellable: false, cancel_refusal: "Už sa stavia." } as Version}
        onCancelled={vi.fn()}
      />,
    );
    const button = screen.getByRole("button", { name: "Zrušiť verziu" });
    expect(button).toBeDisabled();
    expect(button).toHaveClass("disabled:bg-[var(--color-surface-hover)]");
  });
});

describe("a taken-over project — information, not a warning", () => {
  const SKIPPED = "Projekt bol prevzatý, takže sa doň nezasahovalo: nenastavovalo sa CI, ochrana vetvy ani skúšobné spustenie.";

  it("names the project's own checks and acknowledges the record", async () => {
    getOwnChecks.mockResolvedValue({ workflows: ["CI", "Release smoke gate"] });
    acknowledgeSetup.mockResolvedValue({ setup_warnings: [] });
    const done = vi.fn();
    render(<AdoptionNote projectId="p1" sentences={[SKIPPED]} canEdit onAcknowledged={done} />);

    const note = screen.getByRole("region", { name: "Pri prevzatí projektu" });
    expect(within(note).getByText(SKIPPED)).toBeInTheDocument();
    expect(await within(note).findByText("Vlastné kontroly projektu na GitHube: CI, Release smoke gate.")).toBeInTheDocument();
    expect(screen.queryByText(/nedokončilo/)).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Beriem na vedomie" }));
    await waitFor(() => expect(done).toHaveBeenCalled());
    expect(acknowledgeSetup).toHaveBeenCalledWith("p1");
  });

  it("a project without workflows says so; who may not change the project gets no button", async () => {
    getOwnChecks.mockResolvedValue({ workflows: [] });
    render(<AdoptionNote projectId="p1" sentences={[SKIPPED]} canEdit={false} onAcknowledged={vi.fn()} />);
    expect(await screen.findByText("Projekt nemá vlastné kontroly na GitHube (.github/workflows).")).toBeInTheDocument();
    expect(screen.queryByRole("button")).toBeNull();
  });
});

function matrix(over: Partial<DeployMatrix["deployability"]> = {}, detail: string | null = null): DeployMatrix {
  return {
    project_slug: "nex-helpdesk",
    auth_mode: "password",
    verified_versions: ["1.0.0"],
    deployability: { cause: "ok", version_number: null, version_id: null, can_reverify: false, ...over },
    can_accept: true,
    can_deploy_prod: true,
    can_deploy: true,
    rows: [
      {
        customer_id: "c1",
        customer_name: "ICC",
        customer_slug: "icc",
        subdomain: "icc",
        uat_version: "1.0.0",
        prod_version: null,
        uat_last_attempt_failed: false,
        prod_last_attempt_failed: false,
        uat_last_deploy_at: null,
        uat_last_deploy_detail: null,
        uat_last_deploy_warnings: [],
        prod_last_deploy_at: detail ? "2026-11-24T17:42:00Z" : null,
        prod_last_deploy_detail: detail,
        prod_last_deploy_warnings: [],
        uat_last_deploy_information: [],
        prod_last_deploy_information: [],
        accepted_versions: ["1.0.0"],
        uat_url: null,
        prod_url: null,
      },
    ],
  } as DeployMatrix;
}

describe("the deploy page", () => {
  it("shows the whole report of the last deploy, the reading of NEX Knowledge included", async () => {
    const report =
      "OK Stavba z overeného commitu 6a1848d7e4. Záloha databázy pred nasadením: /opt/x.dump (1 MB). " +
      "NEX Knowledge: aplikácia ju číta priamo (sprístupnené oblasti: 1). Upratané na cieli — nepoužívané vrstvy: 0B.";
    getMatrix.mockResolvedValue(matrix({}, report));
    render(<DeployMatrixPage environment="prod" />);

    const details = (await screen.findByText("Celé hlásenie nasadenia")).closest("details")!;
    expect(within(details).getByText(/NEX Knowledge: aplikácia ju číta priamo \(sprístupnené oblasti: 1\)\./)).toBeInTheDocument();
    expect(within(details).getByText(/^Stavba z overeného commitu/)).toBeInTheDocument();
  });

  it("a refusal pointing at the block above goes when the block is gone", async () => {
    getMatrix.mockResolvedValueOnce(matrix()).mockResolvedValueOnce(matrix({ cause: "ci_running" })).mockResolvedValue(matrix());
    deploy.mockRejectedValue(new ApiError(409, "blocked", { detail: "blocked" }));
    render(<DeployMatrixPage environment="prod" />);

    fireEvent.click(await screen.findByRole("button", { name: /Nasadiť/ }));
    const sentence = "Nasadenie sa medzitým zablokovalo — dôvod je vysvetlený hore.";
    // While the block lasts (the reload after the refusal: checks still running) the sentence stays beside the row.
    expect(await screen.findByText(sentence)).toBeInTheDocument();
    await waitFor(() => expect(getMatrix).toHaveBeenCalledTimes(2));
    await screen.findByText("ICC");
    expect(screen.getByText(sentence)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Obnoviť" }));
    // The table is back from the third load (deployable again) — only then is the sentence's absence a measurement.
    await waitFor(() => expect(getMatrix).toHaveBeenCalledTimes(3));
    await screen.findByText("ICC");
    await waitFor(() => expect(screen.queryByText(sentence)).toBeNull());
    expect(screen.getByText("ICC")).toBeInTheDocument();
  });
});
