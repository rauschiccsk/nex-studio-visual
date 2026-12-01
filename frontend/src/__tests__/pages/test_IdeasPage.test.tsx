/**
 * DEV-318 — Nápady: a new idea talked over with Poradca, and the two ways it ends under the latest brief.
 *
 * Director 06.11.2026: „návrh nemusí vždy znamenať nový projekt, ak napríklad počas návrhu zistíme, že danú úlohu bude
 * lepšie pridať do existujúceho projektu, tak aby tam bola aj taká možnosť.“ The latest brief offers its outcome; an
 * older one was rewritten and offers nothing; an ended idea goes on in the project's Poradca.
 */

import { describe, it, expect, vi, beforeEach } from "vitest";
import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import "@testing-library/jest-dom/vitest";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";

const ideasApi = vi.hoisted(() => ({
  listIdeasApi: vi.fn(),
  createIdeaApi: vi.fn(),
  getIdeaApi: vi.fn(),
  throwAwayIdeaApi: vi.fn(),
  ideaAddedApi: vi.fn(),
  ideaFoundedApi: vi.fn(),
}));
const poradcaApi = vi.hoisted(() => ({
  askPoradcaApi: vi.fn(),
  getPoradcaStatusApi: vi.fn(),
  getPoradcaConversationApi: vi.fn(),
  buildPoradcaWsUrl: () => "ws://test",
  getPoradcaAttachmentApi: vi.fn(),
}));
// DEV-580: the projects a new talk can change — the follow-ups below are changes of NEX Legal Watch.
const projectsApi = vi.hoisted(() => ({
  listProjectsApi: vi.fn(() =>
    Promise.resolve({ items: [{ id: "p-lw", slug: "nex-legal-watch", name: "NEX Legal Watch" }], total: 1 }),
  ),
}));
vi.mock("@/services/api/ideas", () => ideasApi);
vi.mock("@/services/api/projects", () => projectsApi);
vi.mock("@/services/api/poradca", () => poradcaApi);
vi.mock("@/store/authStore", () => ({
  useAuthStore: (sel: (s: unknown) => unknown) =>
    sel({ token: null, user: { id: "me", username: "zoltan" } }),
}));
vi.mock("@/store/activeContextStore", () => ({
  useActiveContextStore: (sel: (s: unknown) => unknown) =>
    sel({ setSelectedProject: vi.fn() }),
}));

import IdeasPage from "@/pages/IdeasPage";

const STATUS = {
  ready: true,
  problems: [],
  running: 0,
  max_concurrent: 3,
  attachments_max_count: 0,
};
const brief = (id: string, name: string) => ({
  id,
  author: "poradca",
  content: "Zadanie.",
  status: "done",
  steps: [],
  attachments: [],
  idea_project: {
    name,
    slug: "orthodox-register",
    work_kind: "change",
    brief: "## Prečo",
  },
  idea_addition: null,
});
const idea = (state: string, extra = {}) => ({
  id: "i1",
  title: "Matrika",
  state,
  conversation_id: "c1",
  author_name: "Zoltán Rausch",
  running: false,
  cost: 0.42,
  created_at: "2026-11-06T09:00:00Z",
  updated_at: "2026-11-06T10:00:00Z",
  ...extra,
});

function Where() {
  return (
    <div data-testid="where">
      {useLocation().pathname + useLocation().search}
    </div>
  );
}

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/projektant" element={<IdeasPage />} />
        <Route path="/projektant/:ideaId" element={<IdeasPage />} />
        <Route path="*" element={<Where />} />
      </Routes>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  Object.values(ideasApi).forEach((f) => f.mockReset());
  poradcaApi.getPoradcaStatusApi.mockResolvedValue(STATUS);
  poradcaApi.getPoradcaConversationApi.mockReset();
  vi.stubGlobal(
    "WebSocket",
    class {
      close() {}
    },
  );
});

