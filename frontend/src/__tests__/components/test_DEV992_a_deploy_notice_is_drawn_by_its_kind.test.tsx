/**
 * DEV-992 — a deploy's sentence is drawn by its kind: a warning (⚠, yellow) when the Manažér has to act or something does
 * not work; information (ℹ, neutral) when NEX Studio Visual did something by itself, or left it out on purpose while the
 * installation runs.
 *
 * 29.12.2026 the Director, the UAT page of NEX Knowledge 1.6.1 at ICC s.r.o.: „Na obrazovke sú žlté varovania, sú to
 * skutočne varovania alebo má to len informatívny charakter. Ak je to informácia, s ktorým ja nič nemám robiť tak potom
 * zobrazme to ako informáciu.“
 */

import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

import DeployMatrixPage from "@/components/deploy/DeployMatrixPage";
import { deployCustomer, getDeployMatrix } from "@/services/api/deploy";
import type { DeployMatrix, DeployMatrixRow, DeployResult } from "@/types/deploy";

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

const contextMock = { selectedProject: { slug: "nex-knowledge", name: "NEX Knowledge" } };
vi.mock("@/store/activeContextStore", () => ({
  useActiveContextStore: (selector: (s: typeof contextMock) => unknown) => selector(contextMock),
}));

const TOOK = "NEX Studio Visual prevzalo do inštalácie nastavenie verzie 1.6.1: backend (premenná A).";
const LEFT = "Projekt má služby, ktoré NEX Studio Visual do inštalácie nedoplnilo: data-owner — projekt ju mal už vo verzii.";
const ACT = "Prepojenie s NEX Knowledge: po jej nasadení nasaď znova aj túto aplikáciu.";
const FAILED = "Nastavenie zákazníka chýba.";

const WARNING_COLOUR = "text-[var(--color-state-warning-fg)]";
const NEUTRAL_COLOUR = "text-[var(--color-text-secondary)]";

function matrix(row: Partial<DeployMatrixRow> = {}): DeployMatrix {
  return {
    project_slug: "nex-knowledge",
    auth_mode: "password",
    verified_versions: ["1.6.1"],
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
        uat_version: "1.6.1",
        prod_version: null,
        uat_last_attempt_failed: false,
        prod_last_attempt_failed: false,
        uat_last_deploy_at: "2026-12-29T08:00:00Z",
        uat_last_deploy_detail: "OK",
        uat_last_deploy_warnings: [ACT],
        uat_last_deploy_information: [TOOK, LEFT],
        prod_last_deploy_at: null,
        prod_last_deploy_detail: null,
        prod_last_deploy_warnings: [],
        prod_last_deploy_information: [],
        accepted_versions: [],
        uat_url: null,
        prod_url: null,
        ...row,
      },
    ],
  };
}

function failed(warnings: string[], information: string[]): DeployResult {
  return {
    ok: false,
    event: {
      id: "evt-1",
      seq: 7,
      customer_id: "cust-1",
      project_id: "proj-1",
      version_number: "1.6.1",
      environment: "uat",
      event_type: "deploy",
      status: "failed",
      actor_id: "user-1",
      detail: "kontajner nenabehol",
      warnings,
      created_at: "2026-12-29T09:00:00Z",
      updated_at: "2026-12-29T09:00:00Z",
    },
    url: null,
    bumped_to: null,
    warnings,
    information,
  };
}

/** Each line of a deploy's sentences, as the page draws it: its kind, its sign and text, and its colour. */
function lines() {
  return Array.from(document.querySelectorAll<HTMLElement>("[data-kind]")).map((line) => [
    line.dataset.kind,
    line.textContent,
    line.classList.contains(WARNING_COLOUR) ? "yellow" : line.classList.contains(NEUTRAL_COLOUR) ? "neutral" : "?",
  ]);
}

beforeEach(() => {
  vi.mocked(getDeployMatrix).mockReset();
  vi.mocked(deployCustomer).mockReset();
});

/** DEV-997 — the sign of information in its emoji form (U+FE0F): alone, the page's font draws U+2139 as the letter „i“. */
const ICON = "\u2139\uFE0F";

describe("a deploy's sentences drawn by their kind (DEV-992)", () => {
  it("the row says the warning first and in yellow, then the information with its icon, neutral", async () => {
    vi.mocked(getDeployMatrix).mockResolvedValue(matrix());

    render(<DeployMatrixPage environment="uat" />);

    await screen.findByText(new RegExp(TOOK.slice(0, 40)));
    expect(lines()).toEqual([
      ["warning", `⚠ ${ACT}`, "yellow"],
      ["information", `${ICON} ${TOOK}`, "neutral"],
      ["information", `${ICON} ${LEFT}`, "neutral"],
    ]);
  });

  it("a deploy that said only information has nothing yellow", async () => {
    vi.mocked(getDeployMatrix).mockResolvedValue(matrix({ uat_last_deploy_warnings: [] }));

    render(<DeployMatrixPage environment="uat" />);

    await screen.findByText(new RegExp(TOOK.slice(0, 40)));
    expect(lines().map(([, , colour]) => colour)).toEqual(["neutral", "neutral"]);
    expect(screen.queryByText(/⚠/)).not.toBeInTheDocument();
  });

  it("a failed deploy says its own sentences by their kind too", async () => {
    vi.mocked(getDeployMatrix).mockResolvedValue(
      matrix({ uat_last_deploy_warnings: [], uat_last_deploy_information: [], uat_version: "1.6.0" }),
    );
    vi.mocked(deployCustomer).mockResolvedValueOnce(failed([FAILED], [TOOK]));

    render(<DeployMatrixPage environment="uat" />);
    fireEvent.click(await screen.findByRole("button", { name: /^Nasadiť$/ }));

    await screen.findByText(/Nasadenie zlyhalo/);
    expect(lines()).toEqual([
      ["warning", `⚠ ${FAILED}`, "yellow"],
      ["information", `${ICON} ${TOOK}`, "neutral"],
    ]);
  });
});
