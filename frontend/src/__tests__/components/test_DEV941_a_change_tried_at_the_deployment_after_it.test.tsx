/**
 * DEV-941 — the PROD page keeps offering a change tried at the deployment after the deployment, until its result is
 * recorded. 26.12.2026 NEX Websites for ICC s.r.o.: after „Nasadiť“ of 1.3.0 the panel „Skúšky pri nasadení“ vanished —
 * the card „Stránky a priečinky z verzie 1.1.0 ostali“ (version 1.2.0) is compared after the update, and there was no
 * place left to record it.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

const api = vi.hoisted(() => ({ getUatGuide: vi.fn(), getUatChecks: vi.fn(), setUatCheck: vi.fn() }));
vi.mock("@/services/api/deploy", () => api);

import DeployTimeChecks from "@/components/deploy/DeployTimeChecks";
import { versionsJustDeployed } from "@/lib/deployTimeChecks";
import type { DeployMatrixRow } from "@/types/deploy";

const VERIFIED = ["1.3.0", "1.2.0", "1.1.0", "1.0.1"];
const PAGES = "Stránky a priečinky z verzie 1.1.0 ostali";
const row = (over: Partial<DeployMatrixRow> = {}) =>
  ({
    customer_id: "c-icc",
    customer_name: "ICC s.r.o.",
    prod_version: "1.3.0",
    prod_previous_version: "1.1.0",
    accepted_versions: ["1.3.0"],
    ...over,
  }) as unknown as DeployMatrixRow;

const checks = (recorded: boolean) => ({
  version_number: "1.2.0",
  items: [PAGES],
  checks: recorded ? [{ item: PAGES, status: "tested", checked_by: "Zoltán Rausch" }] : [],
  waiting: {},
});

beforeEach(() => {
  vi.clearAllMocks();
  api.getUatGuide.mockImplementation(async (_slug: string, version: string) => ({
    version_number: version,
    source: "guide",
    sections:
      version === "1.2.0"
        ? [
            { title: PAGES, screen: "Weby", steps: ["V ľavom paneli kliknite na „Weby“."], expected: ["Všetko je na mieste."], at_deploy: true },
            { title: "Sprievodca prevedie pridaním stránky", steps: ["Klikni."], expected: ["Funguje."], at_deploy: false },
          ]
        : [{ title: `Zmena ${version}`, steps: ["Klikni."], expected: ["Funguje."], at_deploy: false }],
  }));
  api.getUatChecks.mockResolvedValue(checks(false));
  api.setUatCheck.mockResolvedValue(checks(true));
});

describe("the versions the last deployment to PROD brought (DEV-941)", () => {
  it("after the version PROD ran before, up to the one it runs, oldest first", () => {
    expect(versionsJustDeployed(row(), VERIFIED)).toEqual(["1.2.0", "1.3.0"]);
    expect(versionsJustDeployed(row({ prod_previous_version: null }), VERIFIED)).toEqual(["1.0.1", "1.1.0", "1.2.0", "1.3.0"]);
    expect(versionsJustDeployed(row({ prod_version: null, prod_previous_version: null }), VERIFIED)).toEqual([]);
    expect(versionsJustDeployed(row({ prod_previous_version: "0.9.0" }), VERIFIED)).toEqual(["1.3.0"]);
  });
});

describe("after the deployment the PROD page still offers what it brought (DEV-941)", () => {
  it("the change not recorded yet, with Funguje and Nefunguje, recorded for its version", async () => {
    render(<DeployTimeChecks slug="nex-websites" rows={[row()]} verified={VERIFIED} />);

    const panel = await screen.findByRole("region", { name: "Skúšky pri nasadení na PROD" });
    const card = (await within(panel).findByText(PAGES)).closest("article") as HTMLElement;
    expect(card).toHaveTextContent("Verzia 1.2.0");
    expect(within(card).getByRole("button", { name: "Nefunguje" })).toBeEnabled();
    expect(panel).toHaveTextContent("Nasadenie na PROD prebehlo — over výsledok týchto zmien a zapíš ho.");

    fireEvent.click(within(card).getByRole("button", { name: "Funguje" }));

    await waitFor(() =>
      expect(api.setUatCheck).toHaveBeenCalledWith("c-icc", { version_number: "1.2.0", item: PAGES, status: "tested", note: null }),
    );
    expect(await within(card).findByText("Funguje · Zoltán Rausch")).toBeInTheDocument();
  });

  it("nothing once every change the deployment brought has its result", async () => {
    api.getUatChecks.mockResolvedValue(checks(true));

    render(<DeployTimeChecks slug="nex-websites" rows={[row()]} verified={VERIFIED} />);

    await waitFor(() => expect(api.getUatChecks).toHaveBeenCalledWith("c-icc", "1.2.0"));
    expect(screen.queryByText(PAGES)).toBeNull();
    expect(screen.queryByRole("region", { name: "Skúšky pri nasadení na PROD — ICC s.r.o." })).toBeNull();
  });
});
