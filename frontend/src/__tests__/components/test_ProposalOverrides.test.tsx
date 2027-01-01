/**
 * ProposalOverrides — the page of a version says what the person changed from the cockpit's proposal when he founded
 * it, and why (DEV-1329). A version founded as proposed, or another way, shows nothing.
 */

import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

import ProposalOverrides from "@/components/version/ProposalOverrides";
import { getVersionProposalApi } from "@/services/api/versions";

vi.mock("@/services/api/versions", () => ({ getVersionProposalApi: vi.fn() }));

const record = (overrides: { field: string; proposed: string | string[]; chosen: string | string[]; reason: string }[]) => ({
  chosen: {},
  overrides,
  created_at: "2027-01-01T09:00:00Z",
});

beforeEach(() => vi.clearAllMocks());

describe("ProposalOverrides (DEV-1329)", () => {
  it("names each field changed, what was proposed, what was chosen and the reason", async () => {
    vi.mocked(getVersionProposalApi).mockResolvedValue(
      record([
        { field: "kind", proposed: "fast_fix", chosen: "version", reason: "Zákazník chce aj nový prehľad." },
        { field: "upgrades", proposed: ["nex-app-kit"], chosen: [], reason: "Povýšime v ďalšej verzii." },
      ]),
    );

    render(<ProposalOverrides versionId="v-1" />);

    expect(await screen.findByText("Pri založení zmenené oproti návrhu NEX Studio Visual")).toBeInTheDocument();
    expect(
      screen.getByText(/navrhnuté Rýchla oprava, zvolené Riadna verzia — Zákazník chce aj nový prehľad\./),
    ).toBeInTheDocument();
    expect(screen.getByText(/navrhnuté nex-app-kit, zvolené bez povýšenia — Povýšime v ďalšej verzii\./)).toBeInTheDocument();
    expect(getVersionProposalApi).toHaveBeenCalledWith("v-1");
  });

  it.each([
    ["founded as proposed", record([])],
    ["founded another way", null],
  ])("a version %s shows nothing", async (_how, answer) => {
    vi.mocked(getVersionProposalApi).mockResolvedValue(answer);

    const { container } = render(<ProposalOverrides versionId="v-1" />);

    await waitFor(() => expect(getVersionProposalApi).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });
});
