/**
 * DEV-1331 — after Tester UAT the UAT page tells, for every card that did not pass, its group, why in one sentence and
 * the ONE step the person clicks; above the cards one sentence counts them per group with the first step. A card
 * outside the app may be marked „Vyskúša sa v PROD“ with why — then it stands among the cards tried at the deployment
 * and can be taken back. Director 01.01.2027: „Založím projekt, kokpit pekne vedie ma až do UAT testov. Potom však
 * podľa výsledkov testov ja neviem ako pokračovať.“
 */

import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render as rtlRender, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import type { ReactElement } from "react";
import "@testing-library/jest-dom/vitest";

import UatCards from "@/components/deploy/UatCards";
import {
  getUatChecks,
  getUatGuide,
  markUatCardForProd,
  setUatCardGroup,
  setUatCheck,
  takeBackUatCardFromProd,
} from "@/services/api/deploy";
import type { DeployMatrixRow, UatGuide, UatProgress, UatSortedCard, UatTriage } from "@/types/deploy";
import { newVersionPath, newVersionTickets, ticketsAsked } from "@/lib/uatTriage";

vi.mock("@/services/api/deploy", () => ({
  getUatGuide: vi.fn(),
  getUatChecks: vi.fn(),
  setUatCheck: vi.fn(),
  setUatCardGroup: vi.fn(),
  markUatCardForProd: vi.fn(),
  takeBackUatCardFromProd: vi.fn(),
}));
vi.mock("@/services/api/planeTickets", () => ({
  filePreparedTicketApi: vi.fn(),
}));

const EXPORT = "Export do CSV";
const BANK = "Import z banky";
const DETAIL = "Detail faktúry";
const WHY_MOVED = "Banka nemá skúšobné prostredie.";

const GROUPS = [
  { group: 1, label: "Chyba aplikácie" },
  { group: 2, label: "Chýba príprava" },
  { group: 3, label: "Skúška pre človeka" },
  { group: 4, label: "Mimo aplikácie" },
  { group: 5, label: "Chyba NEX Studio Visual" },
];

const sorted = (title: string, fields: Partial<UatSortedCard>): UatSortedCard => ({
  item: title,
  title,
  version_number: "1.8.0",
  group: 1,
  label: "Chyba aplikácie",
  why: "Tester UAT zistil, že karta nefunguje.",
  decided_by: "rule",
  confirmed: true,
  step: "new_version",
  said: "Založiť novú verziu s tiketom DEV-77 — chybu opraví.",
  tickets: ["DEV-77"],
  fault: null,
  may_decide: false,
  ...fields,
});

const SUMMARY =
  "Po Testerovi UAT u zákazníka MÁGERSTAV: 1 chyba aplikácie, 1 mimo aplikácie, 1 čaká na tvoje potvrdenie. " +
  "Začni kartou „Detail faktúry“: potvrď skupinu, ktorú navrhol agent, alebo vyber inú.";

const TRIAGE: UatTriage = {
  version_number: "1.8.0",
  run: "ended",
  ready: false,
  summary: SUMMARY,
  untried: [],
  groups: GROUPS,
  cards: [
    sorted(EXPORT, {}),
    sorted(BANK, {
      group: 4,
      label: "Mimo aplikácie",
      why: "Karta potrebuje ostré prihlásenie do banky.",
      step: "outside",
      said: "Treba rozhodnúť alebo nastaviť u zákazníka. Keď sa karta v UAT vyskúšať nedá, označ ju „Vyskúša sa v PROD“ a napíš prečo.",
      tickets: [],
    }),
    sorted(DETAIL, {
      group: 3,
      label: "Skúška pre človeka",
      why: "Agent: posúdiť vzhľad vie len človek.",
      decided_by: "agent",
      confirmed: false,
      step: "confirm",
      said: "Agent navrhol skupinu „Skúška pre človeka“ — potvrď ju alebo vyber inú.",
      tickets: [],
      may_decide: true,
    }),
  ],
};

const PROGRESS: UatProgress = {
  version_number: "1.8.0",
  items: [EXPORT, BANK, DETAIL],
  checks: [],
  tested: 0,
  total: 3,
  untested: [EXPORT, BANK, DETAIL],
  broken: [],
  triage: TRIAGE,
  moved: [],
};

const section = (title: string) => ({
  title,
  screen: null,
  data: null,
  steps: ["Otvor obrazovku."],
  expected: ["Funguje."],
});

