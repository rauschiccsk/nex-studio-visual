/**
 * DEV-1073 — a bank setting the app marks `# @uat-bank` says at its field that in UAT NEX Studio Visual writes the test
 * bank of UAT there: what the Manažér enters for the customer is the real bank, and only PROD gets it.
 * Director on the proposal of a test bank of UAT: „súhlasím“.
 */
import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

import CustomerSettingsFields from "@/components/customers/CustomerSettingsFields";
import type { CustomerSettingsContract } from "@/types/customer";

const contract: CustomerSettingsContract = {
  settings: [
    { key: "BANK_WEBDAV_URL", kind: "customer", required: false, label: "Adresa BusinessNet Connect", uat_bank: "webdav-url" },
    { key: "BANK_CLIENT_CERT_P12", kind: "customer", required: false, label: "Klientský certifikát", uat_bank: "" },
  ],
  problems: [],
  legacy_admin: false,
};

const UAT_BANK_WRITTEN = "V UAT sem NEX Studio Visual zapisuje skúšobnú banku UAT — hodnota zákazníka platí len v PROD.";

describe("CustomerSettingsFields — the test bank of UAT (DEV-1073)", () => {
  it("says it at the bank setting the cockpit writes in UAT, and only there", () => {
    render(
      <CustomerSettingsFields
        app="NEX DualBook"
        customer="MÁGERSTAV s.r.o."
        contract={contract}
        values={{}}
        onValue={vi.fn()}
        secrets={{}}
        onSecret={vi.fn()}
        storedSecrets={[]}
      />,
    );

    expect(screen.getByTestId("uat-bank-BANK_WEBDAV_URL")).toHaveTextContent(UAT_BANK_WRITTEN);
    expect(screen.queryByTestId("uat-bank-BANK_CLIENT_CERT_P12")).toBeNull();
    expect(screen.getAllByText(UAT_BANK_WRITTEN)).toHaveLength(1);
  });
});
