/**
 * DEV-580 — a talk with Projektant says what it is about: a new project, or a change of an existing one.
 *
 * Director 01.12.2026, on a screenshot of the talk „NEX Inbox - VERTECO“ with NEX Finance pinned in the menu: „Pozri
 * snímok, na tejto obrazovke nie je na prvý pohľad (intuitívne) vidno, že ktorou aplikáciou pracujem.“ To the proposal —
 * chosen at the start, named in the header, the list and the menu, ending only in its project: „Súhlasím“.
 */

import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";
import { MemoryRouter, Route, Routes } from "react-router-dom";

const ideasApi = vi.hoisted(() => ({
  listIdeasApi: vi.fn(),
  createIdeaApi: vi.fn(),
  getIdeaApi: vi.fn(),
  setIdeaProjectApi: vi.fn(),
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
const projectsApi = vi.hoisted(() => ({ listProjectsApi: vi.fn() }));
const menu = vi.hoisted(() => ({
  setSelectedProject: vi.fn(),
  selectedProject: null as { slug: string; name: string } | null,
}));
vi.mock("@/services/api/ideas", () => ideasApi);
vi.mock("@/services/api/poradca", () => poradcaApi);
vi.mock("@/services/api/projects", () => projectsApi);
vi.mock("@/store/authStore", () => ({
  useAuthStore: (sel: (s: unknown) => unknown) => sel({ token: null, user: { id: "me", username: "zoltan" } }),
}));
vi.mock("@/store/activeContextStore", () => ({
  useActiveContextStore: (sel: (s: unknown) => unknown) => sel(menu),
}));

import IdeasPage from "@/pages/IdeasPage";
import { CHOOSE_SUBJECT, ideaListLine, ideaSubject } from "@/lib/ideas";
import { useJourneyStore } from "@/store/journeyStore";
import type { Journey } from "@/services/api/journeys";

const PROJECTS = [
  { id: "p-inbox", slug: "nex-inbox", name: "NEX Inbox" },
  { id: "p-mgr", slug: "nex-manager", name: "NEX Manager" },
];
const talk = (extra = {}) => ({
  id: "i1",
  title: "NEX Inbox - VERTECO",
  state: "open",
  conversation_id: "c1",
  author_name: "Zoltán Rausch",
  running: false,
  cost: 0.38,
  project_slug: "nex-inbox",
  project_name: "NEX Inbox",
  outcome_refused: null,
  created_at: "2026-12-01T15:57:00Z",
  updated_at: "2026-12-01T16:20:00Z",
  ...extra,
});
const addition = (slug: string) => ({
  id: "m1",
  author: "poradca",
  content: "Zadanie.",
  status: "done",
  steps: [],
  attachments: [],
  idea_project: null,
  idea_addition: { project_slug: slug, title: "Dobropisy" },
});

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/projektant" element={<IdeasPage />} />
        <Route path="/projektant/:ideaId" element={<IdeasPage />} />
      </Routes>
    </MemoryRouter>,
  );
}

const box = () => screen.findByPlaceholderText(/Opíš, čo chceš postaviť alebo zmeniť/) as Promise<HTMLTextAreaElement>;
const choice = () => screen.findByRole("combobox", { name: /O čo v rozhovore ide/ }) as Promise<HTMLSelectElement>;

beforeEach(() => {
  Object.values(ideasApi).forEach((f) => f.mockReset());
  ideasApi.listIdeasApi.mockResolvedValue([]);
  poradcaApi.getPoradcaStatusApi.mockResolvedValue({
    ready: true,
    problems: [],
    running: 0,
    max_concurrent: 3,
    attachments_max_count: 0,
  });
  poradcaApi.getPoradcaConversationApi.mockReset().mockResolvedValue({ id: "c1", messages: [] });
  projectsApi.listProjectsApi.mockReset().mockResolvedValue({ items: PROJECTS, total: 2 });
  menu.setSelectedProject.mockReset();
  menu.selectedProject = null;
  useJourneyStore.setState({ activeId: null, current: null });
  vi.stubGlobal(
    "WebSocket",
    class {
      close() {}
    },
  );
});

describe("a new talk says first what it is about", () => {
  it("waits for the choice, then names the project it changes with the first question", async () => {
    ideasApi.createIdeaApi.mockResolvedValue({ ...talk(), id: "i9", conversation: { messages: [] } });
    renderAt("/projektant");

    const field = await box();
    expect(field).toBeDisabled();
    expect(screen.getByText(CHOOSE_SUBJECT)).toBeInTheDocument();

    const select = await choice();
    await waitFor(() => expect(within(select).getByRole("option", { name: "NEX Inbox" })).toBeInTheDocument());
    fireEvent.change(select, { target: { value: "p-inbox" } });
    expect(field).toBeEnabled();
    fireEvent.change(field, { target: { value: "Dobropisy z VERTECO" } });
    fireEvent.click(screen.getByRole("button", { name: /Opýtať sa/ }));

    await waitFor(() =>
      expect(ideasApi.createIdeaApi).toHaveBeenCalledWith("Dobropisy z VERTECO", [], undefined, "p-inbox"),
    );
  });

  it("a new project sends none", async () => {
    ideasApi.createIdeaApi.mockResolvedValue({ ...talk({ project_slug: null }), id: "i9", conversation: { messages: [] } });
    renderAt("/projektant");

    fireEvent.change(await choice(), { target: { value: "new" } });
    fireEvent.change(await box(), { target: { value: "Matrika" } });
    fireEvent.click(screen.getByRole("button", { name: /Opýtať sa/ }));

    await waitFor(() => expect(ideasApi.createIdeaApi).toHaveBeenCalledWith("Matrika", [], undefined, undefined));
  });

  it("on a Sprievodca journey „Úprava existujúceho projektu“ the journey's project is chosen already", async () => {
    useJourneyStore.setState({
      activeId: "j1",
      current: { id: "j1", kind: "change_app", project_id: "p-mgr", idea_id: null } as unknown as Journey,
    });
    renderAt("/projektant");

    await waitFor(async () => expect((await choice()).value).toBe("p-mgr"));
    expect(await box()).toBeEnabled();
  });

  it("on a journey „Nový projekt“ a new project is chosen already", async () => {
    useJourneyStore.setState({
      activeId: "j1",
      current: { id: "j1", kind: "new_app", project_id: null, idea_id: null } as unknown as Journey,
    });
    renderAt("/projektant");

    await waitFor(async () => expect((await choice()).value).toBe("new"));
  });
});

describe("an open talk names its project", () => {
  it("in its header, in the list, and pins it in the menu", async () => {
    ideasApi.listIdeasApi.mockResolvedValue([talk()]);
    ideasApi.getIdeaApi.mockResolvedValue(talk());
    renderAt("/projektant/i1");

    expect(await screen.findByTestId("idea-subject")).toHaveTextContent("Zmena projektu NEX Inbox");
    const list = await screen.findByRole("list", { name: "Moje rozhovory s Projektantom" });
    expect(await within(list).findByText(/^NEX Inbox · Rozpracovaný · /)).toBeInTheDocument();
    await waitFor(() => expect(menu.setSelectedProject).toHaveBeenCalledWith({ slug: "nex-inbox", name: "NEX Inbox" }));
  });

  it("does not pin again a project the menu has pinned — its version stays", async () => {
    menu.selectedProject = { slug: "nex-inbox", name: "NEX Inbox" };
    ideasApi.getIdeaApi.mockResolvedValue(talk());
    renderAt("/projektant/i1");

    await screen.findByTestId("idea-subject");
    await new Promise((r) => setTimeout(r, 30));
    expect(menu.setSelectedProject).not.toHaveBeenCalled();
  });

  it("a talk about a new project says so and pins nothing", async () => {
    ideasApi.getIdeaApi.mockResolvedValue(talk({ project_slug: null, project_name: null }));
    renderAt("/projektant/i1");

    expect(await screen.findByTestId("idea-subject")).toHaveTextContent("Nový projekt");
    await new Promise((r) => setTimeout(r, 30));
    expect(menu.setSelectedProject).not.toHaveBeenCalled();
  });

  it("the Manažér changes it in the header — another project, or a new one", async () => {
    ideasApi.getIdeaApi.mockResolvedValue(talk());
    ideasApi.setIdeaProjectApi.mockImplementation(async (_id: string, projectId: string | null) => ({
      ...talk(projectId ? { project_slug: "nex-manager", project_name: "NEX Manager" } : { project_slug: null }),
      conversation: { messages: [] },
    }));
    renderAt("/projektant/i1");

    fireEvent.click(await screen.findByRole("button", { name: "Zmeniť" }));
    const select = await choice();
    await waitFor(() => expect(select.value).toBe("p-inbox"));
    fireEvent.change(select, { target: { value: "p-mgr" } });
    await waitFor(() => expect(ideasApi.setIdeaProjectApi).toHaveBeenCalledWith("i1", "p-mgr"));
    expect(await screen.findByTestId("idea-subject")).toHaveTextContent("Zmena projektu NEX Manager");

    fireEvent.click(await screen.findByRole("button", { name: "Zmeniť" }));
    fireEvent.change(await choice(), { target: { value: "new" } });
    await waitFor(() => expect(ideasApi.setIdeaProjectApi).toHaveBeenLastCalledWith("i1", null));
  });

  it("an ended talk offers no change of its project", async () => {
    ideasApi.getIdeaApi.mockResolvedValue(
      talk({ state: "added", outcome_project_slug: "nex-inbox", outcome_project_name: "NEX Inbox" }),
    );
    renderAt("/projektant/i1");

    expect(await screen.findByTestId("idea-subject")).toHaveTextContent("Zmena projektu NEX Inbox");
    expect(screen.queryByRole("button", { name: "Zmeniť" })).toBeNull();
  });
});

describe("the talk ends only in its project", () => {
  it("a brief for another project says why instead of the button", async () => {
    const said = "Zadanie je pre projekt nex-manager, no rozhovor je o zmene projektu NEX Inbox.";
    ideasApi.getIdeaApi.mockResolvedValue(talk({ state: "brief_ready", outcome_refused: said }));
    poradcaApi.getPoradcaConversationApi.mockResolvedValue({ id: "c1", messages: [addition("nex-manager")] });
    renderAt("/projektant/i1");

    expect(await screen.findByTestId("idea-outcome")).toHaveTextContent(said);
    expect(screen.queryByRole("button", { name: /Pridať do/ })).toBeNull();
  });

  it("a brief for its own project offers it", async () => {
    ideasApi.getIdeaApi.mockResolvedValue(talk({ state: "brief_ready" }));
    poradcaApi.getPoradcaConversationApi.mockResolvedValue({ id: "c1", messages: [addition("nex-inbox")] });
    renderAt("/projektant/i1");

    expect(await screen.findByRole("button", { name: /Pridať do projektu nex-inbox/ })).toBeEnabled();
  });
});

describe("DEV-581 — the documents of an answer in a talk without a project", () => {
  it("say when they come instead of a button the server refuses", async () => {
    ideasApi.getIdeaApi.mockResolvedValue(talk());
    poradcaApi.getPoradcaConversationApi.mockResolvedValue({
      id: "c1",
      messages: [
        {
          ...addition("nex-inbox"),
          references: [
            { path: "docs/reference/verteco/openapi.json", url: "https://verteco.example/o.json", description: "Rozhranie" },
          ],
        },
      ],
    });
    renderAt("/projektant/i1");

    expect(
      await screen.findByText(
        "Podklady stiahne NEX Studio Visual do projektu NEX Inbox, keď zadanie pridáš tlačidlom „Pridať do projektu“.",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Stiahnuť do projektu" })).toBeNull();
  });
});

describe("the words", () => {
  it("name the project first", () => {
    const open = { state: "open", outcome_project_name: null, outcome_project_slug: null };
    expect(ideaSubject({ project_name: "NEX Inbox", project_slug: "nex-inbox" })).toBe("Zmena projektu NEX Inbox");
    expect(ideaSubject({ project_name: null, project_slug: null })).toBe("Nový projekt");
    expect(ideaListLine({ ...open, project_name: "NEX Inbox", project_slug: "nex-inbox" }, "01.12.2026")).toBe(
      "NEX Inbox · Rozpracovaný · 01.12.2026",
    );
    expect(ideaListLine({ ...open, project_name: null, project_slug: null }, "01.12.2026")).toBe(
      "Rozpracovaný · 01.12.2026",
    );
  });
});