const GUIDE: UatGuide = {
  version_number: "1.8.0",
  source: "guide",
  sections: [section(EXPORT), section(BANK), section(DETAIL)],
  nothing_to_test: null,
  changes: [],
  logins: [{ customer_id: "c1", login: "z@magerstav.sk" }],
};

const ROWS = [
  {
    customer_id: "c1",
    customer_name: "MÁGERSTAV",
    uat_url: "https://uat-magerstav-inbox.icc.sk",
    uat_version: "1.8.0",
    uat_versions_to_test: ["1.8.0"],
  },
] as unknown as DeployMatrixRow[];

function render(ui: ReactElement) {
  return rtlRender(
    <MemoryRouter initialEntries={["/uat"]}>
      <Routes>
        <Route path="/uat" element={ui} />
      </Routes>
    </MemoryRouter>,
  );
}

const cards = (tester = false) => (
  <UatCards
    appName="NEX Inbox"
    byTicket={false}
    slug="nex-inbox"
    rows={ROWS}
    tester={tester}
    onAccept={vi.fn()}
    onProd={vi.fn()}
  />
);

async function open(title: string) {
  const button = await screen.findByRole("button", { name: new RegExp(title) });
  fireEvent.click(button);
  return within(button.closest("li") as HTMLElement);
}

beforeEach(() => {
  vi.mocked(getUatGuide).mockReset().mockResolvedValue(GUIDE);
  vi.mocked(getUatChecks).mockReset().mockResolvedValue(PROGRESS);
  vi.mocked(setUatCheck).mockReset();
  vi.mocked(setUatCardGroup).mockReset();
  vi.mocked(markUatCardForProd).mockReset();
  vi.mocked(takeBackUatCardFromProd).mockReset();
  window.localStorage.clear();
  window.sessionStorage.clear();
});

describe("the UAT page after Tester UAT (DEV-1331)", () => {
  it("says above the cards how many are in each group and the first step", async () => {
    render(cards());

    expect(await screen.findByRole("status", { name: "Po Testerovi UAT" })).toHaveTextContent(SUMMARY);
  });

  it("shows the group of every card that did not pass on its row", async () => {
    render(cards());

    const row = await screen.findByRole("button", { name: new RegExp(EXPORT) });
    expect(row).toHaveTextContent("Chyba aplikácie");
    expect(screen.getByRole("button", { name: new RegExp(BANK) })).toHaveTextContent("Mimo aplikácie");
    expect(screen.getByRole("button", { name: new RegExp(DETAIL) })).toHaveTextContent("Skúška pre človeka");
  });

  it("opens a card of the app's fault to why and the new version with its tickets marked", async () => {
    render(cards());

    const card = await open(EXPORT);

    expect(card.getByText(/Tester UAT zistil, že karta nefunguje\./)).toBeInTheDocument();
    expect(card.getByText("Založiť novú verziu s tiketom DEV-77 — chybu opraví.")).toBeInTheDocument();
    expect(card.getByRole("link", { name: "Založiť novú verziu" })).toHaveAttribute(
      "href",
      "/projects/nex-inbox/versions/new?tickets=DEV-77",
    );
  });

  it("confirms the agent's group by one click", async () => {
    vi.mocked(setUatCardGroup).mockResolvedValue(PROGRESS);
    render(cards());
    const card = await open(DETAIL);

    fireEvent.click(card.getByRole("button", { name: "Potvrdiť" }));

    await waitFor(() =>
      expect(setUatCardGroup).toHaveBeenCalledWith("c1", {
        version_number: "1.8.0",
        item: DETAIL,
        group: null,
        reason: null,
      }),
    );
  });

  it("chooses another group only with why", async () => {
    vi.mocked(setUatCardGroup).mockResolvedValue(PROGRESS);
    render(cards());
    const card = await open(DETAIL);

    fireEvent.click(card.getByRole("button", { name: "Vybrať inú skupinu" }));
    fireEvent.change(card.getByRole("combobox", { name: "Skupina" }), {
      target: { value: "4" },
    });
    const save = card.getByRole("button", { name: "Uložiť skupinu" });
    expect(save).toBeDisabled();
    fireEvent.change(card.getByRole("textbox", { name: "Prečo karta patrí do tejto skupiny" }), {
      target: { value: "Treba nastavenie u zákazníka." },
    });
    fireEvent.click(save);

    await waitFor(() =>
      expect(setUatCardGroup).toHaveBeenCalledWith("c1", {
        version_number: "1.8.0",
        item: DETAIL,
        group: 4,
        reason: "Treba nastavenie u zákazníka.",
      }),
    );
  });

  it("marks a card outside the app „Vyskúša sa v PROD“ only with why", async () => {
    vi.mocked(markUatCardForProd).mockResolvedValue(PROGRESS);
    render(cards());
    const card = await open(BANK);

    fireEvent.click(card.getByRole("button", { name: "Vyskúša sa v PROD" }));
    const mark = card.getByRole("button", {
      name: "Označiť „Vyskúša sa v PROD“",
    });
    expect(mark).toBeDisabled();
    fireEvent.change(card.getByRole("textbox", { name: "Prečo sa karta v UAT vyskúšať nedá" }), {
      target: { value: WHY_MOVED },
    });
    fireEvent.click(mark);

    await waitFor(() =>
      expect(markUatCardForProd).toHaveBeenCalledWith("c1", {
        version_number: "1.8.0",
        item: BANK,
        reason: WHY_MOVED,
      }),
    );
  });

  it("shows a marked card among the cards tried at the deployment, with why, and takes it back", async () => {
    vi.mocked(getUatChecks).mockResolvedValue({
      ...PROGRESS,
      items: [EXPORT, DETAIL],
      at_deploy: [BANK],
      moved: [
        {
          item: BANK,
          reason: WHY_MOVED,
          moved_by: "Mária Manažérová",
          moved_at: "2027-01-01T10:00:00Z",
        },
      ],
      triage: {
        ...TRIAGE,
        cards: TRIAGE.cards!.filter((c) => c.title !== BANK),
      },
    });
    vi.mocked(takeBackUatCardFromProd).mockResolvedValue(PROGRESS);
    render(cards());

    const apart = await screen.findByRole("list", {
      name: "Karty skúšané pri nasadení na PROD",
    });
    fireEvent.click(within(apart).getByRole("button", { name: new RegExp(BANK) }));
    expect(
      within(apart).getByText(/Vyskúša sa v PROD — Banka nemá skúšobné prostredie \(označil Mária Manažérová\)/),
    ).toBeInTheDocument();
    fireEvent.click(within(apart).getByRole("button", { name: "Vrátiť do UAT" }));

    await waitFor(() => expect(takeBackUatCardFromProd).toHaveBeenCalledWith("c1", "1.8.0", BANK));
  });

  it("lets a UAT tester read the groups but not decide them", async () => {
    render(cards(true));

    const card = await open(DETAIL);

    expect(
      card.getByText("Agent navrhol skupinu „Skúška pre človeka“ — potvrď ju alebo vyber inú."),
    ).toBeInTheDocument();
    expect(card.queryByRole("button", { name: "Potvrdiť" })).toBeNull();
    expect(card.queryByRole("button", { name: "Vyskúša sa v PROD" })).toBeNull();
  });
});

