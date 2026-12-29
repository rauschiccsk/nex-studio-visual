/**
 * DEV-1000 — a new customer's PROD is offered on MAGER, not on ANDROS.
 *
 * 29.12.2026 the Director: „…keď zakladám nový projekt vždy ponúka na PROD ANDROS server a musím prepnúť na MAGER, 90%
 * našich aplikácii majú server MAGER, preto nech default bude MAGER a nie ANDROS.“ The list of machines says which one
 * is the default; the new customer's form chooses it, whenever the list arrives. An edited customer shows its own.
 */

import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

import CustomersPage from "@/pages/CustomersPage";
import type { CustomerRead, ProdMachine } from "@/types/customer";

const { listCustomersMock, createCustomerMock, machinesMock, contextMock } = vi.hoisted(() => ({
  listCustomersMock: vi.fn(),
  createCustomerMock: vi.fn(),
  machinesMock: vi.fn(),
  contextMock: { selectedProject: { slug: "nex-finance", name: "NEX Finance" } },
}));

vi.mock("react-router-dom", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react-router-dom")>();
  return { ...actual, useNavigate: () => vi.fn() };
});
vi.mock("@/store/activeContextStore", () => ({
  useActiveContextStore: (selector: (s: typeof contextMock) => unknown) => selector(contextMock),
}));
vi.mock("@/services/api/customers", () => ({
  listCustomers: listCustomersMock,
  createCustomer: createCustomerMock,
  updateCustomer: vi.fn(),
  deleteCustomer: vi.fn(),
  listProdMachines: machinesMock,
  getCustomerSettingsContract: () => Promise.resolve({ settings: [], problems: [], legacy_admin: false }),
}));

const MACHINES: ProdMachine[] = [
  { value: "", label: "ANDROS", default: false },
  { value: "mager", label: "MAGER", default: true },
];

const ON_ANDROS: CustomerRead = {
  id: "cust-andros",
  project_id: "proj-fin",
  name: "ANDROS s.r.o.",
  slug: "andros",
  subdomain: "andros",
  integrations: null,
  notes: null,
  has_secret: false,
  settings: {},
  secret_settings_set: [],
  prod_host: "",
  prod_machine: "ANDROS",
  created_at: "2026-07-01T00:00:00Z",
  updated_at: "2026-07-01T00:00:00Z",
};

async function machineSelect(): Promise<HTMLSelectElement> {
  return (await screen.findByLabelText(/^Ostrý stroj \(PROD\)/)) as HTMLSelectElement;
}

function fillAndSave(): void {
  fireEvent.change(screen.getByPlaceholderText("ICC s.r.o."), { target: { value: "MÁGERSTAV s.r.o." } });
  fireEvent.change(screen.getAllByPlaceholderText("icc")[0]!, { target: { value: "magerstav" } }); // Skratka *
  fireEvent.click(screen.getByRole("button", { name: /Uložiť/ }));
}

describe("CustomersPage — a new customer is offered MAGER (DEV-1000)", () => {
  beforeEach(() => {
    listCustomersMock.mockReset().mockResolvedValue([ON_ANDROS]);
    createCustomerMock.mockReset().mockResolvedValue({ ...ON_ANDROS, id: "cust-new" });
    machinesMock.mockReset();
  });

  it("the new customer's form chooses MAGER and sends it", async () => {
    machinesMock.mockResolvedValue(MACHINES);
    render(<CustomersPage />);
    await screen.findByText("ANDROS s.r.o.");
    fireEvent.click(screen.getByRole("button", { name: /Pridať zákazníka/ }));

    const select = await machineSelect();
    await waitFor(() => expect(select.value).toBe("mager"));
    expect(select.selectedOptions[0]?.textContent).toBe("MAGER");

    fillAndSave();
    await waitFor(() => expect(createCustomerMock).toHaveBeenCalledTimes(1));
    expect(createCustomerMock).toHaveBeenCalledWith("nex-finance", expect.objectContaining({ prod_host: "mager" }));
  });

  it("the list arriving after the form opened still gives MAGER", async () => {
    let arrive: (m: ProdMachine[]) => void = () => {};
    machinesMock.mockReturnValue(new Promise<ProdMachine[]>((resolve) => (arrive = resolve)));
    render(<CustomersPage />);
    await screen.findByText("ANDROS s.r.o.");
    fireEvent.click(screen.getByRole("button", { name: /Pridať zákazníka/ }));

    arrive(MACHINES);

    await waitFor(async () => expect((await machineSelect()).value).toBe("mager"));
  });

  it("ANDROS chosen on purpose is sent as ANDROS", async () => {
    machinesMock.mockResolvedValue(MACHINES);
    render(<CustomersPage />);
    await screen.findByText("ANDROS s.r.o.");
    fireEvent.click(screen.getByRole("button", { name: /Pridať zákazníka/ }));
    const select = await machineSelect();
    await waitFor(() => expect(select.value).toBe("mager"));

    fireEvent.change(select, { target: { value: "" } });
    fillAndSave();

    await waitFor(() => expect(createCustomerMock).toHaveBeenCalledTimes(1));
    expect(createCustomerMock).toHaveBeenCalledWith("nex-finance", expect.objectContaining({ prod_host: "" }));
  });

  it("a customer on ANDROS opens with ANDROS — the default is for new customers only", async () => {
    machinesMock.mockResolvedValue(MACHINES);
    render(<CustomersPage />);
    fireEvent.click(await screen.findByTitle("Upraviť zákazníka"));

    const select = await machineSelect();
    await waitFor(() => expect(select.options.length).toBe(2));
    expect(select.value).toBe("");
  });
});
