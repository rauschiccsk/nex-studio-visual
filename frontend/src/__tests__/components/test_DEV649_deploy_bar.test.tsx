/**
 * DEV-649 — a running deploy has the green bar with its percentage, as the task plan has it; the time in the line of the
 * running step stays whole; while the deploy runs, the app is not opened from its row.
 *
 * The Director, 06.12.2026, at the PROD page of Orthodox Hermenia during the deploy of 2.1.0: „založ ďaľší tiket
 * ohľadom rozbitého riadku "prenášam zdrojový kód a staviam obrazy — bežiaca inštalácia sa zatiaľ nemení · 6 min obraz 0
 * z 6 · krok 26 z 128". Okrem toho nemal by podľa mňa byť aktívny link na spustenie aplikácie "Otvoriť aplikáciu".
 * Dalej indikátor by som chcel mať zelenou farbou a s percentami, podobne ako to máme v pláne úloh.“
 */
import { existsSync, readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, it, expect, vi, beforeEach } from "vitest";
import { act, render, screen, within } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

import DeployMatrixPage from "@/components/deploy/DeployMatrixPage";
import { DeployProgressPanel } from "@/components/deploy/DeployProgressPanel";
import { getDeployMatrix, getDeployProgress, type DeployProgress } from "@/services/api/deploy";
import type { DeployMatrix } from "@/types/deploy";

vi.mock("react-router-dom", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react-router-dom")>();
  return { ...actual, useNavigate: () => vi.fn() };
});
vi.mock("@/services/api/deploy", () => ({
  getInstallationDrift: vi.fn(() => new Promise(() => {})),
  getDeployMatrix: vi.fn(),
  getDeployProgress: vi.fn(),
  deployCustomer: vi.fn(),
  acceptCustomerUat: vi.fn(),
  uatLaunch: vi.fn(),
}));
const contextMock = { selectedProject: { slug: "orthodox-hermenia", name: "Orthodox Hermenia" } };
vi.mock("@/store/activeContextStore", () => ({
  useActiveContextStore: (selector: (s: typeof contextMock) => unknown) => selector(contextMock),
}));

const SRC = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const BUILD = "prenášam zdrojový kód a staviam obrazy — bežiaca inštalácia sa zatiaľ nemení";
const IDLE: DeployProgress = { bezi: false, krok: null, trva_sekund: 0, krok_trva_sekund: 0 };

/** The deploy of the Director's picture: 4 minutes in, no history on MAGER, the build at step 26 of 128. */
function building(over: Partial<DeployProgress> = {}): DeployProgress {
  return {
    bezi: true,
    krok: BUILD,
    trva_sekund: 271,
    krok_trva_sekund: 240,
    kroky: [
      { kluc: "priprava", text: "pripravujem predpis a nastavenia", stav: "hotovy", trva_sekund: 31, obvykle_sekund: null },
      { kluc: "stavba", text: BUILD, stav: "bezi", trva_sekund: 240, obvykle_sekund: null },
      { kluc: "zaloha", text: "zálohujem databázu — bežiaca inštalácia sa zatiaľ nemení", stav: "caka", trva_sekund: null, obvykle_sekund: null },
      { kluc: "spustenie", text: "spúšťam novú verziu — aplikácia je teraz chvíľu nedostupná", stav: "caka", trva_sekund: null, obvykle_sekund: null },
    ],
    zostava_sekund: null,
    odhad_z: null,
    dlhsie_ako_zvycajne: false,
    zastavi_za_sekund: 2400,
    stavba: { obrazov_hotovych: 0, obrazov: 6, krokov_hotovych: 26, krokov: 128 },
    ...over,
  };
}

