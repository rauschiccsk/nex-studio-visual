/**
 * DEV-565 — the bar of Sprievodca stands on its journey's screens only; with another project open the journey waits as
 * its tile in Rozpracované.
 *
 * 30.11.2026: the Director followed the journey „Nový projekt“ (NEX Finance, at the Projektant) and opened the Riadiace
 * centrum of NEX DualBook 0.2.0 — the bar „Opíš Projektantovi, akú aplikáciu chceš“ stood above it. Director:
 * „Riadok ohľadom nového projektu zostáva stale na obrazovke, nepozerajúc na to, že mám otvorený iný projekt“.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import "@testing-library/jest-dom/vitest";

const { api } = vi.hoisted(() => ({
  api: {
    listJourneysApi: vi.fn(),
    getJourneyApi: vi.fn(),
    linkJourneyIdeaApi: vi.fn(),
    linkJourneyVersionApi: vi.fn(),
    cancelJourneyApi: vi.fn(),
  },
}));
vi.mock("@/services/api/journeys", () => api);

import GuideBar from "@/components/journey/GuideBar";
import { standsHere } from "@/lib/guidePlace";
import { useActiveContextStore } from "@/store/activeContextStore";
import { useJourneyStore } from "@/store/journeyStore";
import type { Journey } from "@/services/api/journeys";

function journey(target: Journey["target"]): Journey {
  return {
    id: "j1",
    kind: "new_app",
    title: "Nový projekt",
    steps: [{ key: "napad", label: "Projektant", state: "current" }],
    current: "napad",
    sentence: "Opíš Projektantovi, akú aplikáciu chceš — spolu z toho spravíte zadanie.",
    waits: "manazer",
    target,
    finished: false,
    idea_id: "i1",
    project_id: null,
    version_id: null,
    warnings: [],
  } as Journey;
}

const AT_THE_PROJEKTANT = journey({ path: "/projektant/i1", label: "Otvoriť Projektanta" });
const OF_A_PROJECT = journey({
  path: "/riadiace-centrum",
  label: "Otvoriť Riadiace centrum",
  project_slug: "nex-finance",
  project_name: "NEX Finance",
  version_id: "v1",
  version_number: "0.1.0",
});
const ITS_VERSION_TO_FOUND = journey({
  path: "/projects/nex-finance/versions/new",
  label: "Otvoriť Novú verziu",
  project_slug: "nex-finance",
  project_name: "NEX Finance",
});

describe("where the bar stands (DEV-565)", () => {
  it.each([
    ["the Sprievodca", AT_THE_PROJEKTANT, "/sprievodca", "nex-dualbook", true],
    ["the Projektant while the journey is at it", AT_THE_PROJEKTANT, "/projektant/i1", "nex-dualbook", true],
    ["the list of the Projektant too", AT_THE_PROJEKTANT, "/projektant", null, true],
    ["another project's Riadiace centrum", AT_THE_PROJEKTANT, "/riadiace-centrum", "nex-dualbook", false],
    ["the Prehľad with another project pinned", AT_THE_PROJEKTANT, "/", "nex-dualbook", false],
    ["any screen of the journey's project", OF_A_PROJECT, "/poradca", "nex-finance", true],
    ["the same screen of another project", OF_A_PROJECT, "/riadiace-centrum", "nex-dualbook", false],
    ["the Projektant once the journey left it", OF_A_PROJECT, "/projektant/i1", "nex-dualbook", false],
    ["its project's own page, by its address", ITS_VERSION_TO_FOUND, "/projects/nex-finance/versions/new", "nex-dualbook", true],
    ["another project's page", ITS_VERSION_TO_FOUND, "/projects/nex-dualbook", "nex-dualbook", false],
  ])("%s → %s", (_what, followed, path, pinned, stands) => {
    expect(standsHere(followed, path, pinned)).toBe(stands);
  });
});

function at(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <GuideBar />
    </MemoryRouter>,
  );
}

describe("the bar on the screen (DEV-565)", () => {
  beforeEach(() => {
    for (const fn of Object.values(api)) fn.mockReset();
    window.sessionStorage.clear();
    window.localStorage.clear();
    api.getJourneyApi.mockResolvedValue(AT_THE_PROJEKTANT);
    useJourneyStore.setState({ activeId: "j1", current: AT_THE_PROJEKTANT, warnings: [] });
    useActiveContextStore.setState({ selectedProject: { slug: "nex-dualbook", name: "NEX DualBook" }, selectedVersion: null });
  });

  it("is not above the Riadiace centrum of another project, and the journey is still followed", async () => {
    at("/riadiace-centrum");

    await vi.waitFor(() => expect(api.getJourneyApi).toHaveBeenCalled());
    expect(screen.queryByRole("region", { name: "Sprievodca" })).toBeNull();
    expect(useJourneyStore.getState().activeId).toBe("j1");
  });

  it("stands above its step's screen", async () => {
    at("/projektant/i1");

    expect(await screen.findByRole("region", { name: "Sprievodca" })).toHaveTextContent("Opíš Projektantovi");
  });
});
