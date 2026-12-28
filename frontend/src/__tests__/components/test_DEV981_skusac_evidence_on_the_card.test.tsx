/**
 * DEV-981 — a card Skúšač UAT tried shows, where a person's record is shown, that Skúšač recorded it, what the screen
 * showed, the screenshot on request and the ticket it filed; a broken card with Skúšač's ticket is not offered a second
 * one, a card whose ticket could not be filed is — with why.
 *
 * 28.12.2026 the Director on the plan of Skúšač UAT, step 4 among them: „schvaľujem“.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render as rtlRender, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import type { ReactElement } from "react";
import "@testing-library/jest-dom/vitest";

import UatCards from "@/components/deploy/UatCards";
import { getUatChecks, getUatGuide } from "@/services/api/deploy";
import type { DeployMatrixRow, UatGuide, UatProgress } from "@/types/deploy";

vi.mock("@/services/api/deploy", () => ({ getUatGuide: vi.fn(), getUatChecks: vi.fn(), setUatCheck: vi.fn() }));
vi.mock("@/services/api/planeTickets", () => ({ filePreparedTicketApi: vi.fn() }));

const CARD = "Detail faktúry v Chrome 109";

function render(ui: ReactElement) {
  return rtlRender(
    <MemoryRouter initialEntries={["/uat"]}>
      <Routes>
        <Route path="/uat" element={ui} />
      </Routes>
    </MemoryRouter>,
  );
}

const ROWS = [
  {
    customer_id: "c1",
    customer_name: "MÁGERSTAV",
    uat_url: "https://uat-magerstav-inbox.icc.sk",
    uat_version: "1.8.0",
    uat_versions_to_test: ["1.8.0"],
  },
] as unknown as DeployMatrixRow[];

const GUIDE: UatGuide = {
  version_number: "1.8.0",
  source: "guide",
  sections: [{ title: CARD, steps: ["Otvor zoznam faktúr."], expected: ["Detail sa otvorí aj s PDF."] }],
  nothing_to_test: null,
  changes: [],
  logins: [{ customer_id: "c1", login: null }],
} as unknown as UatGuide;

function progress(check: Record<string, unknown>): UatProgress {
  const status = check.status as string;
  return {
    version_number: "1.8.0",
    items: [CARD],
    checks: [{ item: CARD, updated_at: "2026-12-28T21:00:00Z", ...check }],
    tested: status === "tested" ? 1 : 0,
    total: 1,
    untested: [],
    broken: status === "broken" ? [CARD] : [],
  } as unknown as UatProgress;
}

const BY_SKUSAC = {
  status: "broken",
  note: "PDF sa neotvorilo.",
  checked_by: "Skúšač UAT",
  skusac_result_id: "r1",
  quote: "Náhľad dokumentu sa nepodarilo načítať.",
  has_screenshot: true,
};

async function card(tester = false) {
  render(
    <UatCards
      appName="NEX Inbox"
      byTicket={false}
      slug="nex-inbox"
      rows={ROWS}
      tester={tester}
      onAccept={vi.fn()}
      onProd={vi.fn()}
    />,
  );
  // DEV-982: the card opens by a click to its result.
  const button = await screen.findByRole("button", { name: new RegExp(CARD) });
  fireEvent.click(button);
  return within(button.closest("li") as HTMLElement);
}

beforeEach(() => {
  vi.mocked(getUatGuide).mockReset().mockResolvedValue(GUIDE);
  vi.mocked(getUatChecks).mockReset();
});

describe("a card Skúšač UAT tried", () => {
  it("says Skúšač recorded it, with the quote, the screenshot and its ticket — no second ticket offered", async () => {
    vi.mocked(getUatChecks).mockResolvedValue(progress({ ...BY_SKUSAC, ticket: "DEV-12" }));
    const shown = await card();

    expect(await shown.findByText("Zapísal Skúšač UAT — Manažér výsledok môže zmeniť.")).toBeInTheDocument();
    // DEV-982: Skúšač's record says who once — not also as a person's „Zapísal … <kedy>“.
    expect(shown.queryByText(/^Zapísal Skúšač UAT \d/)).not.toBeInTheDocument();
    expect(shown.getByText("Na obrazovke: „Náhľad dokumentu sa nepodarilo načítať.“")).toBeInTheDocument();
    expect(shown.getByRole("button", { name: "Ukázať snímku" })).toBeInTheDocument();
    expect(shown.getByText("Tiket DEV-12 je v Plane tiketoch projektu.")).toBeInTheDocument();
    expect(shown.queryByRole("button", { name: "Pripraviť tiket" })).not.toBeInTheDocument();
    expect(shown.getByText(/Nefunguje: PDF sa neotvorilo\./)).toBeInTheDocument();
  });

  it("offers the ticket when Skúšač could not file it, and says why", async () => {
    vi.mocked(getUatChecks).mockResolvedValue(
      progress({ ...BY_SKUSAC, ticket_error: "Tiket sa nepodarilo založiť: Plane neodpovedá." }),
    );
    const shown = await card();

    expect(await shown.findByText("Tiket sa nepodarilo založiť: Plane neodpovedá.")).toBeInTheDocument();
    expect(shown.getByRole("button", { name: "Pripraviť tiket" })).toBeInTheDocument();
  });

  it("shows a UAT tester who recorded it and the quote, not the Manažér's screenshot", async () => {
    vi.mocked(getUatChecks).mockResolvedValue(progress({ ...BY_SKUSAC, ticket: "DEV-12" }));
    const shown = await card(true);

    expect(await shown.findByText("Zapísal Skúšač UAT.")).toBeInTheDocument();
    expect(shown.getByText("Na obrazovke: „Náhľad dokumentu sa nepodarilo načítať.“")).toBeInTheDocument();
    expect(shown.queryByRole("button", { name: "Ukázať snímku" })).not.toBeInTheDocument();
  });

  it("says nothing of Skúšač on a person's record", async () => {
    vi.mocked(getUatChecks).mockResolvedValue(progress({ status: "broken", note: "Biela stránka.", checked_by: "Z" }));
    const shown = await card();

    expect(await shown.findByText(/Nefunguje: Biela stránka\./)).toBeInTheDocument();
    expect(shown.queryByText(/Skúšač UAT/)).not.toBeInTheDocument();
    expect(shown.getByRole("button", { name: "Pripraviť tiket" })).toBeInTheDocument();
  });
});
