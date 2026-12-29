/**
 * DEV-929 — a „UAT tester“ changes what the customer's UAT installation gets of the app's settings.
 *
 * Director 25.12.2026: „Súhlasím, chcem aby v UAT si mal právo všetko robiť. UAT je len testovcie prostredie.“ The server
 * narrows the change to the UAT values of the plain settings and keeps PROD as it was
 * (tests/test_DEV929_a_uat_tester_works_in_uat.py); these hold the window: only the values changed are sent, a secret is
 * named and never asked for, the heading says the change holds for UAT alone, and the row says when the installation
 * gets the values.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

const { customers } = vi.hoisted(() => ({
  customers: {
    getCustomerSettingsContract: vi.fn(),
    listCustomers: vi.fn(),
    updateCustomer: vi.fn(),
  },
}));
vi.mock("@/services/api/customers", () => customers);

import UatSettingsDialog, { UAT_SETTINGS_INTRO } from "@/components/deploy/UatSettingsDialog";
import { SECRET_BY_MANAZER } from "@/components/customers/CustomerSettingsFields";
import { ApiError } from "@/services/api";

const CONTRACT = {
  settings: [
    { key: "PLANE_URL", kind: "customer", required: true, label: "Adresa Plane" },
    { key: "SERVER_URL", kind: "customer", required: false, label: "Adresa servera" },
    { key: "PLANE_API_KEY", kind: "customer_secret", required: true, label: "Kľúč Plane" },
  ],
  problems: [],
  legacy_admin: false,
};
const CUSTOMER = {
  id: "c1",
  name: "ICC s.r.o.",
  settings: { PLANE_URL: "https://plane.test", SERVER_URL: "https://server.test" },
  secret_settings_set: ["PLANE_API_KEY"],
};

function open(onSaved = vi.fn(), onClose = vi.fn()) {
  render(
    <UatSettingsDialog
      projectSlug="nex-team-calendar"
      appName="NEX Team Calendar"
      customerId="c1"
      customerName="ICC s.r.o."
      onClose={onClose}
      onSaved={onSaved}
    />,
  );
  return { onSaved, onClose };
}

beforeEach(() => {
  for (const fn of Object.values(customers)) fn.mockReset();
  customers.getCustomerSettingsContract.mockResolvedValue(CONTRACT);
  customers.listCustomers.mockResolvedValue([CUSTOMER]);
  customers.updateCustomer.mockResolvedValue(CUSTOMER);
});

describe("the UAT settings of a tester", () => {
  it("says the change holds for UAT alone and names a secret without asking for it", async () => {
    open();

    const dialog = await screen.findByRole("dialog", { name: /Nastavenia UAT — ICC s.r.o./ });
    expect(within(dialog).getByText(UAT_SETTINGS_INTRO)).toBeInTheDocument();
    expect(
      within(dialog).getByText(
        "Nastavenia aplikácie NEX Team Calendar pre zákazníka ICC s.r.o. — zmena platí len pre UAT, PROD si ponechá doterajšie hodnoty",
      ),
    ).toBeInTheDocument();
    expect(await within(dialog).findByLabelText("Adresa Plane")).toHaveValue("https://plane.test");
    expect(within(dialog).getByTestId("secret-PLANE_API_KEY")).toHaveTextContent(SECRET_BY_MANAZER);
    expect(within(dialog).queryByLabelText("Kľúč Plane")).toBeNull();
  });

  it("sends only the values changed, for UAT", async () => {
    const { onSaved } = open();

    fireEvent.change(await screen.findByLabelText("Adresa Plane"), { target: { value: " https://127.0.0.1:9 " } });
    fireEvent.click(screen.getByRole("button", { name: "Uložiť pre UAT" }));

    await waitFor(() => expect(onSaved).toHaveBeenCalledOnce());
    expect(customers.updateCustomer.mock.calls).toEqual([["c1", { settings: { PLANE_URL: "https://127.0.0.1:9" } }]]);
  });

  it("a value taken away is sent empty", async () => {
    open();

    fireEvent.change(await screen.findByLabelText("Adresa servera"), { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Uložiť pre UAT" }));

    await waitFor(() => expect(customers.updateCustomer).toHaveBeenCalledOnce());
    expect(customers.updateCustomer.mock.calls[0]).toEqual(["c1", { settings: { SERVER_URL: "" } }]);
  });

  it("nothing changed — nothing to store", async () => {
    open();

    await screen.findByLabelText("Adresa Plane");
    expect(screen.getByRole("button", { name: "Uložiť pre UAT" })).toBeDisabled();
  });

  it("says why the server refused and stays open", async () => {
    customers.updateCustomer.mockRejectedValue(
      new ApiError(403, "Forbidden", { detail: "Konto s prístupom len do UAT mení v karte zákazníka len hodnoty nastavení pre UAT." }),
    );
    const { onSaved } = open();

    fireEvent.change(await screen.findByLabelText("Adresa Plane"), { target: { value: "https://x.test" } });
    fireEvent.click(screen.getByRole("button", { name: "Uložiť pre UAT" }));

    expect(await screen.findByText(/len hodnoty nastavení pre UAT/)).toBeInTheDocument();
    expect(onSaved).not.toHaveBeenCalled();
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });
});
