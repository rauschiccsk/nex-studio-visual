/**
 * DEV-596 — the bar of Sprievodca offers the step's screen only when it helps: the person is on turn and that screen,
 * with the step's project and version, is not the one open. The button says which screen it opens; „Pokračovať“ stays
 * the build's own word in Riadiace centrum.
 *
 * Director 02.12.2026, on the bar in Riadiace centrum while the Staviteľ was coding NEX Inbox 2.0.0: „Chlapci hlásili,
 * že na pravej strane je tlačidlo "Pokračovať" je to mätúce. Toto tlačidlo malo by byť zobrazené len vtedy ak skutočne
 * má zmysel - teraz je tam stále.“ — on the fix: „Súhlasím, urob tiket…“.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import "@testing-library/jest-dom/vitest";

const { navigate, api } = vi.hoisted(() => ({
  navigate: vi.fn(),
  api: {
    listJourneysApi: vi.fn(),
    startJourneyApi: vi.fn(),
    getJourneyApi: vi.fn(),
    linkJourneyIdeaApi: vi.fn(),
    linkJourneyVersionApi: vi.fn(),
    cancelJourneyApi: vi.fn(),
  },
}));
vi.mock("react-router-dom", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react-router-dom")>();
  return { ...actual, useNavigate: () => navigate };
});
vi.mock("@/services/api/journeys", () => api);

import GuideBar from "@/components/journey/GuideBar";
import { useActiveContextStore } from "@/store/activeContextStore";
import { useJourneyStore } from "@/store/journeyStore";
import type { Journey } from "@/services/api/journeys";

const STEPS = ["Projektant", "Nová verzia", "Príprava", "Návrh", "Vizuál", "Programovanie", "Verifikácia", "UAT", "PROD"];
const BUILD = { slug: "nex-inbox", name: "NEX Inbox" };

function building(waits: "agent" | "manazer"): Journey {
  return {
    id: "j1",
    kind: "change_app",
    title: "Úprava projektu NEX Inbox · NEX Inbox - VERTECO",
    steps: STEPS.map((label, k) => ({ key: `k${k}`, label, state: k < 5 ? "done" : k === 5 ? "current" : "next" })),
    current: "programovanie",
    sentence:
      waits === "agent"
        ? "Staviteľ pracuje na fáze Programovanie. Nemusíš nič robiť — ozvem sa, keď budeš na rade."
        : "Staviteľ čaká na teba v Riadiacom centre.",
    waits,
    target: {
      path: "/riadiace-centrum",
      label: "Otvoriť Riadiace centrum",
      project_slug: BUILD.slug,
      project_name: BUILD.name,
      version_id: "v200",
      version_number: "2.0.0",
    },
    finished: false,
    idea_id: "i1",
    project_id: "p1",
    version_id: "v200",
    warnings: [],
  } as Journey;
}

async function barAt(path: string, journey: Journey) {
  api.getJourneyApi.mockResolvedValue(journey);
  useJourneyStore.setState({ activeId: "j1" });
  render(
    <MemoryRouter initialEntries={[path]}>
      <GuideBar />
    </MemoryRouter>,
  );
  const bar = await screen.findByRole("region", { name: "Sprievodca" });
  await within(bar).findByText(journey.sentence);
  return bar;
}

/** The buttons of the bar that move the person somewhere — „Ukončiť cestu“ is the journey's own. */
function ways(bar: HTMLElement): string[] {
  return within(bar)
    .queryAllByRole("button")
    .map((b) => b.textContent?.trim() ?? "")
    .filter((text) => !text.includes("Ukončiť cestu"));
}

beforeEach(() => {
  navigate.mockReset();
  for (const fn of Object.values(api)) fn.mockReset();
  window.sessionStorage.clear();
  window.localStorage.clear();
  useJourneyStore.setState({ activeId: null, current: null, warnings: [] });
  useActiveContextStore.setState({
    selectedProject: BUILD,
    selectedVersion: { versionId: "v200", versionNumber: "2.0.0" },
  });
});

describe("the bar of Sprievodca offers the step's screen", () => {
  it("not while the Staviteľ works — the bar says there is nothing to do, and nothing to click", async () => {
    const bar = await barAt("/poznamky", building("agent"));

    expect(ways(bar)).toEqual([]);
  });

  it("not when the person already stands on that screen with the step's version", async () => {
    const bar = await barAt("/riadiace-centrum", building("manazer"));

    expect(ways(bar)).toEqual([]);
  });

  it("when the person is on turn and elsewhere — naming the screen, opening it with the project and version", async () => {
    useActiveContextStore.setState({ selectedProject: BUILD, selectedVersion: null });
    const bar = await barAt("/poznamky", building("manazer"));

    expect(ways(bar)).toEqual(["Otvoriť Riadiace centrum"]);
    fireEvent.click(within(bar).getByRole("button", { name: "Otvoriť Riadiace centrum" }));

    expect(navigate).toHaveBeenCalledWith("/riadiace-centrum");
    expect(useActiveContextStore.getState().selectedVersion).toEqual({ versionId: "v200", versionNumber: "2.0.0" });
  });

  it("when the screen is open with another version of the project — the button pins the step's one", async () => {
    useActiveContextStore.setState({ selectedProject: BUILD, selectedVersion: { versionId: "v130", versionNumber: "1.3.0" } });
    const bar = await barAt("/riadiace-centrum", building("manazer"));

    fireEvent.click(within(bar).getByRole("button", { name: "Otvoriť Riadiace centrum" }));

    expect(useActiveContextStore.getState().selectedVersion).toEqual({ versionId: "v200", versionNumber: "2.0.0" });
  });

  it("when the talk is open but another project is pinned — the button pins the journey's project", async () => {
    useActiveContextStore.setState({ selectedProject: { slug: "nex-manager", name: "NEX Manager" }, selectedVersion: null });
    const talk: Journey = {
      ...building("manazer"),
      current: "napad",
      sentence: "Dopíš s Projektantom zadanie zmeny.",
      target: { path: "/projektant/i1", label: "Otvoriť Projektanta", project_slug: BUILD.slug, project_name: BUILD.name },
    } as Journey;
    const bar = await barAt("/projektant/i1", talk);

    fireEvent.click(within(bar).getByRole("button", { name: "Otvoriť Projektanta" }));

    expect(useActiveContextStore.getState().selectedProject).toEqual(BUILD);
  });

  it("never with the build's word „Pokračovať“", async () => {
    const bar = await barAt("/uat", building("manazer"));

    expect(ways(bar)).toEqual(["Otvoriť Riadiace centrum"]);
    expect(within(bar).queryByRole("button", { name: "Pokračovať" })).toBeNull();
  });
});
