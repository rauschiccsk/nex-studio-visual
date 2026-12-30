/**
 * DEV-982 — under the UAT table, the cards of the version's UAT test: each says where it stands, opens by a click to the
 * whole description and the result, and is recorded right there. 28.12.2026 the Director: „Tie karty majú byť
 * rozklikateľné a v nich má byť kompletný zrozumiteľný popis testu a výsledok“.
 *
 * Kept from the list they replace — DEV-90: the agent's test guide, or an older version's release-note changes, with
 * the customer's UAT link and the login of its first admin; DEV-91: a change ticked off as tried, or marked as not
 * working, which prepares the ticket (DEV-492, DEV-624); DEV-340: the customer's address in place of the placeholder.
 */

import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render as rtlRender, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import type { ReactElement } from "react";
import "@testing-library/jest-dom/vitest";

import UatCards from "@/components/deploy/UatCards";
import { getUatChecks, getUatGuide, setUatCheck } from "@/services/api/deploy";
import { filePreparedTicketApi } from "@/services/api/planeTickets";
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

const PROGRESS: UatProgress = {
  version_number: "1.8.0",
  items: [CARD],
  checks: [],
  tested: 0,
  total: 1,
  untested: [CARD],
  broken: [],
};

const ROWS = [
  // DEV-595: a change is recorded only in a version the customer's UAT carries — MÁGERSTAV's runs 1.8.0.
  {
    customer_id: "c1",
    customer_name: "MÁGERSTAV",
    uat_url: "https://uat-magerstav-inbox.isnex.eu",
    uat_version: "1.8.0",
    uat_versions_to_test: ["1.8.0"],
  },
  { customer_id: "c2", customer_name: "Bez UAT", uat_url: null, uat_version: null },
] as unknown as DeployMatrixRow[];

const GUIDE: UatGuide = {
  version_number: "1.8.0",
  source: "guide",
  sections: [
    {
      title: CARD,
      screen: "Faktúry → detail",
      data: "faktúra EMOS",
      steps: ["Otvor zoznam faktúr.", "Klikni na faktúru EMOS."],
      expected: ["Detail sa otvorí aj s PDF."],
    },
  ],
  nothing_to_test: null,
  changes: [],
  logins: [
    { customer_id: "c1", login: "z@magerstav.sk" },
    { customer_id: "c2", login: null },
  ],
};

const cards = (rows: DeployMatrixRow[] = ROWS, slug = "nex-inbox") => (
  <UatCards appName="NEX Inbox" byTicket={false} slug={slug} rows={rows} onAccept={vi.fn()} onProd={vi.fn()} />
);

/** The card of a change, opened. */
async function open(title = CARD) {
  const button = await screen.findByRole("button", { name: new RegExp(title) });
  fireEvent.click(button);
  return within(button.closest("li") as HTMLElement);
}

beforeEach(() => {
  vi.mocked(getUatGuide).mockReset();
  vi.mocked(getUatChecks).mockReset().mockResolvedValue(PROGRESS);
  vi.mocked(setUatCheck).mockReset();
  window.localStorage.clear();
  window.sessionStorage.clear();
});

