/**
 * DEV-873 — a customer setting may have its own value for PROD.
 *
 * NEX DualBook for MÁGERSTAV has twelve addresses of NEX Genesis servers that exist only next to UAT; one value per
 * customer sent them to PROD too. Each field now says where its value holds; „Iná hodnota pre PROD“ opens a PROD field
 * (empty = the setting switched off in PROD), „Rovnaká ako v UAT“ takes it away again; a secret PROD value is
 * write-only. A required setting switched off in PROD is said in the list, and the row on PROD takes its PROD value.
 */

import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor, within } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

import CustomersPage from "@/pages/CustomersPage";
import DeployMissingPanel from "@/components/deploy/DeployMissingPanel";
import type { CustomerRead, CustomerSettingsContract } from "@/types/customer";

/** What a stored secret reads as (SecretInput) — the same asterisks for every secret. */
const STORED_MASK = "••••••••••";
const { listCustomersMock, updateCustomerMock, contractMock } = vi.hoisted(() => ({
  listCustomersMock: vi.fn(),
  updateCustomerMock: vi.fn(),
  contractMock: vi.fn(),
}));

vi.mock("react-router-dom", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react-router-dom")>();
  return { ...actual, useNavigate: () => vi.fn() };
});
vi.mock("@/store/activeContextStore", () => ({
  useActiveContextStore: (selector: (s: { selectedProject: { slug: string; name: string } }) => unknown) =>
    selector({ selectedProject: { slug: "nex-dualbook", name: "NEX DualBook" } }),
}));
vi.mock("@/services/api/customers", () => ({
  listCustomers: listCustomersMock,
  createCustomer: vi.fn(),
  updateCustomer: updateCustomerMock,
  deleteCustomer: vi.fn(),
  listProdMachines: () => Promise.resolve([]),
  getCustomerSettingsContract: contractMock,
  getDedoSettingsProposal: () => Promise.resolve(null),
}));

const MAIN = "Adresa hlavného servera NEX Genesis";
const KEY = "Kľúč k rozhraniu NEX Genesis";
const DUALBOOK: CustomerSettingsContract = {
  settings: [
    { key: "GENESIS_URL_MAIN", kind: "customer", required: true, label: MAIN, group: "Servery NEX Genesis" },
    { key: "GENESIS_API_KEY", kind: "customer_secret", required: false, label: KEY, group: "Servery NEX Genesis" },
  ],
  problems: [],
  legacy_admin: false,
};

const MAGER: CustomerRead = {
  id: "cust-mager",
  project_id: "proj-dualbook",
  name: "MÁGERSTAV s.r.o.",
  slug: "mager",
  subdomain: "mager",
  integrations: null,
  notes: null,
  has_secret: false,
  settings: { GENESIS_URL_MAIN: "http://genesis-test:8080" },
  secret_settings_set: ["GENESIS_API_KEY"],
  settings_prod: {},
  secret_settings_prod_set: [],
  secret_settings_prod_off: [],
  prod_host: "",
  prod_machine: "ANDROS",
  created_at: "2026-12-23T08:00:00Z",
  updated_at: "2026-12-23T08:00:00Z",
};

async function edit(customer: CustomerRead) {
  listCustomersMock.mockResolvedValue([customer]);
  updateCustomerMock.mockResolvedValue(customer);
  render(<CustomersPage />);
  fireEvent.click(await screen.findByTitle("Upraviť zákazníka"));
  await screen.findByLabelText(MAIN);
}

function field(key: string): HTMLElement {
  return screen.getByTestId(`prod-${key}`);
}

async function saved(): Promise<Record<string, unknown>> {
  fireEvent.click(screen.getByRole("button", { name: /Uložiť/ }));
  await waitFor(() => expect(updateCustomerMock).toHaveBeenCalledTimes(1));
  return updateCustomerMock.mock.calls[0]![1];
}

