/**
 * DEV-728 — the UAT page's buttons name the app they open, and a token app's customer's NEX Manager in UAT is offered
 * beside it, with the sentence how to open the app as another person.
 * 11.12.2026 the Director at NEX Inbox's change 7: „…tu nie je odkaz na túto aplikáciu. Navrhujem, aby tlačídlo "Otvoriť
 * v UAT" napísal aj to čo otvoriť a v tomto prípade tam majú byť 2 tlačidlá…“ — on the proposal: „Súhlasím“.
 */
import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

vi.mock("@/lib/uatLaunch", () => ({ openUatApp: vi.fn(() => Promise.resolve(null)) }));

import { AsAnotherPerson, UatOpenButtons } from "@/components/deploy/UatOpenLinks";

const INBOX = "https://uat-mager-inbox.icc.sk";
const MANAGER = "https://uat-mager-manager.icc.sk";
const opening = (byTicket: boolean) => ({ slug: "nex-inbox", customerId: "c-mag", byTicket, onSaid: vi.fn() });

function page(appName: string, row: { uat_url: string | null; manager_uat_url?: string | null }, byTicket: boolean) {
  return render(
    <>
      <AsAnotherPerson appName={appName} row={row} byTicket={byTicket} />
      <UatOpenButtons appName={appName} row={row} opening={opening(byTicket)} className="b" />
    </>,
  );
}

describe("the buttons that open the customer's app in UAT (DEV-728)", () => {
  it("a token app: its own named button, its customer's NEX Manager, and how to open it as another person", () => {
    const { container } = page("NEX Inbox", { uat_url: INBOX, manager_uat_url: MANAGER }, true);

    expect(screen.getByRole("button", { name: "Otvoriť NEX Inbox v UAT" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Otvoriť NEX Manager v UAT" })).toHaveAttribute("href", MANAGER);
    expect(container.querySelector("[data-as-another-person]")).toHaveTextContent(
      "Odkazy otvárajú NEX Inbox na tvoje meno. Ako iný používateľ ho otvor z NEX Managera: tlačidlom „Otvoriť NEX " +
        "Manager v UAT“ sa prihlás ako ten používateľ a spusti NEX Inbox odtiaľ.",
    );
  });

  it("a token app whose customer has no NEX Manager in UAT says why it cannot open as another person", () => {
    const { container } = page("NEX Inbox", { uat_url: INBOX, manager_uat_url: null }, true);

    expect(screen.queryByRole("link", { name: "Otvoriť NEX Manager v UAT" })).toBeNull();
    expect(container.querySelector("[data-as-another-person]")).toHaveTextContent(
      "Odkazy otvárajú NEX Inbox na tvoje meno. NEX Manager tohto zákazníka v UAT nie je, preto sa ako iný používateľ " +
        "otvoriť nedá.",
    );
  });

  it("an app with its own sign-in: one named link, no NEX Manager and no sentence", () => {
    const { container } = page("NEX Finance", { uat_url: "https://uat-mager-finance.icc.sk", manager_uat_url: MANAGER }, false);

    expect(screen.getByRole("link", { name: "Otvoriť NEX Finance v UAT" })).toHaveAttribute(
      "href",
      "https://uat-mager-finance.icc.sk",
    );
    expect(screen.queryByRole("link", { name: "Otvoriť NEX Manager v UAT" })).toBeNull();
    expect(container.querySelector("[data-as-another-person]")).toBeNull();
  });
});
