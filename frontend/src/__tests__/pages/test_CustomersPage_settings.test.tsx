/**
 * DEV-72 — the customer form asks for what the app marks in its `.env.example`.
 *
 * 12.10.2026 the form had an admin password field (then called by another name) that career-asistent never read and a
 * raw JSON nobody read; the e-mail and password of the app's first admin had no field. Now the app's marked settings are
 * fields in its own words, a secret is write-only („uložené“), the initial admin password (DEV-300: one name,
 * ADMIN_PASSWORD_LABEL) is offered only to an app that reads it, and the list says which required setting a customer
 * still lacks.
 */

import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

import CustomersPage from "@/pages/CustomersPage";
import { ApiError } from "@/services/api";
import type { CustomerRead, CustomerSettingsContract } from "@/types/customer";
import { ADMIN_PASSWORD_LABEL } from "@/types/customer";


/** What a stored secret reads as (SecretInput) — the same asterisks for every secret. */
const STORED_MASK = "••••••••••";
const { listCustomersMock, createCustomerMock, updateCustomerMock, contractMock } = vi.hoisted(() => ({
  listCustomersMock: vi.fn(),
  createCustomerMock: vi.fn(),
  updateCustomerMock: vi.fn(),
  contractMock: vi.fn(),
}));

vi.mock("react-router-dom", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react-router-dom")>();
  return { ...actual, useNavigate: () => vi.fn() };
});
vi.mock("@/store/activeContextStore", () => ({
  useActiveContextStore: (selector: (s: { selectedProject: { slug: string; name: string } }) => unknown) =>
    selector({ selectedProject: { slug: "career-asistent", name: "Career Asistent" } }),
}));
vi.mock("@/services/api/customers", () => ({
  listCustomers: listCustomersMock,
  createCustomer: createCustomerMock,
  updateCustomer: updateCustomerMock,
  deleteCustomer: vi.fn(),
  // DEV-274: no other machine known — the form offers no choice of the PROD machine.
  listProdMachines: () => Promise.resolve([]),
  getCustomerSettingsContract: contractMock,
}));

const CAREER: CustomerSettingsContract = {
  settings: [
    { key: "APP_PUBLIC_URL", kind: "public_url", required: false, label: "APP_PUBLIC_URL" },
    { key: "BOOTSTRAP_ADMIN_EMAIL", kind: "customer", required: true, label: "E-mail prvého správcu" },
    { key: "BOOTSTRAP_ADMIN_PASSWORD", kind: "customer_secret", required: true, label: "Heslo prvého správcu" },
    { key: "SMTP_HOST", kind: "customer", required: false, label: "Server odchádzajúcej pošty" },
  ],
  problems: [],
  legacy_admin: false,
};

const ICC: CustomerRead = {
  id: "cust-icc",
  project_id: "proj-career",
  name: "ICC s.r.o.",
  slug: "icc",
  subdomain: "icc",
  integrations: null,
  notes: null,
  has_secret: true,
  settings: { BOOTSTRAP_ADMIN_EMAIL: "spravca@icc.sk" },
  secret_settings_set: [],
  prod_host: "",
  prod_machine: "ANDROS",
  created_at: "2026-10-12T08:00:00Z",
  updated_at: "2026-10-12T08:00:00Z",
};

