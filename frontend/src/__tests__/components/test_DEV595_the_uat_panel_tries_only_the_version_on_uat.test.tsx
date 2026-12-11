/**
 * DEV-595 — „Čo otestovať vo verzii“ records checks and prepares tickets only for a version the customer's UAT runs
 * (or carries, DEV-247). Another version's guide stays there to read, with the sentence which version UAT runs.
 *
 * 02.12.2026 Orthodox Typikon at SKIT o.z.: the panel opened on the newest verified version 1.1.1, the Manažér marked
 * its changes as not working and filed four tickets — 1.1.1 reached UAT only later; he had tried 1.1.0. Director on
 * the package: „Súhlasím, urob tiket, sprav balík aj z ostatných tiketov a implementuj ich naraz.“
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render as rtlRender, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import type { ReactElement } from "react";
import "@testing-library/jest-dom/vitest";

import UatGuidePanel from "@/components/deploy/UatGuidePanel";
import { getUatChecks, getUatGuide, setUatCheck } from "@/services/api/deploy";
import type { DeployMatrixRow, UatGuide, UatProgress } from "@/types/deploy";

vi.mock("@/services/api/deploy", () => ({ getUatGuide: vi.fn(), getUatChecks: vi.fn(), setUatCheck: vi.fn() }));
vi.mock("@/services/api/planeTickets", () => ({ filePreparedTicketApi: vi.fn() }));

const render = (ui: ReactElement) => rtlRender(ui, { wrapper: MemoryRouter });

const CHANGE = "Nový tropár a kondak vzniknú na svojom mieste";
const guide = (version: string): UatGuide =>
  ({
    version_number: version,
    source: "guide",
    sections: [{ title: CHANGE, screen: "Deň", data: null, steps: ["Klikni „Pridať časť“."], expected: ["Stojí pod tropárom."] }],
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

function rows(over: Partial<DeployMatrixRow>): DeployMatrixRow[] {
  return [
    {
      customer_id: "skit",
      customer_name: "SKIT o.z.",
      uat_url: "https://uat-skit-typikon.isnex.eu",
      uat_version: "1.1.0",
      uat_versions_to_test: ["1.1.0"],
      ...over,
    },
  ] as unknown as DeployMatrixRow[];
}

const panel = () => screen.getByRole("region", { name: "Čo otestovať vo verzii" });

beforeEach(() => {
  vi.mocked(getUatGuide).mockReset().mockImplementation((_slug, version) => Promise.resolve(guide(version)));
  vi.mocked(getUatChecks).mockReset().mockImplementation((_c, version) => Promise.resolve(progress(version)));
  vi.mocked(setUatCheck).mockReset();
});

describe("a version the customer's UAT does not run", () => {
  it("is there to read — its changes and steps — with no mark and no ticket, and the sentence which version runs", async () => {
    render(<UatGuidePanel appName="NEX Inbox" byTicket={false} slug="orthodox-typikon" versions={["1.1.1", "1.1.0"]} rows={rows({})} />);

    expect(await within(panel()).findByText(CHANGE)).toBeInTheDocument();
    expect(within(panel()).getByText("Klikni „Pridať časť“.")).toBeInTheDocument();
    expect(
      within(panel()).getByText(
        "Verzia 1.1.1 v UAT u zákazníka SKIT o.z. nebeží — beží tam 1.1.0. Návod si môžeš prečítať; skúšať a hlásiť, " +
          "čo nefunguje, sa dá, až keď ju tam nasadíš („Nasadiť“ v riadku zákazníka).",
      ),
    ).toBeInTheDocument();
    expect(within(panel()).queryByRole("checkbox", { name: "Vyskúšané" })).toBeNull();
    expect(within(panel()).queryByRole("button", { name: "Nefunguje" })).toBeNull();
    expect(setUatCheck).not.toHaveBeenCalled();
  });

  it("at a customer without a UAT installation says so", async () => {
    render(
      <UatGuidePanel appName="NEX Inbox"
        byTicket={false}
        slug="orthodox-typikon"
        versions={["1.1.1"]}
        rows={rows({ uat_url: null, uat_version: null, uat_versions_to_test: [] })}
      />,
    );

    expect(
      await within(panel()).findByText(
        "Verzia 1.1.1 v UAT u zákazníka SKIT o.z. nebeží — UAT tam ešte nie je. Návod si môžeš prečítať; skúšať a " +
          "hlásiť, čo nefunguje, sa dá, až keď ju tam nasadíš („Nasadiť“ v riadku zákazníka).",
      ),
    ).toBeInTheDocument();
    expect(within(panel()).queryByRole("button", { name: "Nefunguje" })).toBeNull();
  });
});

describe("a version the customer's UAT runs or carries", () => {
  it("is tried — marks, no sentence", async () => {
    render(<UatGuidePanel appName="NEX Inbox" byTicket={false} slug="orthodox-typikon" versions={["1.1.1", "1.1.0"]} rows={rows({})} />);
    fireEvent.change(await screen.findByLabelText("Verzia, ktorú skúšaš"), { target: { value: "1.1.0" } });

    expect(await within(panel()).findByRole("button", { name: "Nefunguje" })).toBeInTheDocument();
    expect(within(panel()).getByRole("checkbox", { name: "Vyskúšané" })).toBeInTheDocument();
    expect(within(panel()).queryByText(/nebeží/)).toBeNull();
  });

  it("an earlier version the UAT carries, picked alone, is tried too", async () => {
    render(
      <UatGuidePanel appName="NEX Inbox"
        byTicket={false}
        slug="orthodox-typikon"
        versions={["1.1.1", "1.1.0"]}
        rows={rows({ uat_version: "1.1.1", uat_versions_to_test: ["1.1.0", "1.1.1"] })}
      />,
    );
    fireEvent.change(await screen.findByLabelText("Verzia, ktorú skúšaš"), { target: { value: "1.1.0" } });

    expect(await within(panel()).findByRole("button", { name: "Nefunguje" })).toBeInTheDocument();
    expect(within(panel()).queryByText(/nebeží/)).toBeNull();
  });
});
