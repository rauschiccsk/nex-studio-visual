/**
 * DEV-1091 — the tab of the selected project stands out in the strip at first sight: marked by the selected project, not
 * the selected version, filled with the cockpit's accent colour, and scrolled into view when it is off the strip's edge.
 *
 * 30.12.2026 the Director: „chcel by som aby vybraný projekt bol zretelne farebne označený, to som už prosil aj predtým
 * ale nie je to tak, pozri snímok“ — NEX Finance selected on the UAT page and its tab like the others (the tab was marked
 * only when the selected version was the tab's, and then by a thin border and a 10 % tint); on an earlier screenshot the
 * selected NEX Knowledge stood past the strip's right edge.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, render as rtlRender, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import type { ReactElement } from "react";
import "@testing-library/jest-dom/vitest";

const { getStanding, listJourneys } = vi.hoisted(() => ({ getStanding: vi.fn(), listJourneys: vi.fn() }));
vi.mock("@/services/api/standing", () => ({ getStandingApi: getStanding }));
vi.mock("@/services/api/journeys", () => ({ listJourneysApi: listJourneys }));
vi.mock("@/hooks/useOpenVersionCockpit", () => ({ useOpenVersionCockpit: () => vi.fn() }));

import OpenVersionsStrip from "@/components/layout/OpenVersionsStrip";
import { useActiveContextStore } from "@/store/activeContextStore";

function render(ui: ReactElement) {
  return rtlRender(<MemoryRouter>{ui}</MemoryRouter>);
}

function build(projectId: string, name: string, slug: string, versionId: string, number: string) {
  return {
    project_id: projectId,
    project_name: name,
    project_slug: slug,
    version_id: versionId,
    version_number: number,
    step: "build",
    build: { version_id: versionId, version_number: number, stage: "vizual", status: "agent_working", tasks_done: 0, tasks_total: 0, fast_fix: false },
    customers_on_uat: 0,
    customers_accepted: 0,
  };
}

const HERMENIA = build("p1", "Orthodox Hermenia", "orthodox-hermenia", "v1", "2.3.0");
const INBOX = build("p2", "NEX Inbox", "nex-inbox", "v2", "2.5.1");
/** NEX Finance on its UAT test — the tab of the screenshot. */
const FINANCE = {
  ...build("p3", "NEX Finance", "nex-finance", "v3", "0.7.0"),
  step: "uat_test",
  build: null,
  customer_id: "c1",
  customer_name: "MÁGERSTAV s.r.o.",
  tested: 5,
  total: 15,
};

/** The accent fill of the selected tab — the colour every theme gives „selected“ (nex-shared tokens). */
const FILLED = "bg-[var(--color-accent-primary)]";

const marked = (strip: HTMLElement) =>
  within(strip)
    .getAllByRole("button")
    .filter((b) => b.getAttribute("aria-current") === "true");

beforeEach(() => {
  getStanding.mockReset();
  // A new answer at every ask, as from the server — the same object would let React skip the redraw a poll causes.
  getStanding.mockImplementation(() => Promise.resolve({ projects: [], strip: [{ ...HERMENIA }, { ...INBOX }, { ...FINANCE }] }));
  listJourneys.mockReset();
  listJourneys.mockResolvedValue([]);
  useActiveContextStore.setState({ selectedProject: null, selectedVersion: null });
  Element.prototype.scrollIntoView = vi.fn();
});

describe("the selected project stands out in the strip (DEV-1091)", () => {
  it("its tab is marked by the selected project even when another version of it is selected", async () => {
    useActiveContextStore.setState({
      selectedProject: { slug: "nex-finance", name: "NEX Finance" },
      selectedVersion: { versionId: "older", versionNumber: "0.6.0" },
    });
    render(<OpenVersionsStrip />);

    const strip = await screen.findByRole("navigation", { name: "Rozpracované verzie" });
    await waitFor(() => expect(marked(strip).map((b) => b.textContent)).toEqual([expect.stringContaining("NEX Finance")]));
  });

  it("a version selected of another project marks nothing of that project — the selected project counts", async () => {
    useActiveContextStore.setState({
      selectedProject: { slug: "nex-inbox", name: "NEX Inbox" },
      selectedVersion: { versionId: "v1", versionNumber: "2.3.0" },
    });
    render(<OpenVersionsStrip />);

    const strip = await screen.findByRole("navigation", { name: "Rozpracované verzie" });
    await waitFor(() => expect(marked(strip).map((b) => b.textContent)).toEqual([expect.stringContaining("NEX Inbox")]));
  });

  it("no tab is marked when the selected project is not in the strip", async () => {
    useActiveContextStore.setState({ selectedProject: { slug: "nex-manager", name: "NEX Manager" } });
    render(<OpenVersionsStrip />);

    const strip = await screen.findByRole("navigation", { name: "Rozpracované verzie" });
    await screen.findByRole("button", { name: /NEX Finance/ });
    expect(marked(strip)).toEqual([]);
    expect(strip.querySelectorAll(`[class*="${FILLED}"]`)).toHaveLength(0);
  });

  it("the selected tab is filled with the accent colour and its words are white on it; the others are not", async () => {
    useActiveContextStore.setState({ selectedProject: { slug: "nex-finance", name: "NEX Finance" } });
    render(<OpenVersionsStrip />);

    const finance = await screen.findByRole("button", { name: /NEX Finance/ });
    await waitFor(() => expect(finance.className).toContain(FILLED));
    expect(finance.className).toContain("ring-2");
    const line = within(finance).getByTitle("Skúška v UAT MÁGERSTAV s.r.o. · otestované 5 z 15");
    expect(line.className).toContain("text-white");
    expect(within(finance).getByText("NEX Finance").className).toContain("text-white");
    for (const name of [/Orthodox Hermenia/, /NEX Inbox/]) {
      expect(screen.getByRole("button", { name }).className).not.toContain(FILLED);
    }
  });

  it("the selected tab is scrolled into view once per selection — not again at every poll", async () => {
    useActiveContextStore.setState({ selectedProject: { slug: "nex-finance", name: "NEX Finance" } });
    render(<OpenVersionsStrip />);

    const finance = await screen.findByRole("button", { name: /NEX Finance/ });
    const scrolled = Element.prototype.scrollIntoView as ReturnType<typeof vi.fn>;
    await waitFor(() => expect(scrolled).toHaveBeenCalledTimes(1));
    expect(scrolled.mock.contexts[0]).toBe(finance);
    expect(scrolled.mock.calls[0]?.[0]).toEqual({ block: "nearest", inline: "nearest" });

    // The strip asks again (the window comes back to the front) — the person may have scrolled away on purpose.
    await act(async () => {
      window.dispatchEvent(new Event("focus"));
    });
    await waitFor(() => expect(getStanding).toHaveBeenCalledTimes(2));
    expect(scrolled).toHaveBeenCalledTimes(1);

    // Another project selected — its tab comes into view.
    act(() => useActiveContextStore.setState({ selectedProject: { slug: "orthodox-hermenia", name: "Orthodox Hermenia" } }));
    await waitFor(() => expect(scrolled).toHaveBeenCalledTimes(2));
    expect(scrolled.mock.contexts[1]).toBe(screen.getByRole("button", { name: /Orthodox Hermenia/ }));
  });
});
