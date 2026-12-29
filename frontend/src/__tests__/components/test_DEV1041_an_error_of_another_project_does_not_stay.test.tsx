/**
 * DEV-1041 — the UAT page never asks for a project's guide with another project's versions, and a load that failed is
 * said only while the page shows what it asked for: once the guide of what the page shows loads, the error is gone.
 *
 * 29.12.2026 on the UAT page of NEX DualBook (MÁGERSTAV, version 0.8.2) stood in red „Návod na skúšku sa nepodarilo
 * načítať — Verzia 2.5.0 v projekte nie je.“ — 2.5.0 is a version of NEX Inbox. Switched from NEX Inbox, the page asked
 * once with the rows of NEX Inbox still in hand, and the cards never took the error back when the right guide loaded.
 */
import { act, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import "@testing-library/jest-dom/vitest";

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
  getUatGuide: vi.fn(),
  getUatChecks: vi.fn(),
  setUatCheck: vi.fn(),
}));

import DeployMatrixPage from "@/components/deploy/DeployMatrixPage";
import UatCards from "@/components/deploy/UatCards";
import { ApiError } from "@/services/api";
import { getDeployMatrix, getUatChecks, getUatGuide } from "@/services/api/deploy";
import { useActiveContextStore } from "@/store/activeContextStore";
import type { DeployMatrix, DeployMatrixRow, UatGuide, UatProgress } from "@/types/deploy";

const VERSIONS: Record<string, string[]> = { "nex-inbox": ["2.5.0", "2.5.1"], "nex-dualbook": ["0.8.2"] };
const NOT_THERE = (v: string) => new ApiError(404, "Not Found", { detail: `Verzia ${v} v projekte nie je.` });
const FAILED = /Návod na skúšku sa nepodarilo načítať/;

function row(uat: string, toTest: string[]): DeployMatrixRow {
  return {
    customer_id: "c-mager",
    customer_name: "MÁGERSTAV s.r.o.",
    customer_slug: "magerstav",
    subdomain: "magerstav",
    uat_version: uat,
    uat_versions_to_test: toTest,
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
    accepted_versions: [],
    uat_url: "https://uat.example",
    prod_url: null,
  } as unknown as DeployMatrixRow;
}

function matrix(slug: string, rows: DeployMatrixRow[]): DeployMatrix {
  return {
    project_slug: slug,
    auth_mode: "password",
    verified_versions: VERSIONS[slug],
    deployability: { cause: "ok", version_number: null, version_id: null, can_reverify: false },
    can_accept: true,
    can_deploy_prod: true,
    can_deploy: true,
    rows,
  } as DeployMatrix;
}

const guide = (v: string): UatGuide =>
  ({ version_number: v, source: "guide", sections: [], nothing_to_test: null, changes: [], logins: [] }) as UatGuide;
const progress = (v: string): UatProgress =>
  ({ version_number: v, items: [], checks: [], tested: 0, total: 0, untested: [], broken: [] }) as UatProgress;

/** The server: a project's guide only in the versions the project has. */
function serverAnswersLikeTheBackend() {
  vi.mocked(getUatGuide).mockImplementation(async (slug: string, v: string) => {
    if (!(VERSIONS[slug] ?? []).includes(v)) throw NOT_THERE(v);
    return guide(v);
  });
  vi.mocked(getUatChecks).mockImplementation(async (_customer: string, v: string) => progress(v));
}

beforeEach(() => {
  vi.mocked(getDeployMatrix).mockReset();
  vi.mocked(getUatGuide).mockReset();
  vi.mocked(getUatChecks).mockReset();
  window.localStorage.clear();
  window.sessionStorage.clear();
  useActiveContextStore.setState({ selectedProject: null, selectedVersion: null });
});

