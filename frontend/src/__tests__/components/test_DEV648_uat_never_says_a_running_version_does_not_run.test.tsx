/**
 * DEV-648 — the UAT guide never says a version „nebeží“ in UAT while it runs there; the test data of the pages carry the
 * versions to test as the server sends them.
 *
 * 06.12.2026, an independent review of every page of the cockpit: the UAT page said „Verzia 1.7.1 v UAT … nebeží —
 * beží tam 1.7.1.“ The sentence came whenever a version was not among the versions to test, without asking whether it
 * is the one UAT runs; the server always lists the version on UAT, the pages' test data did not. Director on the
 * ticket: „Súhlasím, založ oba.“
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render as rtlRender, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import type { ReactElement } from "react";
import "@testing-library/jest-dom/vitest";

import UatGuidePanel from "@/components/deploy/UatGuidePanel";
import { getUatChecks, getUatGuide } from "@/services/api/deploy";
import type { DeployMatrixRow, UatGuide, UatProgress } from "@/types/deploy";

vi.mock("@/services/api/deploy", () => ({ getUatGuide: vi.fn(), getUatChecks: vi.fn(), setUatCheck: vi.fn() }));
vi.mock("@/services/api/planeTickets", () => ({ filePreparedTicketApi: vi.fn() }));

const render = (ui: ReactElement) => rtlRender(ui, { wrapper: MemoryRouter });
const CHANGE = "Zoznam faktúr sa dá filtrovať";
const guide = (version: string) =>
  ({
    version_number: version,
    source: "guide",
    sections: [{ title: CHANGE, screen: "Faktúry", data: null, steps: ["Klikni „Filter“."], expected: ["Zoznam sa zúži."] }],
    nothing_to_test: null,
    changes: [],
    logins: [],
  }) as unknown as UatGuide;
const progress = (version: string): UatProgress => ({
  version_number: version,
  items: [CHANGE],
  checks: [],
  tested: 0,
  total: 1,
  untested: [CHANGE],
  broken: [],
});
const row = (over: Partial<DeployMatrixRow>) =>
  [{ customer_id: "mager", customer_name: "MÁGERSTAV", uat_url: "https://uat-mager-inbox.isnex.eu", ...over }] as unknown as DeployMatrixRow[];
const panel = () => screen.getByRole("region", { name: "Čo otestovať vo verzii" });

beforeEach(() => {
  vi.mocked(getUatGuide).mockReset().mockImplementation((_s, v) => Promise.resolve(guide(v)));
  vi.mocked(getUatChecks).mockReset().mockImplementation((_c, v) => Promise.resolve(progress(v)));
});

describe("the sentence that a version does not run in UAT", () => {
  it("⚠️ is never said of the version UAT runs — even when nothing is left to test there", async () => {
    render(
      <UatGuidePanel appName="NEX Inbox"
        byTicket={false}
        slug="nex-inbox"
        versions={["1.7.1"]}
        rows={row({ uat_version: "1.7.1", accepted_versions: ["1.7.1"], uat_versions_to_test: [] })}
      />,
    );

    expect(await within(panel()).findByText(CHANGE)).toBeInTheDocument();
    expect(within(panel()).queryByText(/nebeží/)).toBeNull();
  });

  it("is said when UAT runs another version", async () => {
    render(
      <UatGuidePanel appName="NEX Inbox"
        byTicket={false}
        slug="nex-inbox"
        versions={["1.7.1", "1.6.0"]}
        rows={row({ uat_version: "1.6.0", uat_versions_to_test: ["1.6.0"] })}
      />,
    );

    expect(await within(panel()).findByText(/Verzia 1\.7\.1 v UAT u zákazníka MÁGERSTAV nebeží — beží tam 1\.6\.0\./)).toBeInTheDocument();
  });
});

