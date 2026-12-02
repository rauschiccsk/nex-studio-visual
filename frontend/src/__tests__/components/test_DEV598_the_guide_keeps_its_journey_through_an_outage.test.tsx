/**
 * DEV-598 — the bar of Sprievodca keeps its journey through a short outage of NEX Studio Visual (an update, a network
 * hiccup) and asks again; it forgets the journey only when the server says it is not there or not the person's.
 *
 * Director 02.12.2026 after the update to 5.10.2: „…po nasadenie novej verzie zmizol aj celý panel Sprievodcu. Tento
 * panel tam usí zostať.“ His window read the journey every 10 s — 200 until 11:54:47, one 502 at 11:54:57 during the
 * restart, and from then on nothing: the bar had forgotten the journey. On the fix: „Súhlasím“.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import "@testing-library/jest-dom/vitest";

const { api } = vi.hoisted(() => ({
  api: {
    listJourneysApi: vi.fn(),
    startJourneyApi: vi.fn(),
    getJourneyApi: vi.fn(),
    linkJourneyIdeaApi: vi.fn(),
    linkJourneyVersionApi: vi.fn(),
    cancelJourneyApi: vi.fn(),
  },
}));
vi.mock("@/services/api/journeys", () => api);

import GuideBar, { GUIDE_POLL_MS } from "@/components/journey/GuideBar";
import { ApiError } from "@/services/api";
import { useActiveContextStore } from "@/store/activeContextStore";
import { useJourneyStore } from "@/store/journeyStore";
import type { Journey } from "@/services/api/journeys";

function journey(sentence: string): Journey {
  return {
    id: "j1",
    kind: "change_app",
    title: "Úprava projektu NEX Inbox · NEX Inbox - VERTECO",
    steps: [{ key: "programovanie", label: "Programovanie", state: "current" }],
    current: "programovanie",
    sentence,
    waits: "agent",
    target: {
      path: "/riadiace-centrum",
      label: "Otvoriť Riadiace centrum",
      project_slug: "nex-inbox",
      project_name: "NEX Inbox",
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

const WORKS = "Staviteľ pracuje na fáze Programovanie. Nemusíš nič robiť — ozvem sa, keď budeš na rade.";
const WAITS = "Staviteľ čaká na teba v Riadiacom centre.";

async function nextRead() {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(GUIDE_POLL_MS);
  });
}

async function barThroughOutage(failure: unknown) {
  api.getJourneyApi
    .mockResolvedValueOnce(journey(WORKS))
    .mockRejectedValueOnce(failure)
    .mockResolvedValue(journey(WAITS));
  useJourneyStore.setState({ activeId: "j1" });
  render(
    <MemoryRouter initialEntries={["/riadiace-centrum"]}>
      <GuideBar />
    </MemoryRouter>,
  );
  await screen.findByText(WORKS);
  await nextRead();
}

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  for (const fn of Object.values(api)) fn.mockReset();
  window.sessionStorage.clear();
  window.localStorage.clear();
  useJourneyStore.setState({ activeId: null, current: null, warnings: [] });
  useActiveContextStore.setState({
    selectedProject: { slug: "nex-inbox", name: "NEX Inbox" },
    selectedVersion: { versionId: "v200", versionNumber: "2.0.0" },
  });
});
afterEach(() => vi.useRealTimers());

describe("the bar of Sprievodca through an outage", () => {
  it("keeps the journey when NEX Studio Visual answers 502 while it updates, and reads it again", async () => {
    await barThroughOutage(new ApiError(502, "Bad Gateway"));

    const bar = screen.getByRole("region", { name: "Sprievodca" });
    expect(within(bar).getByText(WORKS)).toBeInTheDocument();
    expect(useJourneyStore.getState().activeId).toBe("j1");

    await nextRead();

    expect(await within(bar).findByText(WAITS)).toBeInTheDocument();
  });

  it("keeps the journey when the network fails", async () => {
    await barThroughOutage(new TypeError("Failed to fetch"));

    expect(screen.getByRole("region", { name: "Sprievodca" })).toBeInTheDocument();
    expect(useJourneyStore.getState().activeId).toBe("j1");
  });

  it("forgets the journey when the server says it is not there or not the person's", async () => {
    await barThroughOutage(new ApiError(404, "Cesta patrí inému kontu."));

    expect(screen.queryByRole("region", { name: "Sprievodca" })).toBeNull();
    expect(useJourneyStore.getState().activeId).toBeNull();
  });
});
