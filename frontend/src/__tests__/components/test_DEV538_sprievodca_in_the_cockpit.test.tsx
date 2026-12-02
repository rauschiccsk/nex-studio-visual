/**
 * DEV-538 — Sprievodca in the cockpit: the two journeys started on the Prehľad, the bar above every screen (the whole
 * way, what to do now, a button to the right screen with the right project and version), the next screen opened
 * when a step is done, and the idea and the version handed to the journey. Director 28.11.2026: „…myšlienku
 * Sprievodca čo sme urobili do našich aplikácii by sme uplatnili aj v kokpite“; to PROD: „Súhlasím“.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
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
const { getStanding } = vi.hoisted(() => ({ getStanding: vi.fn() }));
vi.mock("@/services/api/standing", () => ({ getStandingApi: getStanding }));
vi.mock("@/hooks/useOpenVersionCockpit", () => ({ useOpenVersionCockpit: () => vi.fn() }));

import GuideBar, { GUIDE_POLL_MS } from "@/components/journey/GuideBar";
import { ApiError } from "@/services/api";
import JourneyStart from "@/components/journey/JourneyStart";
import OpenVersionsStrip from "@/components/layout/OpenVersionsStrip";
import { useActiveContextStore } from "@/store/activeContextStore";
import { ideaStartedOnJourney, useJourneyStore, versionFoundedOnJourney } from "@/store/journeyStore";
import type { Journey } from "@/services/api/journeys";
import type { ProjectRead } from "@/types";

const LABELS = ["Projektant", "Nová verzia", "Príprava", "Návrh", "Vizuál", "Programovanie", "Verifikácia", "UAT", "PROD"];
const KEYS = ["napad", "nova_verzia", "priprava", "navrh", "vizual", "programovanie", "verifikacia", "uat", "prod"];

function journey(at: string, over: Partial<Journey> = {}): Journey {
  const i = KEYS.indexOf(at);
  return {
    id: "j1",
    kind: "change_app",
    title: "Skupiny podľa farností",
    steps: KEYS.map((key, k) => ({ key, label: LABELS[k]!, state: k < i ? "done" : k === i ? "current" : "next" })),
    current: at,
    sentence: `Krok ${at}.`,
    waits: "manazer",
    target: { path: `/screen-${at}`, label: `Otvoriť ${at}`, project_slug: "nex-manager", project_name: "NEX Manager", version_id: "v1", version_number: "1.7.0" },
    finished: false,
    idea_id: "i1",
    project_id: "p1",
    version_id: null,
    warnings: [],
    ...over,
  } as Journey;
}

function at(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <GuideBar />
    </MemoryRouter>,
  );
}

beforeEach(() => {
  navigate.mockReset();
  for (const fn of Object.values(api)) fn.mockReset();
  window.sessionStorage.clear();
  window.localStorage.clear();
  useJourneyStore.setState({ activeId: null, current: null, warnings: [] });
  useActiveContextStore.setState({ selectedProject: null, selectedVersion: null });
});
afterEach(() => vi.useRealTimers());

describe("the bar of Sprievodca", () => {
  // DEV-565: the bar stands where the journey's project is pinned — these walk the journey of NEX Manager.
  beforeEach(() => useActiveContextStore.setState({ selectedProject: { slug: "nex-manager", name: "NEX Manager" } }));

  it("shows the whole way, the step it stands on and what to do; its button opens the screen with the build pinned", async () => {
    api.getJourneyApi.mockResolvedValue(journey("vizual"));
    useJourneyStore.setState({ activeId: "j1" });
    at("/");

    const bar = await screen.findByRole("region", { name: "Sprievodca" });
    expect(within(bar).getByText(/Sprievodca · Skupiny podľa farností/)).toBeInTheDocument();
    expect(within(bar).getAllByRole("listitem").map((li) => li.textContent?.replace("›", ""))).toEqual(LABELS);
    expect(within(bar).getByText("Vizuál")).toHaveAttribute("aria-current", "step");
    expect(within(bar).getByText("Krok vizual.")).toBeInTheDocument();

    fireEvent.click(within(bar).getByRole("button", { name: "Otvoriť vizual" }));

    expect(useActiveContextStore.getState().selectedProject).toEqual({ slug: "nex-manager", name: "NEX Manager" });
    expect(useActiveContextStore.getState().selectedVersion).toEqual({ versionId: "v1", versionNumber: "1.7.0" });
    expect(navigate).toHaveBeenCalledWith("/screen-vizual");
  });

  it("a done step takes the person on, when he was on its screen", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    api.getJourneyApi.mockResolvedValueOnce(journey("navrh")).mockResolvedValue(journey("vizual"));
    useJourneyStore.setState({ activeId: "j1" });
    at("/screen-navrh");
    await screen.findByText("Krok navrh.");

    await act(async () => {
      await vi.advanceTimersByTimeAsync(GUIDE_POLL_MS);
    });

    await waitFor(() => expect(navigate).toHaveBeenCalledWith("/screen-vizual"));
    expect(screen.getByText("Krok vizual.")).toBeInTheDocument();
  });

  it("…but not when he is elsewhere — the bar moves, the screen stays", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    api.getJourneyApi.mockResolvedValueOnce(journey("navrh")).mockResolvedValue(journey("vizual"));
    useJourneyStore.setState({ activeId: "j1" });
    at("/poznamky");
    await screen.findByText("Krok navrh.");

    await act(async () => {
      await vi.advanceTimersByTimeAsync(GUIDE_POLL_MS);
    });

    expect(await screen.findByText("Krok vizual.")).toBeInTheDocument();
    expect(navigate).not.toHaveBeenCalled();
  });

  it("a finished journey says so and closes; „Ukončiť cestu“ ends it", async () => {
    api.getJourneyApi.mockResolvedValue(journey("prod", { finished: true, current: null, target: null, sentence: "Hotovo — verzia 1.7.0 je v PROD." }));
    useJourneyStore.setState({ activeId: "j1" });
    const { unmount } = at("/");
    fireEvent.click(await screen.findByRole("button", { name: "Zavrieť" }));
    expect(useJourneyStore.getState().activeId).toBeNull();
    unmount();

    api.getJourneyApi.mockResolvedValue(journey("uat"));
    api.cancelJourneyApi.mockResolvedValue(undefined);
    useJourneyStore.setState({ activeId: "j1", current: null });
    at("/");
    fireEvent.click(await screen.findByRole("button", { name: /Ukončiť cestu/ }));
    await waitFor(() => expect(useJourneyStore.getState().activeId).toBeNull());
    expect(api.cancelJourneyApi).toHaveBeenCalledWith("j1");
  });

  it("a journey the server no longer has is left", async () => {
    // DEV-598: what the server answers for a journey it does not have (or not the person's) — a 502 is not that.
    api.getJourneyApi.mockRejectedValue(new ApiError(404, "Cesta patrí inému kontu."));
    useJourneyStore.setState({ activeId: "j1" });
    at("/");
    await waitFor(() => expect(useJourneyStore.getState().activeId).toBeNull());
  });
});

describe("the two journeys on the Prehľad", () => {
  const projects = [{ id: "p1", name: "NEX Manager" }] as ProjectRead[];

  it("a new project starts with the Projektant and the window follows it", async () => {
    api.startJourneyApi.mockResolvedValue(journey("napad", { kind: "new_app" }));
    render(<JourneyStart projects={projects} />);

    fireEvent.click(screen.getByRole("button", { name: "Začať nový projekt" }));

    await waitFor(() => expect(navigate).toHaveBeenCalledWith("/projektant"));
    expect(api.startJourneyApi).toHaveBeenCalledWith("new_app", undefined);
    expect(useJourneyStore.getState().activeId).toBe("j1");
  });

  it("a change needs its application first", async () => {
    api.startJourneyApi.mockResolvedValue(journey("napad"));
    render(<JourneyStart projects={projects} />);
    expect(screen.getByRole("button", { name: "Začať úpravu" })).toBeDisabled();

    fireEvent.change(screen.getByRole("combobox", { name: "Projekt" }), { target: { value: "p1" } });
    fireEvent.click(screen.getByRole("button", { name: "Začať úpravu" }));

    await waitFor(() => expect(api.startJourneyApi).toHaveBeenCalledWith("change_app", "p1"));
  });
});

describe("the idea and the version go to the journey", () => {
  it("an idea started on a journey without one belongs to it — never to one that has its idea", async () => {
    api.linkJourneyIdeaApi.mockResolvedValue(journey("napad", { idea_id: "i9" }));
    useJourneyStore.setState({ activeId: "j1", current: journey("napad", { idea_id: null }) });
    await ideaStartedOnJourney("i9");
    expect(api.linkJourneyIdeaApi).toHaveBeenCalledWith("j1", "i9");

    api.linkJourneyIdeaApi.mockClear();
    await ideaStartedOnJourney("i10");
    expect(api.linkJourneyIdeaApi).not.toHaveBeenCalled();
  });

  it("a version founded on „Nová verzia“ of the same application belongs to the change — and what did not go is said", async () => {
    api.linkJourneyVersionApi.mockResolvedValue(journey("priprava", { warnings: ["Tiket z rozhovoru s Projektantom sa do verzie nedostal."] }));
    useJourneyStore.setState({ activeId: "j1", current: journey("nova_verzia") });

    await versionFoundedOnJourney("v2", "nex-inbox");
    expect(api.linkJourneyVersionApi).not.toHaveBeenCalled();
    await versionFoundedOnJourney("v2", "nex-manager");

    expect(api.linkJourneyVersionApi).toHaveBeenCalledWith("j1", "v2");
    expect(useJourneyStore.getState().warnings).toEqual(["Tiket z rozhovoru s Projektantom sa do verzie nedostal."]);
  });
});

describe("the strip shows journeys that are no version yet", () => {
  it("an idea on its way is in the strip; a click follows it and opens its screen", async () => {
    getStanding.mockResolvedValue({ projects: [] });
    api.listJourneysApi.mockResolvedValue([
      journey("napad", { id: "j7", kind: "new_app", title: "Pravoslávny kalendár", target: { path: "/projektant/i7" } as Journey["target"] }),
    ]);
    render(
      <MemoryRouter>
        <OpenVersionsStrip />
      </MemoryRouter>,
    );

    const chip = await screen.findByRole("button", { name: /Pravoslávny kalendár/ });
    expect(chip).toHaveTextContent("Projektant · rozpracovaný");
    fireEvent.click(chip);

    expect(useJourneyStore.getState().activeId).toBe("j7");
    expect(navigate).toHaveBeenCalledWith("/projektant/i7");
  });
});
