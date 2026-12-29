/**
 * DEV-644 — a running deploy is a bar with the estimate and a list of its steps; a finished one says how long it took.
 *
 * 06.12.2026, the PROD page of Orthodox Hermenia: one sentence for 45 minutes, until the cockpit's limit stopped the
 * build. The Director: „Nasadenie aplikácie na UAT alebo PROD trvá dosť dlho, a za ten čas veľa z toho neukazuje
 * obrazovka. Určite môžeme nejako odhadnúť objem práce a zobraziť prehľadne s indikátorom?“ and „Presný dátum a čas
 * nasadenia je uvedené, chcel by som aby bolo za tým vypísané aj trvanie nasadenia. Chcem to aj pre UAT a aj pre PROD“.
 */

import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, within } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

import DeployMatrixPage from "@/components/deploy/DeployMatrixPage";
import { DeployProgressPanel } from "@/components/deploy/DeployProgressPanel";
import { fmtDuration } from "@/components/deploy/duration";
import { getDeployMatrix } from "@/services/api/deploy";
import type { DeployProgress } from "@/services/api/deploy";
import type { DeployMatrix } from "@/types/deploy";
import { fullText } from "@/__tests__/fullText";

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
}));

const contextMock = { selectedProject: { slug: "orthodox-hermenia", name: "Orthodox Hermenia" } };
vi.mock("@/store/activeContextStore", () => ({
  useActiveContextStore: (selector: (s: typeof contextMock) => unknown) => selector(contextMock),
}));

const BUILD = "prenášam zdrojový kód a staviam obrazy — bežiaca inštalácia sa zatiaľ nemení";

function running(overrides: Partial<DeployProgress> = {}): DeployProgress {
  return {
    bezi: true,
    krok: BUILD,
    trva_sekund: 540,
    krok_trva_sekund: 530,
    kroky: [
      { kluc: "priprava", text: "pripravujem predpis a nastavenia", stav: "hotovy", trva_sekund: 10, obvykle_sekund: 9 },
      { kluc: "stavba", text: BUILD, stav: "bezi", trva_sekund: 530, obvykle_sekund: 1200 },
      { kluc: "zaloha", text: "zálohujem databázu — bežiaca inštalácia sa zatiaľ nemení", stav: "caka", trva_sekund: null, obvykle_sekund: 30 },
      { kluc: "spustenie", text: "spúšťam novú verziu — aplikácia je teraz chvíľu nedostupná", stav: "caka", trva_sekund: null, obvykle_sekund: 30 },
    ],
    zostava_sekund: 730,
    odhad_z: "projekt",
    dlhsie_ako_zvycajne: false,
    zastavi_za_sekund: 2160,
    stavba: { obrazov_hotovych: 2, obrazov: 6, krokov_hotovych: 34, krokov: 61 },
    ...overrides,
  };
}