describe("the UAT page switched to another project (DEV-1041)", () => {
  it("asks for the guide only with the new project's versions, and no error of the project left behind is shown", async () => {
    serverAnswersLikeTheBackend();
    let dualbookArrives: (m: DeployMatrix) => void = () => {};
    vi.mocked(getDeployMatrix).mockImplementation((slug: string) =>
      slug === "nex-inbox"
        ? Promise.resolve(matrix("nex-inbox", [row("2.5.1", ["2.5.0", "2.5.1"])]))
        : new Promise((resolve) => (dualbookArrives = resolve)),
    );
    useActiveContextStore.setState({ selectedProject: { slug: "nex-inbox", name: "NEX Inbox" } as never });

    render(
      <MemoryRouter>
        <DeployMatrixPage environment="uat" />
      </MemoryRouter>,
    );
    await waitFor(() => expect(getUatGuide).toHaveBeenCalledWith("nex-inbox", "2.5.1"));

    act(() => useActiveContextStore.setState({ selectedProject: { slug: "nex-dualbook", name: "NEX DualBook" } as never }));
    // the matrix of NEX DualBook is still on its way: nothing is asked of NEX DualBook with the rows of NEX Inbox
    await act(async () => {
      await new Promise((r) => setTimeout(r, 30));
    });
    expect(vi.mocked(getUatGuide).mock.calls.filter(([slug]) => slug === "nex-dualbook")).toEqual([]);

    await act(async () => dualbookArrives(matrix("nex-dualbook", [row("0.8.2", ["0.8.2"])])));

    await waitFor(() => expect(getUatGuide).toHaveBeenCalledWith("nex-dualbook", "0.8.2"));
    expect(vi.mocked(getUatGuide).mock.calls.filter(([slug]) => slug === "nex-dualbook")).toEqual([["nex-dualbook", "0.8.2"]]);
    expect(screen.queryByText(FAILED)).not.toBeInTheDocument();
  });

  it("a matrix that comes late for the project left behind does not take the page of the new one", async () => {
    serverAnswersLikeTheBackend();
    let inboxArrives: (m: DeployMatrix) => void = () => {};
    vi.mocked(getDeployMatrix).mockImplementation((slug: string) =>
      slug === "nex-inbox"
        ? new Promise((resolve) => (inboxArrives = resolve))
        : Promise.resolve(matrix("nex-dualbook", [row("0.8.2", ["0.8.2"])])),
    );
    useActiveContextStore.setState({ selectedProject: { slug: "nex-inbox", name: "NEX Inbox" } as never });
    render(
      <MemoryRouter>
        <DeployMatrixPage environment="uat" />
      </MemoryRouter>,
    );
    await waitFor(() => expect(getDeployMatrix).toHaveBeenCalledWith("nex-inbox"));

    act(() => useActiveContextStore.setState({ selectedProject: { slug: "nex-dualbook", name: "NEX DualBook" } as never }));
    await waitFor(() => expect(getUatGuide).toHaveBeenCalledWith("nex-dualbook", "0.8.2"));
    await act(async () => inboxArrives(matrix("nex-inbox", [row("2.5.1", ["2.5.0", "2.5.1"])])));
    await act(async () => {
      await new Promise((r) => setTimeout(r, 30));
    });

    expect(vi.mocked(getUatGuide).mock.calls.map(([slug]) => slug)).not.toContain("nex-inbox");
    expect(screen.getAllByText("0.8.2").length).toBeGreaterThan(0);
    expect(screen.queryByText("2.5.1")).not.toBeInTheDocument();
  });
});

describe("a load that failed belongs to what it asked for (DEV-1041)", () => {
  const cards = (rows: DeployMatrixRow[]) => (
    <MemoryRouter>
      <UatCards appName="NEX DualBook" byTicket={false} slug="nex-dualbook" rows={rows} onAccept={vi.fn()} onProd={vi.fn()} />
    </MemoryRouter>
  );

  it("the guide's error is said while the page shows what failed, and gone once the guide of what it shows loads", async () => {
    serverAnswersLikeTheBackend();
    const { rerender } = render(cards([row("2.5.0", ["2.5.0"])]));

    expect(await screen.findByText(FAILED)).toBeInTheDocument();
    expect(screen.getByText(/Verzia 2\.5\.0 v projekte nie je/)).toBeInTheDocument();

    rerender(cards([row("0.8.2", ["0.8.2"])]));

    await waitFor(() => expect(getUatGuide).toHaveBeenCalledWith("nex-dualbook", "0.8.2"));
    await waitFor(() => expect(screen.queryByText(FAILED)).not.toBeInTheDocument());
    expect(screen.queryByText("Načítavam návod…")).not.toBeInTheDocument();
  });

  it("what was tried, failed to load, is said too — and gone once what the page shows loads", async () => {
    serverAnswersLikeTheBackend();
    vi.mocked(getUatChecks).mockImplementation(async (_customer: string, v: string) => {
      if (v === "2.5.0") throw new ApiError(500, "Internal Server Error", { detail: "Databáza neodpovedá." });
      return progress(v);
    });
    vi.mocked(getUatGuide).mockImplementation(async (_slug: string, v: string) => guide(v));
    const { rerender } = render(cards([row("2.5.0", ["2.5.0"])]));

    expect(await screen.findByText(/Čo už je vyskúšané, sa nepodarilo načítať/)).toBeInTheDocument();

    rerender(cards([row("0.8.2", ["0.8.2"])]));

    await waitFor(() => expect(screen.queryByText(/Čo už je vyskúšané, sa nepodarilo načítať/)).not.toBeInTheDocument());
  });
});