describe("Nápady (DEV-318)", () => {
  it("lists my ideas with where each stands and starts a new one from the rough idea", async () => {
    ideasApi.listIdeasApi.mockResolvedValue([
      idea("brief_ready"),
      {
        ...idea("founded"),
        id: "i2",
        title: "Sklad",
        outcome_project_name: "NEX Sklad",
      },
    ]);
    ideasApi.createIdeaApi.mockResolvedValue({
      ...idea("open"),
      id: "i3",
      conversation: { messages: [] },
    });
    renderAt("/projektant");

    // The list stands at once, empty („Zatiaľ žiadny nápad.“), and fills when the ideas arrive — wait for them
    // (CI 10.11.2026 found it still empty on a slower runner).
    const list = await screen.findByRole("list", { name: "Moje rozhovory s Projektantom" });
    expect(await within(list).findByText(/Zadanie hotové/)).toBeInTheDocument();
    expect(
      within(list).getByText(/Založený ako NEX Sklad/),
    ).toBeInTheDocument();

    // DEV-580: first what the talk is about — here a new project.
    fireEvent.change(await screen.findByRole("combobox", { name: /O čo v rozhovore ide/ }), {
      target: { value: "new" },
    });
    fireEvent.change(await screen.findByPlaceholderText(/Opíš, čo chceš postaviť alebo zmeniť/), {
      target: { value: "Matrika pre farnosť" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Opýtať sa/ }));
    await waitFor(() =>
      expect(ideasApi.createIdeaApi).toHaveBeenCalledWith(
        "Matrika pre farnosť",
        [],
        undefined,
        undefined,
      ),
    );
  });

  it("offers the outcome only under the latest brief and opens the prefilled form", async () => {
    ideasApi.listIdeasApi.mockResolvedValue([idea("brief_ready")]);
    ideasApi.getIdeaApi.mockResolvedValue(idea("brief_ready"));
    poradcaApi.getPoradcaConversationApi.mockResolvedValue({
      id: "c1",
      messages: [
        brief("m-old", "Stará matrika"),
        brief("m-new", "Orthodox Register"),
      ],
    });
    renderAt("/projektant/i1");

    const outcome = await screen.findByTestId("idea-outcome");
    expect(screen.getAllByTestId("idea-outcome")).toHaveLength(1);
    expect(outcome).toHaveTextContent("Orthodox Register");
    fireEvent.click(
      within(outcome).getByRole("button", { name: /Založiť projekt/ }),
    );
    expect(screen.getByTestId("where")).toHaveTextContent(
      "/projects/new?napad=i1&odpoved=m-new",
    );
  });

  it("an ended idea says where it went and takes no more messages here", async () => {
    const ended = idea("founded", {
      talk_in_project: true,
      outcome_project_slug: "orthodox-register",
      outcome_project_name: "Orthodox Register",
      plane_identifier: "DEV-400",
    });
    ideasApi.listIdeasApi.mockResolvedValue([ended]);
    ideasApi.getIdeaApi.mockResolvedValue(ended);
    poradcaApi.getPoradcaConversationApi.mockResolvedValue({
      id: "c1",
      messages: [brief("m-new", "Orthodox Register")],
    });
    renderAt("/projektant/i1");

    expect(
      await screen.findByText(
        /Z rozhovoru vznikol projekt Orthodox Register; zadanie je vo verzii 0.1.0. Tiket v DEV: DEV-400./,
      ),
    ).toBeInTheDocument();
    await screen.findByText("Zadanie."); // the brief answer is on screen — and offers nothing any more
    expect(screen.queryByTestId("idea-outcome")).toBeNull();
    expect(screen.getByText(/Rozhovor skončil v projekte/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Zahodiť rozhovor/ })).toBeNull();
  });
});

describe("Nápady name their agent the Projektant (DEV-343)", () => {
  /** Everything the screen says — its text and what it says in placeholders, labels and hover titles. */
  function said(): string {
    const attrs = Array.from(
      document.querySelectorAll("[placeholder],[aria-label],[title]"),
    ).flatMap((el) =>
      ["placeholder", "aria-label", "title"].map(
        (a) => el.getAttribute(a) ?? "",
      ),
    );
    return [document.body.textContent ?? "", ...attrs].join("\n");
  }
  /** „Poradca“ on this screen only ever names the project's Poradca (Director 10.11.2026: „pojem Poradca je chaotická“). */
  const notTheProjects = (text: string) =>
    text.match(/Poradc\p{L}*(?!\p{L})(?! projektu)/gu);

  it("an idea in talk is the Projektant's — its answers, its work, its field and its row", async () => {
    const talking = idea("open", { running: true });
    ideasApi.listIdeasApi.mockResolvedValue([talking]);
    ideasApi.getIdeaApi.mockResolvedValue(talking);
    poradcaApi.getPoradcaConversationApi.mockResolvedValue({
      id: "c1",
      messages: [
        {
          ...brief("m-1", "Sklad"),
          content: "Aký je rozsah prvej verzie?",
          idea_project: null,
        },
        {
          ...brief("m-2", "Sklad"),
          content: "",
          status: "running",
          idea_project: null,
        },
      ],
    });
    renderAt("/projektant/i1");

    await screen.findByText("Aký je rozsah prvej verzie?");
    expect(screen.getAllByText("Projektant").length).toBeGreaterThan(0);
    expect(screen.getByText(/Projektant pracuje/)).toBeInTheDocument();
    expect(
      screen.getByRole("log", { name: "Rozhovor s Projektantom" }),
    ).toBeInTheDocument();
    expect(notTheProjects(said())).toBeNull();
  });

  it("an ended idea names the Poradca only as the project's", async () => {
    const ended = idea("founded", {
      talk_in_project: true,
      outcome_project_slug: "orthodox-register",
      outcome_project_name: "Orthodox Register",
    });
    ideasApi.listIdeasApi.mockResolvedValue([ended]);
    ideasApi.getIdeaApi.mockResolvedValue(ended);
    poradcaApi.getPoradcaConversationApi.mockResolvedValue({
      id: "c1",
      messages: [brief("m-new", "Orthodox Register")],
    });
    renderAt("/projektant/i1");

    await screen.findByText("Zadanie.");
    expect(
      screen.getByText(/Rozhovor skončil v projekte — pokračuje v Poradcovi projektu\./),
    ).toBeInTheDocument();
    expect(notTheProjects(said())).toBeNull();
  });
});

