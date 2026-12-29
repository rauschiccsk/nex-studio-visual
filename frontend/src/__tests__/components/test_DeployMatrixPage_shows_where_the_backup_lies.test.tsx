/**
 * DeployMatrixPage — where the database backup taken before the last deploy lies is said in „Celé hlásenie
 * nasadenia“, and only there (DEV-116, DEV-645).
 *
 * DEV-116 put the backup sentence into the row as a line of its own; DEV-493 added the whole report of the deploy,
 * collapsed, which carries the same sentence. The Director, 06.12.2026, at the PROD page of Orthodox Hermenia: „Na
 * obrazovke PROD nasdenia je jeden dlhý riadok, čo pre mňa nenesie žiadné podstatné informácie, chcel by som, aby
 * tento riadok bol presunutý do "Celé hládenia nasadenia"“. On the ticket: „Súhlasím“.
 */

import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, within } from "@testing-library/react";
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
}));

const contextMock = { selectedProject: { slug: "nex-inbox", name: "NEX Inbox" } };
vi.mock("@/store/activeContextStore", () => ({
  useActiveContextStore: (selector: (s: typeof contextMock) => unknown) => selector(contextMock),
}));

const BACKUP =
  "Záloha databázy pred nasadením: /opt/customers/mager/nex-inbox/pre-deploy-backups/nex-inbox-1.8.1-20261015T010000Z.dump " +
  "(1.4 MB, 52 položiek, sha256 abababababab…; obnova: pg_restore --clean --if-exists v databázovom kontajneri inštalácie). " +
  "Ponechaných je posledných 5 záloh.";

function matrix(detail: string | null, warnings: string[] = []): DeployMatrix {
  return {
    project_slug: "nex-inbox",
    auth_mode: "password",
    verified_versions: ["1.8.1"],
    deployability: { cause: "ok", version_number: null, version_id: null, can_reverify: false },
    can_accept: true,
    can_deploy_prod: true,
    can_deploy: true,
    rows: [
      {
        customer_id: "cust-1",
        customer_name: "MÁGERSTAV",
        customer_slug: "mager",
        subdomain: "magerstav",
        uat_version: "1.8.1",
        prod_version: "1.8.1",
        uat_last_attempt_failed: false,
        prod_last_attempt_failed: false,
        uat_last_deploy_at: null,
        uat_last_deploy_detail: null,
        uat_last_deploy_warnings: [],
        prod_last_deploy_at: "2026-10-15T01:05:00Z",
        prod_last_deploy_detail: detail,
        prod_last_deploy_warnings: warnings,
        uat_last_deploy_information: [],
        prod_last_deploy_information: [],
        accepted_versions: ["1.8.1"],
        uat_url: null,
        prod_url: null,
      },
    ],
  };
}

beforeEach(() => {
  vi.mocked(getDeployMatrix).mockReset();
});

describe("Kde leží záloha pred nasadením, povie Celé hlásenie nasadenia", () => {
  it("⚠️ veta o zálohe je len v Celom hlásení nasadenia, nie v riadku zvlášť; upozornenia ostávajú v riadku", async () => {
    vi.mocked(getDeployMatrix).mockResolvedValue(
      matrix(`OK ${BACKUP} Upratané na cieli — vyrovnávacia pamäť stavby: 0B.`, ["Kontrola po nasadení: pomalá odpoveď"]),
    );

    render(<DeployMatrixPage environment="prod" />);

    const report = (await screen.findByText("Celé hlásenie nasadenia")).closest("details")!;
    expect(within(report).getByText(/Záloha databázy pred nasadením: \/opt\/customers\/mager\/nex-inbox\//)).toBeInTheDocument();
    expect(within(report).getByText(/Ponechaných je posledných 5 záloh\./)).toBeInTheDocument();
    // Every place on the page that says it is inside the collapsed report — no line of its own in the row.
    const said = screen.getAllByText(/Záloha databázy pred nasadením/);
    expect(said).toHaveLength(1);
    expect(said[0]!.closest("details")).toBe(report);
    expect(screen.getByText(/nasadené/).nextElementSibling).toBe(report);
    expect(screen.getByText(/Kontrola po nasadení: pomalá odpoveď/)).toBeInTheDocument();
  });

  it("bez zálohy v hlásení riadok nič nevymýšľa", async () => {
    vi.mocked(getDeployMatrix).mockResolvedValue(matrix("OK"));

    render(<DeployMatrixPage environment="prod" />);

    expect(await screen.findByText(/nasadené/)).toBeInTheDocument();
    expect(screen.queryByText(/Záloha databázy/)).not.toBeInTheDocument();
  });
});
