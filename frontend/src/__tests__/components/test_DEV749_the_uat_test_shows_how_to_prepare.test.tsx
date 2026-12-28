/**
 * DEV-749 / DEV-751 — the UAT test shows how a card's data come about before its steps (the preparation on the screens,
 * the files of the version's test set one click each), and before the test what every change needs. DEV-982 — on the
 * cards that replaced Sprievodca and the list „Čo otestovať“.
 *
 * 14.12.2026 NEX Inbox at MÁGERSTAV, change 10 of 71: the steps began with an invoice that did not exist; only a line of
 * test data said how to make it, and the documents were made by hand outside the cockpit. The Director: „Postup musí byť
 * systematický a vykonateľný.“ — „Nevidím šancu, že takto Nazar by vedel samostatne niečo spraviť.“
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

const { deploy } = vi.hoisted(() => ({
  deploy: {
    getUatGuide: vi.fn(),
    getUatChecks: vi.fn(),
    setUatCheck: vi.fn(),
    downloadUatTestFile: vi.fn(),
    downloadUatTestSet: vi.fn(),
  },
}));
vi.mock("@/services/api/deploy", () => deploy);

import UatCards from "@/components/deploy/UatCards";
import type { DeployMatrixRow, UatProgress } from "@/types/deploy";

const ROW = {
  customer_id: "c1",
  customer_name: "MÁGERSTAV s.r.o.",
  uat_version: "2.2.0",
  uat_versions_to_test: ["2.2.0"],
  uat_url: "https://uat-mager-inbox.icc.sk",
} as unknown as DeployMatrixRow;

const INVOICE = {
  title: "Faktúra v PDF sa prečíta",
  screen: "Faktúry → detail faktúry",
  data: "nová faktúra len v PDF",
  preparation: ["Pošli e-mailom do schránky inštalácie faktúru zo sady."],
  files: ["skuska/11-faktura.pdf"],
  steps: ["V ľavom paneli otvor „Faktúry“."],
  expected: ["Faktúra je prečítaná."],
};
const PLAIN = {
  title: "Zmenené nastavenie je zelené",
  screen: null,
  data: null,
  steps: ["Zmeň nastavenie."],
  expected: ["Je zelené."],
};

beforeEach(() => {
  for (const fn of Object.values(deploy)) fn.mockReset();
  window.sessionStorage.clear();
  deploy.getUatGuide.mockResolvedValue({
    version_number: "2.2.0",
    source: "guide",
    sections: [INVOICE, PLAIN],
    addresses: [],
    logins: [],
    changes: [],
  });
  deploy.getUatChecks.mockResolvedValue({
    version_number: "2.2.0",
    items: [INVOICE.title, PLAIN.title],
    checks: [],
    tested: 0,
    total: 2,
    untested: [INVOICE.title, PLAIN.title],
    broken: [],
    waiting: {},
  } as unknown as UatProgress);
  deploy.downloadUatTestFile.mockResolvedValue(undefined);
  deploy.downloadUatTestSet.mockResolvedValue(undefined);
});

const cards = () =>
  render(
    <UatCards appName="NEX Inbox" byTicket={false} slug="nex-inbox" rows={[ROW]} onAccept={vi.fn()} onProd={vi.fn()} />,
  );

describe("the UAT test shows how to prepare (DEV-749, DEV-751)", () => {
  it("a card says what to prepare before its steps and gives its file with one click", async () => {
    cards();
    fireEvent.click(await screen.findByRole("button", { name: /Faktúra v PDF sa prečíta/ }));

    const preparation = await screen.findByRole("region", { name: "Príprava" });
    expect(within(preparation).getByText("Najprv priprav")).toBeInTheDocument();
    expect(within(preparation).getByText("Pošli e-mailom do schránky inštalácie faktúru zo sady.")).toBeInTheDocument();
    fireEvent.click(within(preparation).getByRole("button", { name: "Stiahnuť 11-faktura.pdf" }));

    expect(deploy.downloadUatTestFile).toHaveBeenCalledWith("nex-inbox", "2.2.0", "skuska/11-faktura.pdf");
  });

  it("before the test, the overview says which changes need data and how, and gives the whole set", async () => {
    cards();

    const summary = await screen.findByText("Príprava skúšky — údaje potrebuje 1 z 2 zmien");
    fireEvent.click(summary);
    const list = screen.getByRole("list", { name: "Čo pripraviť" });
    expect(within(list).getByText("1. Faktúra v PDF sa prečíta")).toBeInTheDocument();
    expect(within(list).queryByText(/Zmenené nastavenie/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Stiahnuť celú skúšobnú sadu verzie 2.2.0" }));

    expect(deploy.downloadUatTestSet).toHaveBeenCalledWith("nex-inbox", "2.2.0");
  });

  it("a card with data and no preparation is said so in the overview", async () => {
    deploy.getUatGuide.mockResolvedValue({
      version_number: "2.2.0",
      source: "guide",
      sections: [{ ...INVOICE, preparation: [], files: [] }, PLAIN],
      addresses: [],
      logins: [],
      changes: [],
    });
    cards();
    fireEvent.click(await screen.findByRole("button", { name: /Faktúra v PDF sa prečíta/ }));

    fireEvent.click(await screen.findByText("Príprava skúšky — údaje potrebuje 1 z 2 zmien"));
    expect(screen.getByText("Návod nehovorí, ako údaje pripraviť.")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Príprava" })).toBeNull();
  });
});