describe("a new idea starts with the Projektant (DEV-343)", () => {
  it("the empty Nápady say who will talk it over", async () => {
    ideasApi.listIdeasApi.mockResolvedValue([]);
    renderAt("/projektant");

    expect(
      await screen.findByText(/prilož\s+sponkou vedľa poľa.*Projektant si ho\s+prečíta celý, pozrie, čo už máme/s),
    ).toBeInTheDocument();
    expect(screen.getByText(/Projektant sám nič nezaloží/)).toBeInTheDocument();
    expect((document.body.textContent ?? "").match(/Poradc/g)).toBeNull();
  });
});

describe("an idea that needs another project goes on in the cockpit (DEV-350)", () => {
  const founded = idea("founded", {
    title: "NEX Legal Watch",
    talk_in_project: true,
    outcome_project_slug: "nex-legal-watch",
    outcome_project_name: "NEX Legal Watch",
  });

  it("a founded idea opens a new one that says which project it follows — the person finishes it, nothing is sent", async () => {
    ideasApi.listIdeasApi.mockResolvedValue([founded]);
    ideasApi.getIdeaApi.mockResolvedValue(founded);
    poradcaApi.getPoradcaConversationApi.mockResolvedValue({
      id: "c1",
      messages: [brief("m-new", "NEX Legal Watch")],
    });
    renderAt("/projektant/i1");

    fireEvent.click(
      await screen.findByRole("button", {
        name: "Nový rozhovor nadväzujúci na tento projekt",
      }),
    );

    const box = (await screen.findByPlaceholderText(
      /Opíš, čo chceš postaviť alebo zmeniť/,
    )) as HTMLTextAreaElement;
    await waitFor(() =>
      expect(box.value).toBe(
        "Nadväzuje na projekt NEX Legal Watch (nex-legal-watch), ktorý vznikol z rozhovoru „NEX Legal Watch“. Jeho zadanie " +
          "je v dokumentácii projektu: docs/specs/versions/v0.1.0/customer-requirements.md.\n\nČo potrebujem:",
      ),
    );
    expect(ideasApi.createIdeaApi).not.toHaveBeenCalled();
  });

  it("an idea added to a project another manager leads keeps its talk here and offers no door it cannot open", async () => {
    const added = idea("added", {
      talk_in_project: false,
      outcome_project_slug: "nex-knowledge",
      outcome_project_name: "NEX Knowledge",
      plane_identifier: "DEV-610",
    });
    ideasApi.listIdeasApi.mockResolvedValue([added]);
    ideasApi.getIdeaApi.mockResolvedValue(added);
    poradcaApi.getPoradcaConversationApi.mockResolvedValue({
      id: "c1",
      messages: [],
    });
    renderAt("/projektant/i1");

    expect(
      await screen.findByText(
        /Projekt vedie iný manažér — rozhovor ostáva tu v Projektantovi\./,
      ),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Pokračovať v Poradcovi projektu" }),
    ).toBeNull();
    expect(
      screen.queryByRole("button", { name: "Otvoriť projekt" }),
    ).toBeNull();
    expect(
      screen.queryByRole("button", {
        name: "Nový rozhovor nadväzujúci na tento projekt",
      }),
    ).toBeNull();
  });
});