describe("an accepted version (DEV-1331)", () => {
  it("shows its cards' groups to read, with nothing to decide", async () => {
    const accepted = ROWS.map((r) => ({ ...r, accepted_versions: ["1.8.0"] })) as DeployMatrixRow[];
    render(
      <UatCards
        appName="NEX Inbox"
        byTicket={false}
        slug="nex-inbox"
        rows={accepted}
        onAccept={vi.fn()}
        onProd={vi.fn()}
      />,
    );

    const card = await open(DETAIL);

    expect(
      card.getByText("Agent navrhol skupinu „Skúška pre človeka“ — potvrď ju alebo vyber inú."),
    ).toBeInTheDocument();
    expect(card.queryByRole("button", { name: "Potvrdiť" })).toBeNull();
    expect(card.queryByRole("button", { name: "Vybrať inú skupinu" })).toBeNull();
  });
});

describe("the new version with the tickets of the cards (DEV-1331)", () => {
  it("carries every ticket of the cards a new version fixes, each once", () => {
    const triage: UatTriage = {
      ...TRIAGE,
      cards: [
        sorted("A", { tickets: ["DEV-1", "DEV-2"] }),
        sorted("B", { tickets: ["DEV-2", "DEV-3"] }),
        sorted("C", { step: "outside", tickets: ["DEV-9"] }),
      ],
    };

    expect(newVersionTickets(triage)).toEqual(["DEV-1", "DEV-2", "DEV-3"]);
    expect(newVersionPath("nex-inbox", ["DEV-1", "DEV-2"])).toBe(
      "/projects/nex-inbox/versions/new?tickets=DEV-1,DEV-2",
    );
    expect(newVersionPath("nex-inbox", [])).toBe("/projects/nex-inbox/versions/new");
    expect(ticketsAsked(new URLSearchParams("tickets=DEV-1,%20DEV-2,"))).toEqual(["DEV-1", "DEV-2"]);
  });
});
