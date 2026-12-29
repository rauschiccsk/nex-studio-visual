/**
 * DEV-584, DEV-585 — the customer's row on UAT and PROD asks for what the customer lacks before the deploy, right
 * there: the settings the app requires (secrets hidden) with „Uložiť a nasadiť“, and the app of NEX Studio Visual the
 * deployed one needs at the same customer, with the way to it.
 *
 * Director 01.12.2026, on NEX Finance in Sprievodca's step UAT: „Ak nejaké nastavenia chýbajú Sprievodca musí ich
 * vypítať, aby nebolo potrebné opustiť Sprievodcu“ — on the proposal: „Súhlasím“.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render as rtlRender, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import "@testing-library/jest-dom/vitest";

import DeployMatrixPage from "@/components/deploy/DeployMatrixPage";
import { useCockpitUpdatingStore } from "@/pwa/cockpitUpdating";
import { listCustomers, updateCustomer } from "@/services/api/customers";
import { deployCustomer, getDeployMatrix } from "@/services/api/deploy";
import type { DeployMatrix, DeployMissing } from "@/types/deploy";

const nav = vi.hoisted(() => ({ navigate: vi.fn() }));
vi.mock("react-router-dom", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react-router-dom")>();
  return { ...actual, useNavigate: () => nav.navigate };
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
vi.mock("@/services/api/customers", () => ({ listCustomers: vi.fn(), updateCustomer: vi.fn() }));
vi.mock("@/services/api/versions", () => ({
  getTaskPlan: vi.fn(() => Promise.resolve({ plan: [], epic_count: 0, feat_count: 0, task_count: 0 })),
}));
vi.mock("@/services/api/pipeline", () => ({ postPipelineActionApi: vi.fn() }));

const context = vi.hoisted(() => ({
  selectedProject: { slug: "nex-finance", name: "NEX Finance" },
  setSelectedProject: vi.fn(),
}));
vi.mock("@/store/activeContextStore", () => ({
  useActiveContextStore: (selector: (s: typeof context) => unknown) => selector(context),
}));

const render = (ui: Parameters<typeof rtlRender>[0]) => rtlRender(ui, { wrapper: MemoryRouter });

const CLAUDE = "Ročný kód predplatného Claude (claude setup-token)";
const READY: DeployMissing = { settings: [], admin_password: false, apps: [], said: [] };

function matrix(uat: DeployMissing): DeployMatrix {
  return {
    project_slug: "nex-finance",
    auth_mode: "password",
    verified_versions: ["0.1.0"],
    deployability: { cause: "ok", version_number: null, version_id: null, can_reverify: false },
    can_accept: true,
    can_deploy_prod: true,
    can_deploy: true,
    rows: [
      {
        customer_id: "cust-mager",
        customer_name: "MÁGERSTAV s.r.o.",
        customer_slug: "mager",
        subdomain: "mager",
        uat_missing: uat,
        prod_missing: READY,
        uat_version: null,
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
        uat_older_versions: [],
        prod_older_versions: [],
        uat_url: null,
        prod_url: null,
      },
    ],
  } as unknown as DeployMatrix;
}

const deployButton = () => screen.findByRole("button", { name: /^Nasadiť/ });

beforeEach(() => {
  vi.mocked(getDeployMatrix).mockReset();
  vi.mocked(deployCustomer).mockReset().mockResolvedValue({ ok: true } as never);
  vi.mocked(listCustomers).mockReset().mockResolvedValue([
    { id: "cust-mager", settings: { SMTP_HOST: "posta.mager.sk" } },
  ] as never);
  vi.mocked(updateCustomer).mockReset().mockResolvedValue({} as never);
  nav.navigate.mockReset();
  context.setSelectedProject.mockReset();
  useCockpitUpdatingStore.setState({ updating: null, answered: true, newerVersion: false });
});

describe("a customer who lacks a setting", () => {
  const said = `Aplikácii NEX Finance u zákazníka MÁGERSTAV s.r.o. chýba ${CLAUDE} — doplň to priamo v jeho riadku.`;
  const claude: DeployMissing = {
    settings: [{ key: "CLAUDE_CODE_OAUTH_TOKEN", kind: "customer_secret", label: CLAUDE }],
    admin_password: false,
    apps: [],
    said: [said],
  };

  it("Nasadiť waits and says why; the row asks for it hidden; „Uložiť a nasadiť“ stores it and deploys", async () => {
    vi.mocked(getDeployMatrix).mockResolvedValue(matrix(claude));
    render(<DeployMatrixPage environment="uat" />);

    const deploy = await deployButton();
    expect(deploy).toBeDisabled();
    expect(deploy).toHaveAttribute("title", said);
    expect(screen.getByText(said)).toBeInTheDocument();
    // DEV-590: the fields say whose they are — MÁGERSTAV is a customer of four apps, each with its own settings.
    expect(screen.getByText("Nastavenia aplikácie NEX Finance pre zákazníka MÁGERSTAV s.r.o. — platia v UAT aj PROD")).toBeInTheDocument();
    const field = screen.getByLabelText(CLAUDE);
    expect(field).toHaveAttribute("type", "password");
    const save = screen.getByRole("button", { name: "Uložiť a nasadiť" });
    expect(save).toBeDisabled();

    fireEvent.change(field, { target: { value: "sk-ant-oat01-kod" } });
    fireEvent.click(save);

    await waitFor(() =>
      expect(updateCustomer).toHaveBeenCalledWith("cust-mager", {
        secret_settings: { CLAUDE_CODE_OAUTH_TOKEN: "sk-ant-oat01-kod" },
      }),
    );
    await waitFor(() =>
      expect(deployCustomer).toHaveBeenCalledWith("cust-mager", { version_number: "0.1.0", environment: "uat" }),
    );
  });

  it("a plain setting is added to what the customer has — the update replaces the whole map", async () => {
    vi.mocked(getDeployMatrix).mockResolvedValue(
      matrix({
        settings: [{ key: "FIRM_ICO", kind: "customer", label: "IČO firmy" }],
        admin_password: false,
        apps: [],
        said: ["Zákazníkovi MÁGERSTAV s.r.o. chýba IČO firmy — doplň to priamo v jeho riadku."],
      }),
    );
    render(<DeployMatrixPage environment="uat" />);

    await deployButton();
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "12345678" } });
    fireEvent.click(screen.getByRole("button", { name: "Uložiť a nasadiť" }));

    await waitFor(() =>
      expect(updateCustomer).toHaveBeenCalledWith("cust-mager", {
        settings: { SMTP_HOST: "posta.mager.sk", FIRM_ICO: "12345678" },
      }),
    );
  });

  it("the customer's admin password is asked for as such", async () => {
    vi.mocked(getDeployMatrix).mockResolvedValue(
      matrix({ settings: [], admin_password: true, apps: [], said: ["chýba heslo"] }),
    );
    render(<DeployMatrixPage environment="uat" />);

    await deployButton();
    fireEvent.change(screen.getByLabelText("Inicializačné heslo administrátora"), { target: { value: "Heslo-1" } });
    fireEvent.click(screen.getByRole("button", { name: "Uložiť a nasadiť" }));

    await waitFor(() => expect(updateCustomer).toHaveBeenCalledWith("cust-mager", { secret: "Heslo-1" }));
  });
});

describe("a customer at whom the needed app does not run", () => {
  const apps: DeployMissing = {
    settings: [{ key: "CLAUDE_CODE_OAUTH_TOKEN", kind: "customer_secret", label: CLAUDE }],
    admin_password: false,
    apps: [{ slug: "nex-dualbook", name: "NEX DualBook" }],
    said: ["NEX Finance potrebuje u zákazníka MÁGERSTAV s.r.o. najprv NEX DualBook v UAT."],
  };

  it("names it and leads to its own row; the settings are stored without a deploy that must fail", async () => {
    vi.mocked(getDeployMatrix).mockResolvedValue(matrix(apps));
    render(<DeployMatrixPage environment="uat" />);

    expect(await deployButton()).toBeDisabled();
    fireEvent.change(screen.getByLabelText(CLAUDE), { target: { value: "kod" } });
    fireEvent.click(screen.getByRole("button", { name: "Uložiť nastavenia" }));
    await waitFor(() => expect(updateCustomer).toHaveBeenCalled());
    expect(deployCustomer).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Otvoriť NEX DualBook — UAT" }));
    expect(context.setSelectedProject).toHaveBeenCalledWith({ slug: "nex-dualbook", name: "NEX DualBook" });
    expect(nav.navigate).toHaveBeenCalledWith("/uat");
  });
});

describe("a customer who lacks nothing", () => {
  it("deploys as before — no panel", async () => {
    vi.mocked(getDeployMatrix).mockResolvedValue(matrix(READY));
    render(<DeployMatrixPage environment="uat" />);

    expect(await deployButton()).toBeEnabled();
    expect(screen.queryByRole("region", { name: "Čo zákazníkovi chýba pred nasadením" })).toBeNull();
  });
});

describe("the customer form names the links NEX Studio Visual fills itself (DEV-585)", () => {
  it("asks nothing for them and says where they come from", async () => {
    const { default: CustomerSettingsFields } = await import("@/components/customers/CustomerSettingsFields");
    render(
      <CustomerSettingsFields
        app="NEX Finance"
        customer="MÁGERSTAV s.r.o."
        contract={{
          settings: [
            { key: "NEX_DUALBOOK_BASE_URL", kind: "app_url", required: true, label: "nex-dualbook" },
            {
              key: "NEX_DUALBOOK_API_KEY",
              kind: "app_secret",
              required: true,
              label: "nex-dualbook NEX_FINANCE_API_KEY",
            },
          ],
          problems: [],
          legacy_admin: false,
        }}
        values={{}}
        onValue={() => {}}
        secrets={{}}
        onSecret={() => {}}
        storedSecrets={[]}
      />,
    );

    expect(screen.queryByRole("textbox")).toBeNull();
    expect(
      screen.getByText(
        "Adresu aplikácie nex-dualbook (NEX_DUALBOOK_BASE_URL) doplní NEX Studio Visual samo pri nasadení — z jej " +
          "inštalácie u tohto zákazníka v tom istom prostredí (UAT z UAT, PROD z PROD). Bez nej sa táto aplikácia " +
          "nenasadí.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByText(/^Kľúč aplikácie nex-dualbook \(NEX_DUALBOOK_API_KEY\)/)).toBeInTheDocument();
  });
});