describe("a follow-up idea is named by what the person wants (DEV-350)", () => {
  it("sends the title he means, not the cockpit's first sentence", async () => {
    const founded = idea("founded", {
      title: "NEX Legal Watch",
      talk_in_project: true,
      outcome_project_slug: "nex-legal-watch",
      outcome_project_name: "NEX Legal Watch",
    });
    ideasApi.listIdeasApi.mockResolvedValue([founded]);
    ideasApi.getIdeaApi.mockResolvedValue(founded);
    ideasApi.createIdeaApi.mockResolvedValue({
      ...idea("open"),
      id: "i9",
      conversation: { messages: [] },
    });
    poradcaApi.getPoradcaConversationApi.mockResolvedValue({
      id: "c1",
      messages: [brief("m-new", "NEX Legal Watch")],
    });
    renderAt("/projektant/i1");

    fireEvent.click(
      await screen.findByRole("button", {
        name: "Nový rozhovor nadväzujúci na tento projekt",
      }),
    );
    const box = (await screen.findByPlaceholderText(
      /Opíš, čo chceš postaviť alebo zmeniť/,
    )) as HTMLTextAreaElement;
    await waitFor(() => expect(box.value).toContain("Čo potrebujem:"));
    fireEvent.change(box, {
      target: { value: `${box.value} Čítanie pre inú aplikáciu` },
    });
    fireEvent.click(screen.getByRole("button", { name: /Opýtať sa/ }));

    await waitFor(() =>
      expect(ideasApi.createIdeaApi).toHaveBeenCalledWith(
        expect.stringContaining("Nadväzuje na projekt"),
        [],
        "Čítanie pre inú aplikáciu",
        "p-lw", // DEV-580: a follow-up is a change of the project it follows
      ),
    );
  });
});

