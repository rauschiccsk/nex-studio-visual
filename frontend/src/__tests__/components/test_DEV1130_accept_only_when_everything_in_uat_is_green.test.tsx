/**
 * DEV-1130 — „Akceptovať“ in a customer's UAT row is greyed with the server's sentence while a card to try in UAT is not
 * „Vyskúšané“, and lights up once a record anywhere on the screen makes everything green; the strip says why the deploy
 * to PROD cannot go instead of „čaká na nasadenie do PROD“; the acceptance question and the card that replaced older
 * ones say what DEV-1124 moved apart.
 *
 * 30.12.2026 NEX Finance 1.0.0 at MÁGERSTAV: accepted with 3 cards „Nefunguje“, the strip „Akceptované · čaká na
 * nasadenie do PROD“ although NEX DualBook, which the deploy needs, runs nowhere there in PROD. The Director's goal:
 * „Verzia bude pripravená na PROD ak je všetko zelené.“
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

const { changes } = vi.hoisted(() => ({
  changes: [] as ((change: { method: string; path: string }) => void)[],
}));
vi.mock("nex-shared", async (importOriginal) => ({
  ...(await importOriginal<typeof import("nex-shared")>()),
  onServerChange: (listener: (change: { method: string; path: string }) => void) => {
    changes.push(listener);
    return () => changes.splice(changes.indexOf(listener), 1);
  },
}));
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
  getUatChecks: vi.fn(() => new Promise(() => {})),
}));
const contextMock = { selectedProject: { slug: "nex-finance", name: "NEX Finance" } };
vi.mock("@/store/activeContextStore", () => ({
  useActiveContextStore: (selector: (s: typeof contextMock) => unknown) => selector(contextMock),
}));

import DeployMatrixPage from "@/components/deploy/DeployMatrixPage";
import { tabLine } from "@/lib/stripTab";
import { acceptanceTesting, combineProgress, replacesSaid } from "@/lib/uatTesting";
import { getDeployMatrix } from "@/services/api/deploy";
import type { StripTab } from "@/services/api/standing";
import type { DeployMatrix, UatProgress } from "@/types/deploy";

const WHY = "Akceptovať sa dá, až keď sú v UAT všetky karty vyskúšané — zostáva 3 z 15: nefunguje 3.";

function row(id: string, name: string, refusal: string | null) {
  return {
    customer_id: id,
    customer_name: name,
    customer_slug: id,
    subdomain: id,
    uat_version: "1.0.0",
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
    uat_versions_to_test: ["1.0.0"],
    uat_url: null,
    prod_url: null,
    acceptance_refusal: refusal,
  };
}

function matrix(...rows: ReturnType<typeof row>[]) {
  return {
    project_slug: "nex-finance",
    auth_mode: "password",
    verified_versions: ["1.0.0"],
    deployability: { cause: "ok", version_number: null, version_id: null, can_reverify: false },
    can_accept: true,
    can_deploy_prod: true,
    can_deploy: true,
    rows,
  } as unknown as DeployMatrix;
}

function rowOf(name: string): HTMLElement {
  return screen.getByText(name, { selector: "div" }).closest("tr") as HTMLElement;
}

beforeEach(() => {
  changes.length = 0;
  vi.mocked(getDeployMatrix)
    .mockReset()
    .mockResolvedValue(matrix(row("mager", "MÁGERSTAV s.r.o.", WHY), row("icc", "ICC s.r.o.", null)));
});

describe("„Akceptovať“ only when everything in UAT is green (DEV-1130)", () => {
  it("is greyed with the server's sentence, said under it too, and on where everything is green", async () => {
    render(<DeployMatrixPage environment="uat" />);
    await screen.findByText("MÁGERSTAV s.r.o.", { selector: "div" });

    const mager = within(rowOf("MÁGERSTAV s.r.o."));
    expect(mager.getByRole("button", { name: /Akceptovať/ })).toBeDisabled();
    expect(mager.getByRole("button", { name: /Akceptovať/ })).toHaveAttribute("title", WHY);
    expect(mager.getByText(WHY)).toBeInTheDocument();

    const icc = within(rowOf("ICC s.r.o."));
    expect(icc.getByRole("button", { name: /Akceptovať/ })).toBeEnabled();
    expect(icc.queryByText(/Akceptovať sa dá/)).not.toBeInTheDocument();
  });

  it("lights up when a card recorded anywhere on the screen makes everything green", async () => {
    render(<DeployMatrixPage environment="uat" />);
    await screen.findByText("MÁGERSTAV s.r.o.", { selector: "div" });
    const asked = vi.mocked(getDeployMatrix).mock.calls.length;
    vi.mocked(getDeployMatrix).mockResolvedValue(matrix(row("mager", "MÁGERSTAV s.r.o.", null)));

    act(() => changes.forEach((listener) => listener({ method: "PUT", path: "/customers/mager/uat-checks" })));

    await waitFor(() => expect(within(rowOf("MÁGERSTAV s.r.o.")).getByRole("button", { name: /Akceptovať/ })).toBeEnabled());
    expect(vi.mocked(getDeployMatrix).mock.calls.length).toBe(asked + 1);
  });

  it("another change on the server does not read the rows again", async () => {
    render(<DeployMatrixPage environment="uat" />);
    await screen.findByText("MÁGERSTAV s.r.o.", { selector: "div" });
    const asked = vi.mocked(getDeployMatrix).mock.calls.length;

    act(() => changes.forEach((listener) => listener({ method: "PUT", path: "/customers/mager" })));

    expect(vi.mocked(getDeployMatrix).mock.calls.length).toBe(asked);
  });
});

describe("the strip says why PROD cannot go (DEV-1130)", () => {
  const accepted = (over: Partial<StripTab> = {}): StripTab => ({
    project_id: "fin",
    project_name: "NEX Finance",
    project_slug: "nex-finance",
    version_id: "v-fin",
    version_number: "1.0.0",
    step: "prod_deploy",
    customers_on_uat: 1,
    customers_accepted: 1,
    ...over,
  });

  it("names what the deploy to PROD waits for, and says it waits for the deploy only when nothing else holds it", () => {
    expect(tabLine(accepted({ prod_blocked: "čaká na NEX DualBook v PROD" }))).toBe(
      "Akceptované · čaká na NEX DualBook v PROD",
    );
    expect(tabLine(accepted())).toBe("Akceptované · čaká na nasadenie do PROD");
  });
});

describe("what DEV-1124 moved apart, in words (DEV-1130)", () => {
  const progress = (version: string, over: Partial<UatProgress>): UatProgress =>
    ({ version_number: version, items: [], checks: [], tested: 0, total: 0, untested: [], broken: [], ...over }) as UatProgress;

  it("the acceptance question names the cards tried at the deployment to PROD, each with its version", () => {
    const combined = combineProgress([
      progress("0.9.0", { items: ["Export"], tested: 1, total: 1, at_deploy: ["Interval pošty."] }),
      progress("1.0.0", { items: ["Strop"], tested: 1, total: 1 }),
    ]);

    expect(combined.at_deploy).toEqual(["0.9.0: Interval pošty."]);
    expect(acceptanceTesting(combined)).toBe(
      "Otestované 2 z 2. Pri nasadení na PROD sa vyskúša: 0.9.0: Interval pošty. ",
    );
  });

  it("the card that replaced several older ones names each with its version", () => {
    expect(
      replacesSaid([
        { title: "Správa", version: "0.1.0" },
        { title: "Zmeniť", version: "0.2.0" },
      ]),
    ).toBe("Nahrádza karty „Správa“ (0.1.0), „Zmeniť“ (0.2.0) — tie sa už neskúšajú.");
    expect(replacesSaid([])).toBe("");
  });
});
