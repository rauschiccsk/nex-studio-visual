/**
 * DEV-1331 — a card the Manažér marked „Vyskúša sa v PROD“ in UAT (a thing outside the app) is offered at the
 * deployment to PROD of that customer and version, with why it waited; a „Nefunguje“ there files the ticket „Nefunguje
 * v PROD“ and the card says which. Director 01.01.2027: „ok“ to: „… karta sa presunie medzi skúšky pri nasadení do
 * PROD, tam sa naozaj vyskúša a pri zlyhaní z nej vznikne tiket“.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

const api = vi.hoisted(() => ({ getUatGuide: vi.fn(), getUatChecks: vi.fn(), setUatCheck: vi.fn() }));
vi.mock("@/services/api/deploy", () => api);

import DeployTimeChecks from "@/components/deploy/DeployTimeChecks";
import type { DeployMatrixRow, UatProgress } from "@/types/deploy";

const VERIFIED = ["0.3.0", "0.2.0"];
const BANK = "Import z banky";
const WHY = "Banka nemá skúšobné prostredie.";
const MOVE = { item: BANK, reason: WHY, moved_by: "Mária Manažérová", moved_at: "2027-01-01T10:00:00Z" };

const row = (over: Partial<DeployMatrixRow> = {}) =>
  ({
    customer_id: "c-mag",
    customer_name: "MÁGERSTAV s.r.o.",
    prod_version: "0.2.0",
    accepted_versions: ["0.3.0"],
    ...over,
  }) as unknown as DeployMatrixRow;

const progress = (over: Partial<UatProgress> = {}): UatProgress => ({
  version_number: "0.3.0",
  items: ["Export do CSV"],
  checks: [],
  tested: 0,
  total: 1,
  at_deploy: [BANK],
  moved: [MOVE],
  ...over,
});

beforeEach(() => {
  vi.clearAllMocks();
  api.getUatGuide.mockResolvedValue({
    version_number: "0.3.0",
    source: "guide",
    sections: [
      { title: BANK, steps: ["Načítaj výpis z banky."], expected: ["Platby sú spárované."], at_deploy: false },
      { title: "Export do CSV", steps: ["Klikni Export."], expected: ["Súbor sa stiahne."], at_deploy: false },
    ],
  });
  // 0.2.0 is on PROD already (its deployment brought nothing to try at it); 0.3.0 the deployment brings.
  api.getUatChecks.mockImplementation(async (_customer: string, version: string) =>
    version === "0.3.0" ? progress() : progress({ version_number: version, at_deploy: [], moved: [] }),
  );
});

describe("a card marked „Vyskúša sa v PROD“ at the deployment to PROD (DEV-1331)", () => {
  it("is offered with why it waited, not the cards tried in UAT", async () => {
    render(<DeployTimeChecks slug="nex-inbox" rows={[row()]} verified={VERIFIED} />);

    const panel = await screen.findByRole("region", { name: "Skúšky pri nasadení na PROD" });
    const card = (await within(panel).findByText(BANK)).closest("article") as HTMLElement;
    expect(card).toHaveTextContent("Načítaj výpis z banky.");
    expect(card).toHaveTextContent(
      "V UAT sa vyskúšať nedala — Banka nemá skúšobné prostredie (označil Mária Manažérová).",
    );
    expect(within(panel).queryByText("Export do CSV")).toBeNull();
    expect(api.getUatChecks).toHaveBeenCalledWith("c-mag", "0.3.0");
  });

  it("a „Nefunguje“ says the ticket it filed", async () => {
    api.setUatCheck.mockResolvedValue(
      progress({
        checks: [{ item: BANK, status: "broken", checked_by: "Mária Manažérová" } as never],
        moved: [{ ...MOVE, ticket: "DEV-501" }],
      }),
    );
    render(<DeployTimeChecks slug="nex-inbox" rows={[row()]} verified={VERIFIED} />);
    const card = (await screen.findByText(BANK)).closest("article") as HTMLElement;

    fireEvent.click(within(card).getByRole("button", { name: "Nefunguje" }));

    await waitFor(() =>
      expect(api.setUatCheck).toHaveBeenCalledWith("c-mag", {
        version_number: "0.3.0",
        item: BANK,
        status: "broken",
        note: null,
      }),
    );
    expect(await within(card).findByText("Tiket „Nefunguje v PROD“: DEV-501.")).toBeInTheDocument();
  });

  it("says why the ticket could not be filed", async () => {
    api.setUatCheck.mockResolvedValue(
      progress({
        checks: [{ item: BANK, status: "broken", checked_by: "Mária Manažérová" } as never],
        moved: [{ ...MOVE, ticket_error: "Tiket sa nepodarilo založiť: Plane neodpovedá." }],
      }),
    );
    render(<DeployTimeChecks slug="nex-inbox" rows={[row()]} verified={VERIFIED} />);
    const card = (await screen.findByText(BANK)).closest("article") as HTMLElement;

    fireEvent.click(within(card).getByRole("button", { name: "Nefunguje" }));

    expect(await within(card).findByText("Tiket sa nepodarilo založiť: Plane neodpovedá.")).toBeInTheDocument();
  });
});
