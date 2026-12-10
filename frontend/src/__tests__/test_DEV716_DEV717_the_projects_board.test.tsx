/**
 * DEV-716 — Projekty as a board of cards in columns of their real state; DEV-717 — the board or a dense list, the
 * search and the filters, remembered. 10.12.2026 the Director: „…všetko je vysypané do jedného zoznamu. … Mohli by sme
 * mať projekty zobrazané ako karty v PLANE a mohli by sme mať stĺpce. … Karty projektu chcem mať farebné prehľadné a aby
 * dôležité informácie bolo vidno na karte…“ — on the proposal: „Súhlasím“.
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";
import { MemoryRouter } from "react-router-dom";

const board = vi.hoisted(() => ({ getProjectBoardApi: vi.fn(), getProjectBoardExtrasApi: vi.fn() }));
vi.mock("@/services/api/projectBoard", () => board);
const projects = vi.hoisted(() => ({
  archiveProjectApi: vi.fn(),
  restoreProjectApi: vi.fn(),
  getProjectBrandsApi: vi.fn(() => Promise.resolve([])),
}));
vi.mock("@/services/api/projects", () => projects);
const installations = vi.hoisted(() => ({ getInstallationStatusApi: vi.fn() }));
vi.mock("@/services/api/installations", () => installations);
vi.mock("@/services/api/versions", () => ({ listVersions: vi.fn(() => Promise.resolve([])) }));
vi.mock("@/components/project/AdoptProjectDialog", () => ({ default: () => null }));

import ProjectsPage from "@/pages/ProjectsPage";
import { sinceWords } from "@/utils/elapsed";

const NOW = new Date().toISOString();
const ago = (hours: number) => new Date(Date.now() - hours * 3600_000).toISOString();

const version = (number: string, status: string, extra = {}) => ({
  version_id: `v-${number}`,
  version_number: number,
  stage: "programovanie",
  status,
  tasks_done: 12,
  tasks_total: 21,
  fast_fix: false,
  waits_on_checks: false,
  waiting_since: status === "awaiting_manazer" ? ago(2) : null,
  ...extra,
});

const CARDS = [
  {
    project_id: "p-nib",
    slug: "nex-inbox",
    name: "NEX Inbox",
    type: "standard",
    abbreviation: "NIB",
    color: "category-2",
    owner_initials: "ZR",
    owner_name: "Zoltán Rausch",
    column: "development",
    open_versions: [version("2.1.0", "awaiting_manazer")],
    installations: [
      { environment: "uat", customer_id: "c-mag", customer_name: "MÁGERSTAV s.r.o.", version: "2.0.1", awaits_acceptance: false, awaits_prod: false, tested: 1, total: 67 },
      { environment: "prod", customer_id: "c-mag", customer_name: "MÁGERSTAV s.r.o.", version: "2.0.1", awaits_acceptance: false, awaits_prod: false },
    ],
    ci_red: ["CI"],
    kit_version: "0.32.1",
    kit_latest: "0.33.0",
    tickets: { todo: 3, in_review: 1, other: 0 },
    last_change: ago(2),
  },
  {
    project_id: "p-fin",
    slug: "nex-finance",
    name: "NEX Finance",
    type: "standard",
    abbreviation: "FIN",
    color: "category-4",
    owner_initials: "ZR",
    owner_name: "Zoltán Rausch",
    column: "testing",
    open_versions: [],
    installations: [
      { environment: "uat", customer_id: "c-fin", customer_name: "MÁGERSTAV s.r.o.", version: "0.3.0", awaits_acceptance: true, awaits_prod: false },
    ],
    ci_red: [],
    kit_version: "0.33.0",
    kit_latest: null,
    tickets: null,
    last_change: ago(30),
  },
  {
    project_id: "p-ntc",
    slug: "nex-team-calendar",
    name: "NEX Team Calendar",
    type: "standard",
    abbreviation: "NTC",
    color: "accent",
    owner_initials: "DK",
    owner_name: "Dominik K",
    column: "new",
    open_versions: [],
    installations: [],
    ci_red: [],
    kit_version: "0.32.1",
    kit_latest: "0.33.0",
    tickets: null,
    last_change: NOW,
  },
  {
    project_id: "p-shop",
    slug: "nex-shopify",
    name: "NEX Shopify",
    type: "web",
    abbreviation: "NS",
    color: "category-1",
    owner_initials: "A",
    owner_name: "admin",
    column: "archived",
    open_versions: [],
    installations: [],
    ci_red: [],
    kit_version: null,
    kit_latest: null,
    tickets: null,
    last_change: ago(24 * 100),
  },
];

beforeEach(() => {
  localStorage.clear();
  vi.clearAllMocks();
  // DEV-724: the board answers without what GitHub and Plane know; that comes with the extras.
  board.getProjectBoardApi.mockResolvedValue(
    CARDS.map((c) => Object.fromEntries(Object.entries(c).filter(([key]) => key !== "kit_latest" && key !== "tickets"))),
  );
  board.getProjectBoardExtrasApi.mockResolvedValue(
    CARDS.map((c) => ({ project_id: c.project_id, kit_latest: c.kit_latest, tickets: c.tickets })),
  );
  installations.getInstallationStatusApi.mockImplementation(async (_id: string, env: string) =>
    env === "prod" ? { state: "up", version: "2.0.1", detail: "" } : { state: "down", version: null, detail: "neodpovedá" },
  );
  projects.archiveProjectApi.mockResolvedValue({ archived: true, refusal: null });
});

function renderPage() {
  return render(
    <MemoryRouter>
      <ProjectsPage />
    </MemoryRouter>,
  );
}

const column = (name: string) => screen.getByRole("listitem", { name });

describe("the board of Projekty (DEV-716)", () => {
  it("puts each project into the column of its real state, with the count; Archív folded", async () => {
    renderPage();

    await screen.findByRole("article", { name: "NEX Inbox" });
    expect(within(column("Vo vývoji")).getByRole("article", { name: "NEX Inbox" })).toBeInTheDocument();
    expect(within(column("Na testovaní")).getByRole("article", { name: "NEX Finance" })).toBeInTheDocument();
    expect(within(column("Nové")).getByRole("article", { name: "NEX Team Calendar" })).toBeInTheDocument();
    expect(within(column("V prevádzke")).queryAllByRole("article")).toHaveLength(0);
    expect(within(column("Archív")).queryByRole("article")).toBeNull();
    expect(within(column("Archív")).getByText("1")).toBeInTheDocument();

    fireEvent.click(within(column("Archív")).getByRole("button", { name: "Rozbaliť Archív" }));

    expect(within(column("Archív")).getByRole("article", { name: "NEX Shopify" })).toBeInTheDocument();
  });

  it("a card says what matters: its badge and owner, the build, waiting on me, installations with health, CI, template, tickets", async () => {
    renderPage();

    const card = await screen.findByRole("article", { name: "NEX Inbox" });
    expect(within(card).getByTitle("NEX Inbox")).toHaveTextContent("NIB");
    expect(within(card).getByTitle("Vlastník: Zoltán Rausch")).toHaveTextContent("ZR");
    expect(card).toHaveTextContent("2.1.0 · Programovanie · 12/21 úloh · čaká na teba");
    expect(within(card).getByText(/^čaká na teba · 2 h$/)).toBeInTheDocument();
    expect(card).toHaveTextContent("UAT MÁGERSTAV s.r.o. 2.0.1 · 1/67");
    expect(card).toHaveTextContent("PROD MÁGERSTAV s.r.o. 2.0.1");
    await waitFor(() => expect(card.querySelectorAll('[data-health="up"]')).toHaveLength(1));
    expect(card.querySelectorAll('[data-health="down"]')).toHaveLength(1);
    expect(within(card).getByText("CI červené")).toBeInTheDocument();
    expect(within(card).getByText("šablóna 0.32.1 → 0.33.0")).toBeInTheDocument();
    expect(card).toHaveTextContent("tikety: 3 Todo · 1 In Review");
  });

  it("a card with nothing wrong shows no warnings", async () => {
    renderPage();

    const card = await screen.findByRole("article", { name: "NEX Finance" });
    expect(within(card).queryByText("CI červené")).toBeNull();
    expect(within(card).queryByText(/šablóna/)).toBeNull();
    expect(within(card).queryByText(/čaká na teba/)).toBeNull();
    expect(card).not.toHaveTextContent("tikety:");
  });

  it("each warning shows only when it holds: an older template without a red CI", async () => {
    renderPage();

    const card = await screen.findByRole("article", { name: "NEX Team Calendar" });
    expect(within(card).getByText("šablóna 0.32.1 → 0.33.0")).toBeInTheDocument();
    expect(within(card).queryByText("CI červené")).toBeNull();
  });

  it("„Len čakajúce na mňa“ counts and keeps only the projects that wait on the person", async () => {
    renderPage();
    await screen.findByRole("article", { name: "NEX Inbox" });

    fireEvent.click(screen.getByRole("button", { name: "Len čakajúce na mňa (1)" }));

    expect(screen.getAllByRole("article").map((a) => a.getAttribute("aria-label"))).toEqual(["NEX Inbox"]);
  });

  it("into the archive only after asking once more", async () => {
    renderPage();
    const card = await screen.findByRole("article", { name: "NEX Team Calendar" });

    fireEvent.click(within(card).getByRole("button", { name: "Archivovať" }));
    const asked = screen.getByRole("alertdialog", { name: "Archivovať projekt" });
    expect(asked).toHaveTextContent("Archivovať projekt NEX Team Calendar?");
    expect(projects.archiveProjectApi).not.toHaveBeenCalled();
    fireEvent.click(within(asked).getByRole("button", { name: "Archivovať" }));

    await waitFor(() => expect(projects.archiveProjectApi).toHaveBeenCalledWith("p-ntc"));
    await waitFor(() => expect(board.getProjectBoardApi).toHaveBeenCalledTimes(2));
  });
});

describe("the board shows at once (DEV-724)", () => {
  it("the cards are on the screen while Plane and GitHub still think; their part fills in when they answer", async () => {
    let answer: (extras: unknown[]) => void = () => undefined;
    board.getProjectBoardExtrasApi.mockReturnValue(new Promise((resolve) => (answer = resolve)));
    renderPage();

    const card = await screen.findByRole("article", { name: "NEX Inbox" });
    expect(card).not.toHaveTextContent("tikety:");
    expect(within(card).queryByText(/šablóna/)).toBeNull();
    expect(within(card).getByText("CI červené")).toBeInTheDocument();

    answer([{ project_id: "p-nib", kit_latest: "0.33.0", tickets: { todo: 3, in_review: 1, other: 0 } }]);

    await waitFor(() => expect(card).toHaveTextContent("tikety: 3 Todo · 1 In Review"));
    expect(within(card).getByText("šablóna 0.32.1 → 0.33.0")).toBeInTheDocument();
  });

  it("silent Plane and GitHub leave the cards as they are", async () => {
    board.getProjectBoardExtrasApi.mockRejectedValue(new Error("Plane neodpovedá"));
    renderPage();

    const card = await screen.findByRole("article", { name: "NEX Inbox" });
    await waitFor(() => expect(board.getProjectBoardExtrasApi).toHaveBeenCalled());
    expect(card).toHaveTextContent("2.1.0 · Programovanie");
    expect(screen.queryByText("Nepodarilo sa načítať projekty.")).toBeNull();
  });
});

describe("the list, the search and the filters (DEV-717)", () => {
  it("the list is a table that sorts, and the choice is remembered", async () => {
    const first = renderPage();
    await screen.findByRole("article", { name: "NEX Inbox" });

    fireEvent.click(screen.getByRole("radio", { name: "Zoznam" }));
    const names = () =>
      screen.getAllByRole("row").slice(1).map((r) => within(r).getAllByRole("cell")[0]!.querySelector("span.font-medium")?.textContent);
    expect(names()).toEqual(["NEX Finance", "NEX Inbox", "NEX Shopify", "NEX Team Calendar"]);
    fireEvent.click(screen.getByRole("button", { name: /^Projekt/ }));
    expect(names()).toEqual(["NEX Team Calendar", "NEX Shopify", "NEX Inbox", "NEX Finance"]);

    first.unmount();
    renderPage();
    await screen.findAllByRole("row");
    expect(screen.getByRole("radio", { name: "Zoznam" })).toHaveAttribute("aria-checked", "true");
  });

  it("the search finds by abbreviation without accents, the filters by owner, customer and kind", async () => {
    renderPage();
    await screen.findByRole("article", { name: "NEX Inbox" });
    const shown = () => screen.getAllByRole("article").map((a) => a.getAttribute("aria-label"));

    fireEvent.change(screen.getByLabelText("Hľadať projekt"), { target: { value: "nib" } });
    expect(shown()).toEqual(["NEX Inbox"]);
    fireEvent.click(screen.getByRole("button", { name: "Zrušiť filtre" }));

    fireEvent.change(screen.getByLabelText("Vlastník"), { target: { value: "Dominik K" } });
    expect(shown()).toEqual(["NEX Team Calendar"]);
    fireEvent.change(screen.getByLabelText("Vlastník"), { target: { value: "" } });

    fireEvent.change(screen.getByLabelText("Zákazník"), { target: { value: "MÁGERSTAV s.r.o." } });
    expect(shown()).toEqual(["NEX Inbox", "NEX Finance"]);
  });
});

describe("the words of time", () => {
  it("say how long ago, in Slovak", () => {
    const now = Date.parse("2026-12-10T12:00:00Z");
    expect(sinceWords("2026-12-10T11:59:30Z", now)).toBe("pred chvíľou");
    expect(sinceWords("2026-12-10T11:30:00Z", now)).toBe("pred 30 min");
    expect(sinceWords("2026-12-10T09:00:00Z", now)).toBe("pred 3 h");
    expect(sinceWords("2026-12-09T10:00:00Z", now)).toBe("včera");
    expect(sinceWords("2026-12-05T12:00:00Z", now)).toBe("pred 5 dňami");
  });
});
