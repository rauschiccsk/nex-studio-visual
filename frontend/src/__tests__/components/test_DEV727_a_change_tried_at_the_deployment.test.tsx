/**
 * DEV-727 — the changes tried at the moment of a deployment are offered on PROD, for the versions the deployment brings.
 * 11.12.2026 NEX Inbox 1.12.0 at MÁGERSTAV: „Ešte pred nasadením 1.12.0 si … poznač…“ in a UAT running 2.1.0. The
 * Director: „…absolútne nie je jasné čo máme robiť.“ — on the proposal: „Súhlasím“.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

const api = vi.hoisted(() => ({ getUatGuide: vi.fn(), getUatChecks: vi.fn(), setUatCheck: vi.fn() }));
vi.mock("@/services/api/deploy", () => api);

import DeployTimeChecks from "@/components/deploy/DeployTimeChecks";
import { versionsBrought } from "@/lib/deployTimeChecks";
import type { DeployMatrixRow } from "@/types/deploy";

const VERIFIED = ["2.1.0", "2.0.1", "2.0.0", "1.12.0", "1.11.0", "1.10.4"];
const MAIL = "Nastavenia pošty sa po nasadení preniesli z predošlej verzie";
const row = (over: Partial<DeployMatrixRow> = {}) =>
  ({
    customer_id: "c-mag",
    customer_name: "MÁGERSTAV s.r.o.",
    prod_version: "1.10.4",
    accepted_versions: [...VERIFIED],
    ...over,
  }) as unknown as DeployMatrixRow;

beforeEach(() => {
  vi.clearAllMocks();
  api.getUatGuide.mockImplementation(async (_slug: string, version: string) => ({
    version_number: version,
    source: "guide",
    sections:
      version === "1.12.0"
        ? [
            { title: MAIL, screen: "Nastavenia → Systém", steps: ["Ešte pred nasadením si poznač interval."], expected: ["Interval je ten istý."], at_deploy: true },
            { title: "Cenový strop je v eurách", steps: ["Zadaj 1,50."], expected: ["1,50"], at_deploy: false },
          ]
        : [{ title: `Zmena ${version}`, steps: ["Klikni."], expected: ["Funguje."], at_deploy: false }],
  }));
  api.getUatChecks.mockResolvedValue({ version_number: "1.12.0", items: [MAIL], checks: [], waiting: {} });
  api.setUatCheck.mockResolvedValue({
    version_number: "1.12.0",
    items: [MAIL],
    checks: [{ item: MAIL, status: "tested", checked_by: "Zoltán Rausch" }],
    waiting: {},
  });
});

describe("the versions a deployment to PROD brings (DEV-727)", () => {
  it("newer than PROD, up to the newest accepted, oldest first", () => {
    expect(versionsBrought(row(), VERIFIED)).toEqual(["1.11.0", "1.12.0", "2.0.0", "2.0.1", "2.1.0"]);
    expect(versionsBrought(row({ accepted_versions: ["2.0.0", "1.12.0"] }), VERIFIED)).toEqual(["1.11.0", "1.12.0", "2.0.0"]);
    expect(versionsBrought(row({ prod_version: "2.1.0" }), VERIFIED)).toEqual([]);
    expect(versionsBrought(row({ accepted_versions: [] }), VERIFIED)).toEqual([]);
  });
});

describe("the PROD page offers the changes tried at the deployment (DEV-727)", () => {
  it("only those changes, with their steps, and records the result for their version", async () => {
    render(<DeployTimeChecks slug="nex-inbox" rows={[row()]} verified={VERIFIED} />);

    const panel = await screen.findByRole("region", { name: "Skúšky pri nasadení na PROD" });
    const change = await within(panel).findByText(MAIL);
    const card = change.closest("article")!;
    expect(card).toHaveTextContent("Verzia 1.12.0");
    expect(card).toHaveTextContent("Ešte pred nasadením si poznač interval.");
    expect(within(panel).queryByText("Cenový strop je v eurách")).toBeNull();
    expect(panel.querySelectorAll("[data-deploy-time]")).toHaveLength(1);

    fireEvent.click(within(card as HTMLElement).getByRole("button", { name: "Funguje" }));

    await waitFor(() =>
      expect(api.setUatCheck).toHaveBeenCalledWith("c-mag", { version_number: "1.12.0", item: MAIL, status: "tested", note: null }),
    );
    expect(await within(card as HTMLElement).findByText("Funguje · Zoltán Rausch")).toBeInTheDocument();
  });

  it("nothing when the deployment brings no such change", async () => {
    // DEV-941: PROD went 2.0.0 → 2.0.1 — the last deployment brought no change tried at it either.
    render(
      <DeployTimeChecks
        slug="nex-inbox"
        rows={[row({ accepted_versions: ["2.1.0"], prod_version: "2.0.1", prod_previous_version: "2.0.0" })]}
        verified={VERIFIED}
      />,
    );

    await waitFor(() => expect(api.getUatGuide).toHaveBeenCalledWith("nex-inbox", "2.1.0"));
    expect(screen.queryByText(/Tieto zmeny sa dajú vyskúšať len pri nasadení/)).toBeNull();
  });
});
