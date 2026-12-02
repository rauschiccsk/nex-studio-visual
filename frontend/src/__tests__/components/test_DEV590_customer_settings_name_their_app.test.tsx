/**
 * DEV-590 — the settings asked of a customer say which app they are for and that they hold in UAT and PROD alike.
 *
 * Director 01.12.2026, on the row MÁGERSTAV s.r.o. of NEX Finance on UAT asking for the yearly Claude code: „Pozri
 * snímok, nie je mi jasné pre ktorú aplikáciu treba vytvoriť Claude token“ — on the fix: „Súhlasím, založ tiket, ale
 * nerob, zaradíme do najbližšieho balíku tiketov.“ A company is a customer of each app apart (MÁGERSTAV of four).
 */
import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

import CustomerSettingsFields from "@/components/customers/CustomerSettingsFields";
import type { CustomerSettingsContract } from "@/types/customer";

const CONTRACT = {
  settings: [{ key: "CLAUDE_CODE_OAUTH_TOKEN", kind: "customer_secret", label: "Ročný kód Claude", required: true }],
  problems: [],
  legacy_admin: false,
} as unknown as CustomerSettingsContract;

function fields(customer: string) {
  return render(
    <CustomerSettingsFields
      app="NEX Finance"
      customer={customer}
      contract={CONTRACT}
      values={{}}
      onValue={vi.fn()}
      secrets={{}}
      onSecret={vi.fn()}
      storedSecrets={[]}
    />,
  );
}

describe("the settings of a customer", () => {
  it("name the app and the customer, and say they hold in UAT and PROD", () => {
    fields("MÁGERSTAV s.r.o.");

    expect(
      screen.getByText("Nastavenia aplikácie NEX Finance pre zákazníka MÁGERSTAV s.r.o. — platia v UAT aj PROD"),
    ).toBeInTheDocument();
  });

  it("of a customer not named yet still name the app", () => {
    fields("  ");

    expect(screen.getByText("Nastavenia aplikácie NEX Finance pre tohto zákazníka — platia v UAT aj PROD")).toBeInTheDocument();
  });
});
