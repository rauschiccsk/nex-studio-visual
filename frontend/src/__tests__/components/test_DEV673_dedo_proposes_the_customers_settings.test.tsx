/**
 * DEV-673 — values of the customer's settings Dedo proposes, taken with one click or turned down.
 *
 * 08.12.2026 Dedo handed twelve addresses of the NEX Genesis servers as a table and the Manažér copied them one by one.
 * Director: „Navrhni niečo aby som to nemusel takto po jednom copy-paste prenášať.“ — „Súhlasím, implementuj DEV-672 a
 * DEV-673.“
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

const api = vi.hoisted(() => ({
  getDedoSettingsProposal: vi.fn(),
  applyDedoSettingsProposal: vi.fn(),
  rejectDedoSettingsProposal: vi.fn(),
}));
vi.mock("@/services/api/customers", () => api);

import DedoSettingsProposalBar from "@/components/customers/DedoSettingsProposalBar";
import { ApiError } from "@/services/api";

const PROPOSAL = {
  id: "p-1",
  customer_id: "c-1",
  created_at: "2026-12-08T12:00:00Z",
  items: [
    { key: "GENESIS_URL_OFA", label: "Adresa servera odberateľských faktúr", current: "", proposed: "http://mock:9105" },
    { key: "GENESIS_URL_DDL", label: "GENESIS_URL_DDL", current: "http://stara:9106", proposed: "http://mock:9106" },
  ],
};

beforeEach(() => {
  api.getDedoSettingsProposal.mockReset().mockResolvedValue(PROPOSAL);
  api.applyDedoSettingsProposal.mockReset().mockResolvedValue({ id: "c-1", settings: { GENESIS_URL_OFA: "http://mock:9105" } });
  api.rejectDedoSettingsProposal.mockReset().mockResolvedValue(undefined);
});

describe("the bar", () => {
  it("says who proposes and shows each setting by its name, today's value and the proposed one", async () => {
    render(<DedoSettingsProposalBar customerId="c-1" onApplied={vi.fn()} />);

    expect(await screen.findByText("Dedo (náš technický tím) navrhuje 2 nastavenia")).toBeInTheDocument();
    expect(screen.getByText("Adresa servera odberateľských faktúr")).toBeInTheDocument();
    expect(screen.getByText("GENESIS_URL_OFA")).toBeInTheDocument();
    expect(screen.getByText("—")).toBeInTheDocument();
    expect(screen.getByText("http://stara:9106")).toBeInTheDocument();
    expect(screen.getByText("http://mock:9106")).toBeInTheDocument();
    expect(screen.getAllByText("GENESIS_URL_DDL")).toHaveLength(1); // a name that is the variable is not repeated
  });

  it("is not there when Dedo proposes nothing", async () => {
    api.getDedoSettingsProposal.mockResolvedValue(null);

    const { container } = render(<DedoSettingsProposalBar customerId="c-1" onApplied={vi.fn()} />);

    await waitFor(() => expect(api.getDedoSettingsProposal).toHaveBeenCalledWith("c-1"));
    expect(container).toBeEmptyDOMElement();
  });
});

describe("the Manažér decides", () => {
  it("Použiť takes the proposal on the screen and hands the customer back", async () => {
    const onApplied = vi.fn();
    render(<DedoSettingsProposalBar customerId="c-1" onApplied={onApplied} />);

    fireEvent.click(await screen.findByRole("button", { name: /Použiť/ }));

    await waitFor(() => expect(onApplied).toHaveBeenCalledWith({ id: "c-1", settings: { GENESIS_URL_OFA: "http://mock:9105" } }));
    expect(api.applyDedoSettingsProposal).toHaveBeenCalledWith("c-1", "p-1");
    expect(await screen.findByText("Použité: 2 nastavení od Deda je uložených pri zákazníkovi.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Použiť/ })).not.toBeInTheDocument();
  });

  it("Zamietnuť changes nothing and says so", async () => {
    const onApplied = vi.fn();
    render(<DedoSettingsProposalBar customerId="c-1" onApplied={onApplied} />);

    fireEvent.click(await screen.findByRole("button", { name: /Zamietnuť/ }));

    expect(await screen.findByText("Návrh od Deda je zamietnutý — nastavenia zákazníka sa nezmenili.")).toBeInTheDocument();
    expect(api.rejectDedoSettingsProposal).toHaveBeenCalledWith("c-1", "p-1");
    expect(onApplied).not.toHaveBeenCalled();
  });

  it("a proposal that changed meanwhile is said and the newer one is read", async () => {
    api.applyDedoSettingsProposal.mockRejectedValue(
      new ApiError(409, "Dedo medzitým navrhol novšie hodnoty; tento návrh už neplatí.", {
        detail: "Dedo medzitým navrhol novšie hodnoty; tento návrh už neplatí.",
      }),
    );
    const onApplied = vi.fn();
    render(<DedoSettingsProposalBar customerId="c-1" onApplied={onApplied} />);

    fireEvent.click(await screen.findByRole("button", { name: /Použiť/ }));

    expect(await screen.findByText("Dedo medzitým navrhol novšie hodnoty; tento návrh už neplatí.")).toBeInTheDocument();
    await waitFor(() => expect(api.getDedoSettingsProposal).toHaveBeenCalledTimes(2));
    expect(onApplied).not.toHaveBeenCalled();
  });
});

// --- in the row of UAT and PROD (Sprievodca): taken values do not deploy ----------------------------------------------

vi.mock("react-router-dom", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react-router-dom")>();
  return { ...actual, useNavigate: () => vi.fn() };
});
vi.mock("@/store/activeContextStore", () => ({
  useActiveContextStore: (selector: (s: { setSelectedProject: () => void }) => unknown) =>
    selector({ setSelectedProject: vi.fn() }),
}));

import DeployMissingPanel from "@/components/deploy/DeployMissingPanel";

describe("in the row of UAT and PROD", () => {
  it("Použiť reads the row again and starts no deploy", async () => {
    const onSaved = vi.fn(async () => {});
    const onProposalApplied = vi.fn();
    render(
      <DeployMissingPanel
        projectSlug="nex-dualbook"
        appName="NEX DualBook"
        customerId="c-1"
        customerName="MÁGERSTAV s.r.o."
        environment="uat"
        missing={{
          settings: [{ key: "GENESIS_URL_OFA", kind: "customer", label: "Adresa servera odberateľských faktúr" }],
          admin_password: false,
          apps: [],
          said: [],
        }}
        onSaved={onSaved}
        onProposalApplied={onProposalApplied}
      />,
    );

    fireEvent.click(await screen.findByRole("button", { name: /Použiť/ }));

    await waitFor(() => expect(onProposalApplied).toHaveBeenCalledTimes(1));
    expect(onSaved).not.toHaveBeenCalled();
  });
});