describe("the cards of the UAT test (DEV-982)", () => {
  it("shows each change as a closed card with where it stands, and opens it to the steps and what has to happen", async () => {
    vi.mocked(getUatGuide).mockResolvedValue(GUIDE);
    render(cards());

    const button = await screen.findByRole("button", { name: /Detail faktúry v Chrome 109/ });
    expect(button).toHaveAttribute("aria-expanded", "false");
    expect(button).toHaveTextContent("1. Detail faktúry v Chrome 109Čaká");
    expect(screen.queryByText("Otvor zoznam faktúr.")).not.toBeInTheDocument();

    const card = await open();

    expect(button).toHaveAttribute("aria-expanded", "true");
    expect(
      within(card.getByRole("list"))
        .getAllByRole("listitem")
        .map((li) => li.textContent),
    ).toEqual(["Otvor zoznam faktúr.", "Klikni na faktúru EMOS."]);
    expect(card.getByText("Očakávané: Detail sa otvorí aj s PDF.")).toBeInTheDocument();
    expect(card.getByText(/Obrazovka: Faktúry → detail/)).toBeInTheDocument();
    expect(card.getByText("Ešte nikto nevyskúšal.")).toBeInTheDocument();
    fireEvent.click(button);
    expect(screen.queryByText("Otvor zoznam faktúr.")).not.toBeInTheDocument();
  });

  it("is for the version the customer's UAT runs, with its link and the login, and counts the cards", async () => {
    vi.mocked(getUatGuide).mockResolvedValue(GUIDE);
    render(cards());

    expect(await screen.findByRole("heading", { name: "Skúšky verzie 1.8.0" })).toBeInTheDocument();
    expect(getUatGuide).toHaveBeenCalledWith("nex-inbox", "1.8.0");
    expect(getUatGuide).toHaveBeenCalledTimes(1);
    expect(getUatChecks).toHaveBeenCalledWith("c1", "1.8.0");
    expect(screen.getByText(/^u/)).toHaveTextContent("u MÁGERSTAV");
    expect(screen.getByRole("link", { name: "Otvoriť NEX Inbox v UAT" })).toHaveAttribute(
      "href",
      "https://uat-magerstav-inbox.isnex.eu",
    );
    expect(await screen.findByText("prihlásenie: z@magerstav.sk")).toBeInTheDocument();
    expect(await screen.findByText("Čaká 1")).toBeInTheDocument();
    expect(screen.queryByText(/Bez UAT/)).toBeNull();
  });

  it("shows an older version's release-note changes and says the guide did not exist", async () => {
    vi.mocked(getUatGuide).mockResolvedValue({
      ...GUIDE,
      source: "release_notes",
      sections: [],
      changes: ["Export do CSV pri zozname faktúr.", "Rýchlejšie hľadanie."],
    });
    // DEV-1124: the cards on the page are the ones the server names to try (``items``).
    const items = ["Export do CSV pri zozname faktúr.", "Rýchlejšie hľadanie."];
    vi.mocked(getUatChecks).mockResolvedValue({ ...PROGRESS, items, total: 2, untested: items });
    render(cards());

    expect(await screen.findByText(/Návod na skúšku pre túto verziu nevznikol/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Export do CSV pri zozname faktúr\./ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Rýchlejšie hľadanie\./ })).toBeInTheDocument();
  });

  it("says when there is nothing to try, and when there is nothing to show", async () => {
    vi.mocked(getUatGuide).mockResolvedValue({ ...GUIDE, sections: [], nothing_to_test: "oprava len v skúškach CI." });
    const { unmount } = render(cards());
    expect(await screen.findByText("Nie je čo skúšať: oprava len v skúškach CI.")).toBeInTheDocument();
    unmount();

    vi.mocked(getUatGuide).mockResolvedValue({ ...GUIDE, source: "none", sections: [] });
    render(cards());
    expect(await screen.findByText(/nemá návod na skúšku ani poznámky k vydaniu/)).toBeInTheDocument();
  });

  it("is not there when no customer's UAT runs a version", () => {
    const { container } = render(cards([ROWS[1]!]));

    expect(container).toBeEmptyDOMElement();
    expect(getUatGuide).not.toHaveBeenCalled();
  });

  // ── DEV-340 ─────────────────────────────────────────────────────────────────────────────────────────────────

  it("shows the full address of the customer being tried in place of the guide's placeholder, as a link", async () => {
    const tataUrl = "https://uat-tata-author-asistent.int.isnex.eu";
    vi.mocked(getUatGuide).mockResolvedValue({
      ...GUIDE,
      sections: [
        {
          title: "Stav aplikácie",
          screen: "prehliadač, adresa inštalácie (napríklad `https://<adresa-inštalácie>/api/v1/health`)",
          data: null,
          steps: ["Otvor https://<adresa-inštalácie>/api/v1/health."],
          expected: ["ukáže sa verzia 1.0.1"],
        },
      ],
      addresses: [
        { customer_id: "tata", placeholder: "<adresa-inštalácie>", url: tataUrl },
        { customer_id: "new", placeholder: "<adresa-inštalácie>", url: "https://uat-new-author-asistent.int.isnex.eu" },
      ],
    });
    const rows = [
      { customer_id: "tata", customer_name: "TATA", uat_url: tataUrl, uat_version: "1.0.1" },
    ] as unknown as DeployMatrixRow[];
    // DEV-1124: the cards on the page are the ones the server names to try (``items``).
    vi.mocked(getUatChecks).mockResolvedValue({ ...PROGRESS, version_number: "1.0.1", items: ["Stav aplikácie"] });
    render(cards(rows, "author-asistent"));

    const card = await open("Stav aplikácie");
    const links = card.getAllByRole("link", { name: `${tataUrl}/api/v1/health` });
    expect(links.map((a) => a.getAttribute("href"))).toEqual([`${tataUrl}/api/v1/health`, `${tataUrl}/api/v1/health`]);
    expect(card.getByText(/Obrazovka:/).textContent).toBe(
      `Obrazovka: prehliadač, adresa inštalácie (napríklad ${tataUrl}/api/v1/health)`,
    );
    expect(card.getByRole("heading").closest("li")!.textContent).not.toContain("<adresa-inštalácie>");
  });

  // ── DEV-91 ──────────────────────────────────────────────────────────────────────────────────────────────────

  it("ticks a change off as tried, and the card and the count say so", async () => {
    vi.mocked(getUatGuide).mockResolvedValue(GUIDE);
    vi.mocked(setUatCheck).mockResolvedValue({
      ...PROGRESS,
      checks: [
        {
          item: CARD,
          status: "tested",
          note: null,
          checked_by: "Mária Manažérová",
          updated_at: "2026-12-28T21:00:00Z",
        },
      ],
      tested: 1,
      untested: [],
    });
    render(cards());
    const card = await open();

    fireEvent.click(await card.findByRole("checkbox", { name: "Vyskúšané" }));

    await waitFor(() =>
      expect(setUatCheck).toHaveBeenCalledWith("c1", {
        version_number: "1.8.0",
        item: CARD,
        status: "tested",
        note: null,
      }),
    );
    expect(await screen.findByText("Vyskúšané 1")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Detail faktúry/ })).toHaveTextContent("Vyskúšané");
    expect(card.getByText("✓ Vyskúšané")).toBeInTheDocument();
    expect(card.getByText(/^Zapísal Mária Manažérová \d/)).toBeInTheDocument();
  });

  it("turns a change that does not work into a ticket he files himself — nothing starts (DEV-492)", async () => {
    vi.mocked(getUatGuide).mockResolvedValue(GUIDE);
    vi.mocked(setUatCheck).mockResolvedValue({ ...PROGRESS, broken: [CARD] });
    render(cards());
    const card = await open();
    fireEvent.click(await card.findByRole("button", { name: "Nefunguje" }));
    fireEvent.change(card.getByLabelText("Čo sa stalo?"), { target: { value: "Biela stránka." } });

    fireEvent.click(card.getByRole("button", { name: "Pripraviť tiket" }));

    expect(await screen.findByRole("dialog", { name: "Založiť tiket" })).toBeInTheDocument();
    expect(setUatCheck).toHaveBeenCalledWith("c1", {
      version_number: "1.8.0",
      item: CARD,
      status: "broken",
      note: "Biela stránka.",
    });
    expect(screen.getByLabelText("Názov tiketu")).toHaveValue(`Nefunguje v UAT: ${CARD}`);
    const text = (screen.getByLabelText("Text tiketu") as HTMLTextAreaElement).value;
    expect(text).toContain(`V UAT u zákazníka MÁGERSTAV vo verzii 1.8.0 nefunguje: ${CARD}.`);
    expect(text).toContain("Čo sa stalo: Biela stránka.");
  });

  it("the ticket filed from a change that does not work remembers the change, the customer and the version (DEV-624)", async () => {
    vi.mocked(getUatGuide).mockResolvedValue(GUIDE);
    vi.mocked(setUatCheck).mockResolvedValue({ ...PROGRESS, broken: [CARD] });
    vi.mocked(filePreparedTicketApi).mockResolvedValue({ identifier: "DEV-700", url: "https://plane.test/DEV-700" });
    render(cards());
    const card = await open();
    fireEvent.click(await card.findByRole("button", { name: "Nefunguje" }));
    fireEvent.change(card.getByLabelText("Čo sa stalo?"), { target: { value: "Biela stránka." } });
    fireEvent.click(card.getByRole("button", { name: "Pripraviť tiket" }));
    await screen.findByRole("dialog", { name: "Založiť tiket" });
    fireEvent.click(screen.getByLabelText(/Oprava chyby v dodanom kóde/));

    fireEvent.click(screen.getByRole("button", { name: "Založiť tiket" }));

    await waitFor(() =>
      expect(filePreparedTicketApi).toHaveBeenCalledWith(
        "nex-inbox",
        expect.objectContaining({
          source: "uat",
          uat_check: { customer_id: "c1", version_number: "1.8.0", item: CARD },
        }),
      ),
    );
  });

  it("shows a change that does not work with what happened and who found it, and takes the record back", async () => {
    vi.mocked(getUatGuide).mockResolvedValue(GUIDE);
    vi.mocked(getUatChecks).mockResolvedValue({
      ...PROGRESS,
      checks: [
        { item: CARD, status: "broken", note: "Biela stránka.", checked_by: "Z", updated_at: "2026-12-28T21:00:00Z" },
      ],
      untested: [],
      broken: [CARD],
    });
    vi.mocked(setUatCheck).mockResolvedValue(PROGRESS);
    render(cards());

    expect(await screen.findByText("Nefunguje 1")).toBeInTheDocument();
    const card = await open();
    expect(card.getByText(/Nefunguje: Biela stránka\./)).toBeInTheDocument();
    expect(card.getByText(/^Zapísal Z \d/)).toBeInTheDocument();
    fireEvent.click(card.getByRole("button", { name: "Zrušiť záznam" }));

    await waitFor(() =>
      expect(setUatCheck).toHaveBeenCalledWith("c1", { version_number: "1.8.0", item: CARD, status: null, note: null }),
    );
  });

  it("reads an accepted version's cards without offering to record them (DEV-595)", async () => {
    vi.mocked(getUatGuide).mockResolvedValue(GUIDE);
    const accepted = [
      { ...ROWS[0], uat_versions_to_test: [], accepted_versions: ["1.8.0"] },
    ] as unknown as DeployMatrixRow[];
    render(cards(accepted));
    const card = await open();

    expect(await card.findByText("Ešte nikto nevyskúšal.")).toBeInTheDocument();
    expect(card.queryByRole("checkbox", { name: "Vyskúšané" })).not.toBeInTheDocument();
    expect(card.queryByRole("button", { name: "Nefunguje" })).not.toBeInTheDocument();
  });
});
