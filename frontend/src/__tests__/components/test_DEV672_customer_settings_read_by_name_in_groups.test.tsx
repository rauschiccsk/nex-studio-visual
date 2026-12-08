/**
 * DEV-672 — the settings an app asks of each customer read by names in groups, the state of each in colour.
 *
 * 08.12.2026 the twelve addresses of the NEX Genesis servers for NEX DualBook at MÁGERSTAV stood as one grey list of
 * variables, each named twice. Director: „Je to neprehladné monotónne, prosím spraviť živšie s fabami.“ — on the proposal
 * „Súhlasím, založ tikety.“ — „Súhlasím, implementuj DEV-672 a DEV-673.“
 */
import { describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

import CustomerSettingsFields from "@/components/customers/CustomerSettingsFields";
import type { CustomerSetting, CustomerSettingsContract } from "@/types/customer";

function setting(over: Partial<CustomerSetting> & { key: string }): CustomerSetting {
  return { kind: "customer", required: false, label: over.key, labelled: true, group: "", hint: "", ...over };
}

const GROUPED: CustomerSettingsContract = {
  settings: [
    setting({
      key: "GENESIS_URL_OFA",
      label: "Adresa servera odberateľských faktúr",
      required: true,
      group: "Servery NEX Genesis",
      hint: "Napr. http://10.0.0.5:9105 — prázdne vypne načítanie faktúr.",
    }),
    setting({ key: "GENESIS_URL_DDL", label: "Adresa servera dodacích listov", required: true, group: "Servery NEX Genesis" }),
    setting({ key: "GENESIS_TIMEOUT_SECONDS", label: "Časový limit volania", group: "Servery NEX Genesis" }),
    setting({ key: "BANK_WEBDAV_PASSWORD", kind: "customer_secret", label: "Heslo k WebDAV banky", group: "Banka" }),
  ],
  problems: [],
  legacy_admin: false,
};

function show(contract: CustomerSettingsContract, values: Record<string, string> = {}, stored: string[] = []) {
  render(
    <CustomerSettingsFields
      app="NEX DualBook"
      customer="MÁGERSTAV s.r.o."
      contract={contract}
      values={values}
      onValue={vi.fn()}
      secrets={{}}
      onSecret={vi.fn()}
      storedSecrets={stored}
    />,
  );
}

function stateOf(label: string): string | null {
  return (screen.getByLabelText(label).closest("label") as HTMLElement).getAttribute("data-state");
}

describe("groups", () => {
  it("shows the app's groups by their names in file order, each with the count filled in", () => {
    show(GROUPED, { GENESIS_URL_OFA: "http://uat-mager-genesis-mock:9105" }, ["BANK_WEBDAV_PASSWORD"]);

    const genesis = screen.getByRole("region", { name: "Skupina Servery NEX Genesis" });
    const bank = screen.getByRole("region", { name: "Skupina Banka" });
    expect(genesis.compareDocumentPosition(bank) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(within(genesis).getByTestId("group-count")).toHaveTextContent("vyplnené 1 / 3");
    expect(within(bank).getByTestId("group-count")).toHaveTextContent("vyplnené 1 / 1");
  });

  it("gathers the settings of an app that names no group by the first word of their variables and says so", () => {
    show({
      settings: [setting({ key: "GENESIS_URL_OFA", labelled: false }), setting({ key: "BANK_WEBDAV_URL", labelled: false })],
      problems: [],
      legacy_admin: false,
    });

    expect(screen.getByRole("region", { name: "Skupina GENESIS_…" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Skupina BANK_…" })).toBeInTheDocument();
    expect(screen.getByText(/aplikácia ešte nepomenovala — slovenské názvy a skupiny doplní jej najbližšia verzia/)).toBeInTheDocument();
  });

  it("an app that names its groups gets no such note", () => {
    show(GROUPED);

    expect(screen.queryByText(/aplikácia ešte nepomenovala/)).not.toBeInTheDocument();
  });
});

describe("each field", () => {
  it("has its name, its sentence and its variable once", () => {
    show(GROUPED);

    expect(screen.getByLabelText("Adresa servera odberateľských faktúr")).toBeInTheDocument();
    expect(screen.getByText("Napr. http://10.0.0.5:9105 — prázdne vypne načítanie faktúr.")).toBeInTheDocument();
    expect(screen.getAllByText("GENESIS_URL_OFA")).toHaveLength(1);
  });

  it("a variable that is its own name is not written a second time", () => {
    show({ settings: [setting({ key: "GENESIS_URL_OFA", labelled: false })], problems: [], legacy_admin: false });

    expect(screen.getAllByText("GENESIS_URL_OFA")).toHaveLength(1);
  });

  it("says its state in colour and word: missing, filled, stored, optional", () => {
    show(GROUPED, { GENESIS_URL_OFA: "http://uat-mager-genesis-mock:9105" }, ["BANK_WEBDAV_PASSWORD"]);

    expect(stateOf("Adresa servera odberateľských faktúr")).toBe("filled");
    expect(stateOf("Adresa servera dodacích listov")).toBe("missing");
    expect(stateOf("Heslo k WebDAV banky")).toBe("stored");
    expect(stateOf("Časový limit volania")).toBe("optional");
    const missing = screen.getByLabelText("Adresa servera dodacích listov").closest("label") as HTMLElement;
    expect(within(missing).getByText("chýba")).toBeInTheDocument();
  });
});

describe("the summary", () => {
  it("counts the required settings still missing", () => {
    show(GROUPED, { GENESIS_URL_OFA: "x" });

    expect(screen.getByTestId("settings-summary")).toHaveTextContent(
      "Chýba 1 z 2 povinných nastavení — bez nich sa nasadenie nespustí.",
    );
  });

  it("says when every required one is there", () => {
    show(GROUPED, { GENESIS_URL_OFA: "x", GENESIS_URL_DDL: "y" });

    expect(screen.getByTestId("settings-summary")).toHaveTextContent("Všetky povinné nastavenia sú vyplnené.");
  });
});