describe("DeployProgressPanel", () => {
  it("⚠️ says the estimate, fills the bar and lists the steps with their times", () => {
    render(<DeployProgressPanel progress={running()} />);

    expect(screen.getByText("Nasadenie beží · asi 9 min z 21 min — zostáva asi 12 min")).toBeInTheDocument();
    expect(screen.getByRole("progressbar", { name: "Priebeh nasadenia" })).toHaveAttribute("aria-valuenow", "43");
    expect(screen.getByText("Odhad z predošlých nasadení tejto aplikácie na tento stroj.")).toBeInTheDocument();
    const items = within(screen.getByRole("list")).getAllByRole("listitem");
    const steps = items.map((li) => `${within(li).getByRole("img").getAttribute("aria-label")}: ${li.textContent}`);
    expect(steps).toEqual([
      "hotové: pripravujem predpis a nastavenia · 10 s",
      `beží: ${BUILD} · 9 min z obvyklých 20 minobraz 2 z 6 · krok 34 z 61`,
      "čaká: zálohujem databázu — bežiaca inštalácia sa zatiaľ nemení · obvykle 30 s",
      "čaká: spúšťam novú verziu — aplikácia je teraz chvíľu nedostupná · obvykle 30 s",
    ]);
    expect(screen.queryByText(/zastaví/)).toBeNull();
  });

  it("without history it lists the steps without a number, never a made-up one", () => {
    render(
      <DeployProgressPanel
        progress={running({
          zostava_sekund: null,
          odhad_z: null,
          kroky: running().kroky!.map((s) => ({ ...s, obvykle_sekund: null })),
        })}
      />,
    );

    expect(screen.getByText("Nasadenie beží · 9 min")).toBeInTheDocument();
    // DEV-649: without history the per cent comes from the work done — (1 step + 34 of 61 build steps) of 4 steps.
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "39");
    expect(
      screen.getByText("Odhad času príde s prvým zapísaným nasadením na tento stroj — percentá sú zatiaľ z hotových krokov."),
    ).toBeInTheDocument();
    expect(screen.queryByText(/obvykle/)).toBeNull();
  });

  it("a step longer than usual is said, with when the cockpit stops the deploy", () => {
    render(<DeployProgressPanel progress={running({ dlhsie_ako_zvycajne: true })} />);

    expect(
      screen.getByText(/^Tento krok trvá dlhšie ako zvyčajne \(obvykle 20 min\)\. Ak nasadenie neskončí do \d\d:\d\d, NEX Studio Visual ho zastaví\.$/),
    ).toBeInTheDocument();
  });

  it("the limit drawing near is said even without history", () => {
    render(<DeployProgressPanel progress={running({ odhad_z: null, zostava_sekund: null, zastavi_za_sekund: 300 })} />);

    expect(screen.getByText(/^Ak nasadenie neskončí do \d\d:\d\d, NEX Studio Visual ho zastaví\.$/)).toBeInTheDocument();
  });
});

describe("fmtDuration", () => {
  it("says seconds, minutes and hours the way the page does", () => {
    expect([fmtDuration(45), fmtDuration(720), fmtDuration(3900)]).toEqual(["45 s", "12 min", "1 h 05 min"]);
  });
});

function matrix(seconds: number | null): DeployMatrix {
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
        customer_id: "cust-1",
        customer_name: "SKIT o.z.",
        customer_slug: "skit",
        subdomain: "skit",
        uat_version: "2.1.0",
        prod_version: "2.1.0",
        uat_last_attempt_failed: false,
        prod_last_attempt_failed: false,
        uat_last_deploy_at: null,
        uat_last_deploy_detail: null,
        uat_last_deploy_warnings: [],
        prod_last_deploy_at: "2026-12-06T19:17:56Z",
        prod_last_deploy_detail: "OK Stavba z overeného commitu 8ece32d96a.",
        prod_last_deploy_warnings: [],
        uat_last_deploy_information: [],
        prod_last_deploy_information: [],
        prod_last_deploy_seconds: seconds,
        accepted_versions: ["2.1.0"],
        uat_url: null,
        prod_url: null,
      },
    ],
  };
}

describe("the row of the last deploy", () => {
  beforeEach(() => vi.mocked(getDeployMatrix).mockReset());

  it("⚠️ says how long the deploy took after its date and time", async () => {
    vi.mocked(getDeployMatrix).mockResolvedValue(matrix(1335));
    render(<DeployMatrixPage environment="prod" />);

    expect(await screen.findByText(fullText(/^nasadené \d\d\.\d\d\.2026 \d\d:\d\d · trvalo 22 min$/))).toBeInTheDocument();
  });

  it("a deploy recorded before the times says its date and time only", async () => {
    vi.mocked(getDeployMatrix).mockResolvedValue(matrix(null));
    render(<DeployMatrixPage environment="prod" />);

    expect(await screen.findByText(fullText(/^nasadené \d\d\.\d\d\.2026 \d\d:\d\d$/))).toBeInTheDocument();
    expect(screen.queryByText(/trvalo/)).toBeNull();
  });
});