describe("the bar of a running deploy", () => {
  it("⚠️ is the task plan's bar — green, the per cent on the right; by the time when there is an estimate", () => {
    render(<DeployProgressPanel progress={building({ zostava_sekund: 729, odhad_z: "projekt" })} />);

    const bar = screen.getByRole("progressbar", { name: "Priebeh nasadenia" });
    expect(bar).toHaveAttribute("aria-valuenow", "27"); // 271 s of 1 000 s
    expect(bar.firstElementChild!.className).toContain("from-[var(--color-status-success)]"); // DEV-684: the theme's green
    expect(screen.getByText("27 %")).toBeInTheDocument();
  });

  it("⚠️ without history the per cent is the work done — finished steps and the build's share of its steps", () => {
    render(<DeployProgressPanel progress={building()} />);

    // (1 finished step + 26/128 of the build) of 4 steps = 30 %.
    expect(screen.getByRole("progressbar", { name: "Priebeh nasadenia" })).toHaveAttribute("aria-valuenow", "30");
    expect(screen.getByText("30 %")).toBeInTheDocument();
  });

  it("⚠️ the time of the running step and the build's counts never break inside", () => {
    render(<DeployProgressPanel progress={building()} />);

    const running = within(screen.getByRole("list")).getAllByRole("listitem")[1]!;
    expect(within(running).getByText("· 4 min")).toHaveClass("whitespace-nowrap");
    expect(within(running).getByText("obraz 0 z 6 · krok 26 z 128")).toHaveClass("whitespace-nowrap");
    expect(screen.getByRole("status", { name: "Priebeh nasadenia" }).className).not.toMatch(/max-w-/);
  });

  it("the task plan and the deploy draw one bar — nex-shared's, the same the apps draw (DEV-730)", () => {
    for (const file of ["components/controlCenter/TaskPlanRail.tsx", "components/deploy/DeployProgressPanel.tsx"]) {
      expect(readFileSync(resolve(SRC, file), "utf8")).toContain('import { ProgressBar } from "nex-shared";');
    }
    expect(existsSync(resolve(SRC, "components/common/ProgressBar.tsx"))).toBe(false);
  });
});

function matrix(): DeployMatrix {
  return {
    project_slug: "orthodox-hermenia",
    auth_mode: "password",
    verified_versions: ["2.1.0"],
    deployability: { cause: "ok", version_number: null, version_id: null, can_reverify: false },
    can_accept: true,
    can_deploy_prod: true,
    can_deploy: true,
    rows: [
      {
        customer_id: "skit",
        customer_name: "SKIT o.z.",
        customer_slug: "skit",
        subdomain: "skit",
        uat_version: "2.1.0",
        prod_version: "2.0.0",
        uat_last_attempt_failed: false,
        prod_last_attempt_failed: false,
        uat_last_deploy_at: null,
        uat_last_deploy_detail: null,
        uat_last_deploy_warnings: [],
        prod_last_deploy_at: "2026-11-30T00:50:00Z",
        prod_last_deploy_detail: "OK",
        prod_last_deploy_warnings: [],
        uat_last_deploy_information: [],
        prod_last_deploy_information: [],
        accepted_versions: ["2.1.0"],
        uat_url: null,
        prod_url: "https://skit-orthodox-hermenia.icc.sk",
      },
    ],
  };
}

describe("the app's link while its deploy runs", () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.mocked(getDeployMatrix).mockReset().mockResolvedValue(matrix());
  });

  it("⚠️ is not a link while the deploy runs, says why, and is one again once it ends", async () => {
    let progress = building();
    vi.mocked(getDeployProgress).mockReset().mockImplementation(async () => progress);
    render(<DeployMatrixPage environment="prod" />);

    await screen.findByRole("status", { name: "Priebeh nasadenia" });
    const closed = screen.getByText("Otvoriť aplikáciu");
    expect(closed.closest("a")).toBeNull();
    expect(closed).toHaveAttribute("aria-disabled", "true");
    expect(closed).toHaveAttribute("title", "Počas nasadenia sa aplikácia neotvára — počkaj, kým nasadenie skončí.");

    progress = IDLE;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2100);
    });

    expect((await screen.findByRole("link", { name: /Otvoriť aplikáciu/ })).getAttribute("href")).toBe(
      "https://skit-orthodox-hermenia.icc.sk",
    );
    vi.useRealTimers();
  });
});