describe("CustomersPage — the app's own settings (DEV-72)", () => {
  beforeEach(() => {
    listCustomersMock.mockReset();
    createCustomerMock.mockReset();
    updateCustomerMock.mockReset();
    contractMock.mockReset();
    contractMock.mockResolvedValue(CAREER);
  });

  it("names what a customer still lacks before a deploy", async () => {
    listCustomersMock.mockResolvedValue([ICC]);
    render(<CustomersPage />);

    expect(await screen.findByText("Pred nasadením doplň: Heslo prvého správcu")).toBeInTheDocument();
    expect(screen.queryByText(/inicializačné heslo uložené/)).not.toBeInTheDocument();
  });

  it("asks for the app's settings in its own words and not for a secret it never reads", async () => {
    listCustomersMock.mockResolvedValue([ICC]);
    render(<CustomersPage />);
    fireEvent.click(await screen.findByTitle("Upraviť zákazníka"));

    // DEV-590: the app and the customer are named, and where the settings hold.
    expect(
      await screen.findByText("Nastavenia aplikácie Career Asistent pre zákazníka ICC s.r.o. — platia v UAT aj PROD"),
    ).toBeInTheDocument();
    expect(screen.getByDisplayValue("spravca@icc.sk")).toBeInTheDocument();
    expect(screen.getByText("Heslo prvého správcu")).toBeInTheDocument();
    expect(screen.getByText(/APP_PUBLIC_URL\) dopĺňa NEX Studio Visual samo/)).toBeInTheDocument();
    expect(screen.queryByText(ADMIN_PASSWORD_LABEL)).not.toBeInTheDocument();
  });

  it("sends every plain setting and only the secrets typed in now", async () => {
    listCustomersMock.mockResolvedValue([{ ...ICC, secret_settings_set: ["BOOTSTRAP_ADMIN_PASSWORD"] }]);
    updateCustomerMock.mockResolvedValue(ICC);
    render(<CustomersPage />);
    fireEvent.click(await screen.findByTitle("Upraviť zákazníka"));

    // DEV-437: a stored secret reads as asterisks (STORED_MASK), still write-only for anyone but the Administrator.
    const password = (await screen.findByPlaceholderText(STORED_MASK)) as HTMLInputElement;
    expect(password.type).toBe("password");
    fireEvent.change(screen.getByDisplayValue("spravca@icc.sk"), { target: { value: "admin@icc.sk" } });
    fireEvent.click(screen.getByRole("button", { name: /Uložiť/ }));

    await waitFor(() => expect(updateCustomerMock).toHaveBeenCalledTimes(1));
    const payload = updateCustomerMock.mock.calls[0]![1];
    expect(payload.settings).toEqual({ BOOTSTRAP_ADMIN_EMAIL: "admin@icc.sk", SMTP_HOST: "" });
    expect(payload.secret_settings).toEqual({});
  });

  it("a Web project's administration address is filled in by the cockpit like the web's (DEV-164)", async () => {
    contractMock.mockResolvedValue({
      ...CAREER,
      settings: [
        ...CAREER.settings,
        { key: "ADMIN_PUBLIC_URL", kind: "public_url_admin", required: false, label: "ADMIN_PUBLIC_URL" },
      ],
    });
    listCustomersMock.mockResolvedValue([ICC]);
    render(<CustomersPage />);
    fireEvent.click(await screen.findByTitle("Upraviť zákazníka"));

    expect(await screen.findByText(/\(APP_PUBLIC_URL, ADMIN_PUBLIC_URL\) dopĺňa NEX Studio Visual samo/)).toBeInTheDocument();
    expect(screen.queryByDisplayValue("ADMIN_PUBLIC_URL")).not.toBeInTheDocument();
  });

  it("settings that could not be loaded are said, never passed off as an app that asks nothing (DEV-164)", async () => {
    // 22.10.2026: the contract answered 500 and the form showed the old admin password field and no field of the app's.
    contractMock.mockRejectedValue(new ApiError(500, "Internal Server Error"));
    listCustomersMock.mockResolvedValue([ICC]);
    render(<CustomersPage />);
    fireEvent.click(await screen.findByTitle("Upraviť zákazníka"));

    expect(
      await screen.findByText(/^Nastavenia, ktoré aplikácia pýta od zákazníka, sa nepodarilo načítať \(.+\)\. /),
    ).toBeInTheDocument();
    expect(screen.queryByText(ADMIN_PASSWORD_LABEL)).not.toBeInTheDocument();
  });

  it("an app that reads the initial admin password keeps the field, named and explained (DEV-300)", async () => {
    contractMock.mockResolvedValue({ settings: [], problems: [], legacy_admin: true });
    listCustomersMock.mockResolvedValue([ICC]);
    render(<CustomersPage />);
    fireEvent.click(await screen.findByTitle("Upraviť zákazníka"));

    expect(await screen.findByText("Inicializačné heslo administrátora")).toBeInTheDocument();
    expect(
      screen.getByText(
        "Heslo, s ktorým aplikácia pri inštalácii založí účet admin, keď správcu ešte nemá; správca si ho pri prvom " +
          "prihlásení zmení. Platí len pre tento projekt. Uloží sa bezpečne; zobraziť ho môže len Administrátor.",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText(/^Nastavenia aplikácie/)).not.toBeInTheDocument();
  });
});