describe("CustomersPage — a PROD value of its own (DEV-873)", () => {
  beforeEach(() => {
    listCustomersMock.mockReset();
    updateCustomerMock.mockReset();
    contractMock.mockReset();
    contractMock.mockResolvedValue(DUALBOOK);
  });

  it("says one value holds in UAT and PROD until a PROD value is opened, then sends it", async () => {
    await edit(MAGER);
    expect(screen.getAllByText("Platí v UAT aj PROD.")).toHaveLength(2);
    expect(screen.queryByLabelText(`${MAIN} — hodnota pre PROD`)).not.toBeInTheDocument();

    fireEvent.click(screen.getAllByRole("button", { name: "Iná hodnota pre PROD" })[0]!);
    const prod = screen.getByLabelText(`${MAIN} — hodnota pre PROD`);
    expect(screen.getByText(/Prázdne pole = v PROD vypnuté/)).toBeInTheDocument();
    expect(screen.getByText(/platia v UAT aj PROD, okrem tých s vlastnou hodnotou pre PROD/)).toBeInTheDocument();
    fireEvent.change(prod, { target: { value: "http://genesis:8080" } });

    const payload = await saved();
    expect(payload.settings).toEqual({ GENESIS_URL_MAIN: "http://genesis-test:8080" });
    expect(payload.settings_prod).toEqual({ GENESIS_URL_MAIN: "http://genesis:8080" });
    expect(payload.secret_settings_prod).toEqual({});
  });

  it("an opened PROD value left empty switches the setting off in PROD — a required one says PROD will not deploy", async () => {
    await edit(MAGER);
    fireEvent.click(screen.getAllByRole("button", { name: "Iná hodnota pre PROD" })[0]!);

    expect(within(field("GENESIS_URL_MAIN")).getByText("v PROD vypnuté")).toBeInTheDocument();
    expect(within(field("GENESIS_URL_MAIN")).getByText("Povinné — PROD sa bez neho nenasadí.")).toBeInTheDocument();
    const payload = await saved();
    expect(payload.settings_prod).toEqual({ GENESIS_URL_MAIN: "" });
  });

  it("shows the PROD values the customer has, a secret only as stored, and keeps a stored secret nobody retyped", async () => {
    await edit({
      ...MAGER,
      settings_prod: { GENESIS_URL_MAIN: "http://genesis:8080" },
      secret_settings_prod_set: ["GENESIS_API_KEY"],
    });

    expect(screen.getByLabelText(`${MAIN} — hodnota pre PROD`)).toHaveValue("http://genesis:8080");
    const secret = screen.getByLabelText(`${KEY} — hodnota pre PROD`) as HTMLInputElement;
    expect(secret.type).toBe("password");
    expect(secret.value).toBe("");
    expect(secret.placeholder).toBe(STORED_MASK);
    expect(screen.getByText(/V PROD platí vlastná uložená hodnota/)).toBeInTheDocument();

    const payload = await saved();
    expect(payload.settings_prod).toEqual({ GENESIS_URL_MAIN: "http://genesis:8080" });
    // a stored PROD secret is kept, not overwritten
    expect(payload.secret_settings_prod).toEqual({});
  });

  it("„Rovnaká ako v UAT“ takes the PROD values away again", async () => {
    await edit({
      ...MAGER,
      settings_prod: { GENESIS_URL_MAIN: "http://genesis:8080" },
      secret_settings_prod_set: ["GENESIS_API_KEY"],
    });

    for (const button of screen.getAllByRole("button", { name: "Rovnaká ako v UAT" })) fireEvent.click(button);

    expect(screen.queryByLabelText(`${MAIN} — hodnota pre PROD`)).not.toBeInTheDocument();
    expect(screen.getAllByText("Platí v UAT aj PROD.")).toHaveLength(2);
    const payload = await saved();
    expect(payload.settings_prod).toEqual({ GENESIS_URL_MAIN: null });
    expect(payload.secret_settings_prod).toEqual({ GENESIS_API_KEY: null });
  });

  it("a stored PROD secret dropped and opened again is switched off in PROD unless a new one is typed", async () => {
    await edit({ ...MAGER, secret_settings_prod_set: ["GENESIS_API_KEY"] });

    fireEvent.click(screen.getByRole("button", { name: "Rovnaká ako v UAT" }));
    fireEvent.click(screen.getAllByRole("button", { name: "Iná hodnota pre PROD" })[1]!);

    expect(within(field("GENESIS_API_KEY")).getByText("v PROD vypnuté")).toBeInTheDocument();
    const payload = await saved();
    expect(payload.secret_settings_prod).toEqual({ GENESIS_API_KEY: "" });
  });

  it("the list says a required setting is switched off in PROD", async () => {
    listCustomersMock.mockResolvedValue([{ ...MAGER, settings_prod: { GENESIS_URL_MAIN: "" } }]);
    render(<CustomersPage />);

    expect(
      await screen.findByText(`V PROD vypnuté povinné nastavenia — PROD sa bez nich nenasadí: ${MAIN}`),
    ).toBeInTheDocument();
  });
});

describe("DeployMissingPanel — a setting switched off in PROD (DEV-873)", () => {
  beforeEach(() => {
    listCustomersMock.mockReset().mockResolvedValue([MAGER]);
    updateCustomerMock.mockReset().mockResolvedValue(MAGER);
  });

  it("takes its value as the PROD value, the base one stays", async () => {
    const onSaved = vi.fn().mockResolvedValue(undefined);
    render(
      <DeployMissingPanel
        projectSlug="nex-dualbook"
        appName="NEX DualBook"
        customerId="cust-mager"
        customerName="MÁGERSTAV s.r.o."
        environment="prod"
        missing={{
          settings: [{ key: "GENESIS_URL_MAIN", kind: "customer", label: MAIN, switched_off: true }],
          admin_password: false,
          apps: [],
          said: [],
        }}
        onSaved={onSaved}
        onProposalApplied={vi.fn()}
      />,
    );

    expect(screen.getByText(/hodnota sa uloží len pre PROD, UAT si nechá svoju/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(MAIN), { target: { value: "http://genesis:8080" } });
    fireEvent.click(screen.getByRole("button", { name: /Uložiť a nasadiť/ }));

    await waitFor(() => expect(onSaved).toHaveBeenCalled());
    expect(updateCustomerMock.mock.calls[0]![1]).toEqual({ settings_prod: { GENESIS_URL_MAIN: "http://genesis:8080" } });
  });
});