describe("an answer about an idea the page no longer shows is dropped (DEV-352)", () => {
  it("the late answer about a founded idea does not lock the follow-up opened from it", async () => {
    const founded = idea("founded", {
      title: "NEX Legal Watch",
      talk_in_project: true,
      outcome_project_slug: "nex-legal-watch",
      outcome_project_name: "NEX Legal Watch",
    });
    let late: (value: unknown) => void = () => {};
    ideasApi.listIdeasApi.mockResolvedValue([founded]);
    ideasApi.getIdeaApi
      .mockResolvedValueOnce(founded)
      .mockImplementation(() => new Promise((resolve) => (late = resolve)));
    ideasApi.createIdeaApi.mockResolvedValue({
      ...idea("open"),
      id: "i9",
      conversation: { messages: [] },
    });
    // The founded idea's talk loads once and nothing reloads it later: the page cannot heal itself and hide a lock.
    poradcaApi.getPoradcaConversationApi
      .mockResolvedValueOnce({
        id: "c1",
        messages: [brief("m-new", "NEX Legal Watch")],
      })
      .mockImplementation(() => new Promise(() => {}));
    renderAt("/projektant/i1");

    const follow = await screen.findByRole("button", {
      name: "Nový rozhovor nadväzujúci na tento projekt",
    });
    // After the Projektant's finished answer the page asks about the founded idea again — that answer is still out.
    await waitFor(() => expect(ideasApi.getIdeaApi).toHaveBeenCalledTimes(2));
    fireEvent.click(follow);
    const box = (await screen.findByPlaceholderText(
      /Opíš, čo chceš postaviť alebo zmeniť/,
    )) as HTMLTextAreaElement;
    await waitFor(() => expect(box.value).toContain("Čo potrebujem:"));

    await act(async () => {
      late(founded); // it lands once the follow-up is open
      await new Promise((r) => setTimeout(r, 50));
    });

    expect(screen.queryByText(/Rozhovor skončil v projekte/)).toBeNull();
    fireEvent.change(box, {
      target: { value: `${box.value} Čítanie pre inú aplikáciu` },
    });
    fireEvent.click(screen.getByRole("button", { name: /Opýtať sa/ }));
    await waitFor(() =>
      expect(ideasApi.createIdeaApi).toHaveBeenCalledWith(
        expect.stringContaining("Nadväzuje na projekt"),
        [],
        "Čítanie pre inú aplikáciu",
        "p-lw", // DEV-580: a follow-up is a change of the project it follows
      ),
    );
  });

  it("switching to another idea keeps the one in the address when the first answers late", async () => {
    const first = idea("open", { id: "i1", title: "Matrika", conversation_id: "c1" });
    const second = idea("open", { id: "i2", title: "Sklad", conversation_id: "c2" });
    let late: (value: unknown) => void = () => {};
    ideasApi.listIdeasApi.mockResolvedValue([first, second]);
    ideasApi.getIdeaApi.mockImplementation((id: string) =>
      id === "i1"
        ? new Promise((resolve) => (late = resolve))
        : Promise.resolve(second),
    );
    // Neither talk has a finished answer: nothing reloads the idea and heals a wrong one.
    poradcaApi.getPoradcaConversationApi.mockImplementation((id: string) =>
      Promise.resolve({ id, messages: [] }),
    );
    renderAt("/projektant/i1");

    const list = await screen.findByRole("list", { name: "Moje rozhovory s Projektantom" });
    fireEvent.click(await within(list).findByText("Sklad"));
    expect(
      await screen.findByRole("heading", { name: "Sklad" }),
    ).toBeInTheDocument();

    await act(async () => {
      late(first); // the idea he left answers after the one he opened
      await new Promise((r) => setTimeout(r, 50));
    });

    expect(screen.getByRole("heading", { name: "Sklad" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Matrika" })).toBeNull();
  });

  it("an idea added to a project after he moved on does not replace the idea he opened", async () => {
    const first = idea("brief_ready", { id: "i1", title: "Matrika", conversation_id: "c1" });
    const second = idea("open", { id: "i2", title: "Sklad", conversation_id: "c2" });
    let added: (value: unknown) => void = () => {};
    ideasApi.listIdeasApi.mockResolvedValue([first, second]);
    ideasApi.getIdeaApi.mockImplementation((id: string) =>
      Promise.resolve(id === "i1" ? first : second),
    );
    ideasApi.ideaAddedApi.mockImplementation(
      () => new Promise((resolve) => (added = resolve)),
    );
    // The first talk loads once, the second has no finished answer: nothing reloads the idea and heals a wrong one.
    poradcaApi.getPoradcaConversationApi
      .mockResolvedValueOnce({
        id: "c1",
        messages: [
          {
            ...brief("m-1", "Matrika"),
            idea_project: null,
            idea_addition: { project_slug: "nex-manager", title: "Doplnok" },
          },
        ],
      })
      .mockImplementation((id: string) =>
        id === "c2" ? Promise.resolve({ id, messages: [] }) : new Promise(() => {}),
      );
    renderAt("/projektant/i1");

    fireEvent.click(
      await screen.findByRole("button", { name: /Pridať do projektu/ }),
    );
    const list = screen.getByRole("list", { name: "Moje rozhovory s Projektantom" });
    fireEvent.click(within(list).getByText("Sklad"));
    expect(
      await screen.findByRole("heading", { name: "Sklad" }),
    ).toBeInTheDocument();

    await act(async () => {
      added({ ...first, state: "added", outcome_project_slug: "nex-manager" }); // the add he left behind ends now
      await new Promise((r) => setTimeout(r, 50));
    });

    expect(screen.getByRole("heading", { name: "Sklad" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Matrika" })).toBeNull();
  });

  it("a late failure about the idea he left neither blanks nor blames the one he opened", async () => {
    const first = idea("open", { id: "i1", title: "Matrika", conversation_id: "c1" });
    const second = idea("open", { id: "i2", title: "Sklad", conversation_id: "c2" });
    let failed: (reason: unknown) => void = () => {};
    ideasApi.listIdeasApi.mockResolvedValue([first, second]);
    ideasApi.getIdeaApi.mockImplementation((id: string) =>
      id === "i1"
        ? new Promise((_, reject) => (failed = reject))
        : Promise.resolve(second),
    );
    poradcaApi.getPoradcaConversationApi.mockImplementation((id: string) =>
      Promise.resolve({ id, messages: [] }),
    );
    renderAt("/projektant/i1");

    const list = await screen.findByRole("list", { name: "Moje rozhovory s Projektantom" });
    fireEvent.click(await within(list).findByText("Sklad"));
    expect(
      await screen.findByRole("heading", { name: "Sklad" }),
    ).toBeInTheDocument();

    await act(async () => {
      failed(new Error("network")); // the idea he left fails after the one he opened arrived
      await new Promise((r) => setTimeout(r, 50));
    });

    expect(screen.getByRole("heading", { name: "Sklad" })).toBeInTheDocument();
    expect(screen.queryByText(/Rozhovor s Projektantom sa nepodarilo načítať/)).toBeNull();
  });
});
