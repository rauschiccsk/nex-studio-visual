/**
 * DEV-1100 — Riadiace centrum names the version it shows; when the project stands at another version (the one its tab
 * in the strip „Rozpracované“ leads to) it says which and at what step, and opens it with one click. The strip gives
 * its tabs to Riadiace centrum.
 *
 * 30.12.2026 the Director, the fast fix NEX Finance 0.7.2 at work while the window showed the finished 0.7.1 with
 * „Prejsť na nasadenie“: „Beží rýchla oprava 0.7.2 ale je tam aktívne tlačidlo Prejsť na nasadenie, v bočnom panely
 * ukazuje, že vybratá verzia je 0.7.1“.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import "@testing-library/jest-dom/vitest";

const { getStanding, listJourneys, getVersion, changes } = vi.hoisted(() => ({
  getStanding: vi.fn(),
  listJourneys: vi.fn(),
  getVersion: vi.fn(),
  changes: [] as ((change: { method: string; path: string }) => void)[],
}));
vi.mock("nex-shared", async (importOriginal) => ({
  ...(await importOriginal<typeof import("nex-shared")>()),
  onServerChange: (listener: (change: { method: string; path: string }) => void) => {
    changes.push(listener);
    return () => changes.splice(changes.indexOf(listener), 1);
  },
}));
vi.mock("@/services/api/standing", () => ({ getStandingApi: getStanding }));
vi.mock("@/services/api/journeys", () => ({ listJourneysApi: listJourneys }));
vi.mock("@/services/api/versions", () => ({ getVersion }));

import ShownVersionBar from "@/components/controlCenter/ShownVersionBar";
import OpenVersionsStrip from "@/components/layout/OpenVersionsStrip";
import type { StripTab } from "@/services/api/standing";
import { useActiveContextStore } from "@/store/activeContextStore";
import { useStripStore } from "@/store/stripStore";

const FIN = { slug: "nex-finance", name: "NEX Finance" };

function tab(over: Partial<StripTab>): StripTab {
  return {
    project_id: "p-fin",
    project_name: FIN.name,
    project_slug: FIN.slug,
    version_id: "v-072",
    version_number: "0.7.2",
    step: "build",
    build: {
      version_id: "v-072",
      version_number: "0.7.2",
      stage: "verifikacia",
      status: "agent_working",
      tasks_done: 3,
      tasks_total: 3,
      fast_fix: true,
      waits_on_checks: false,
      agreement_running: false,
    },
    customers_on_uat: 0,
    customers_accepted: 0,
    ...over,
  };
}

function showing(versionId: string, versionNumber: string) {
  return render(
    <MemoryRouter>
      <ShownVersionBar
        projectSlug={FIN.slug}
        projectName={FIN.name}
        versionId={versionId}
        versionNumber={versionNumber}
      />
    </MemoryRouter>,
  );
}

beforeEach(() => {
  useStripStore.setState({ tabs: [] });
  useActiveContextStore.setState({ selectedProject: FIN, selectedVersion: { versionId: "v-071", versionNumber: "0.7.1" } });
  getVersion.mockReset();
});
afterEach(cleanup);

describe("DEV-1100 — Riadiace centrum names the version it shows", () => {
  it("names the project and the version on the screen", () => {
    showing("v-071", "0.7.1");
    expect(screen.getByText("NEX Finance 0.7.1")).toBeInTheDocument();
  });

  it("says the version the project stands at, at its step, and opens it with one click", async () => {
    useStripStore.setState({ tabs: [tab({})] });
    getVersion.mockResolvedValue({ id: "v-072", version_number: "0.7.2" });
    showing("v-071", "0.7.1");

    expect(screen.getByRole("status")).toHaveTextContent(
      /^Projekt práve stojí na verzii 0\.7\.2 — Verifikácia · agent pracuje\.Otvoriť 0\.7\.2$/,
    );
    fireEvent.click(screen.getByRole("button", { name: "Otvoriť 0.7.2" }));
    await waitFor(() =>
      expect(useActiveContextStore.getState().selectedVersion).toEqual({ versionId: "v-072", versionNumber: "0.7.2" }),
    );
    expect(getVersion).toHaveBeenCalledWith("v-072");
  });

  it("says nothing more when the project stands at the version on the screen", () => {
    useStripStore.setState({ tabs: [tab({})] });
    showing("v-072", "0.7.2");
    expect(screen.getByText("NEX Finance 0.7.2")).toBeInTheDocument();
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });

  it("does not take another project's tab for this project's", () => {
    useStripStore.setState({ tabs: [tab({ project_id: "p-nmg", project_slug: "nex-manager", project_name: "NEX Manager" })] });
    showing("v-071", "0.7.1");
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });
});

describe("DEV-1100 — the strip gives its tabs to Riadiace centrum", () => {
  it("keeps the tabs it shows in the store, and empties it when it goes away", async () => {
    const shown = [tab({})];
    getStanding.mockResolvedValue({ strip: shown });
    listJourneys.mockResolvedValue([]);
    const { unmount } = render(
      <MemoryRouter>
        <OpenVersionsStrip />
      </MemoryRouter>,
    );
    await waitFor(() => expect(useStripStore.getState().tabs).toEqual(shown));
    act(() => unmount());
    expect(useStripStore.getState().tabs).toEqual([]);
  });

  it("reads anew at once when the person changes something on the server — a started fast fix is the step at once", async () => {
    const before = [tab({ version_id: "v-071", version_number: "0.7.1", step: "uat_test", build: null })];
    const after = [tab({})];
    getStanding.mockResolvedValue({ strip: before });
    listJourneys.mockResolvedValue([]);
    render(
      <MemoryRouter>
        <OpenVersionsStrip />
      </MemoryRouter>,
    );
    await waitFor(() => expect(useStripStore.getState().tabs).toEqual(before));
    const asked = getStanding.mock.calls.length;

    getStanding.mockResolvedValue({ strip: after });
    act(() => {
      for (const listener of [...changes]) listener({ method: "POST", path: "/pipeline/v-072/action" });
    });

    await waitFor(() => expect(useStripStore.getState().tabs).toEqual(after));
    expect(getStanding.mock.calls.length).toBe(asked + 1);
  });
});
