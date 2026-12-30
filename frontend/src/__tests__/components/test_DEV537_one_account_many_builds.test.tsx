/**
 * DEV-537 — one account, many builds: the strip of open versions above every screen (a light for each state, the ones
 * waiting on the person counted, one click switches the window), and the pin kept per window — a new window starts on
 * the person's last build. 28.11.2026 the Director ran builds side by side under three accounts: „…kokpit bude schopný
 * robiť vývoj paralelne. Chcel by som aby prepínanie medzi vetvami bolo jednoduché prehľadné a intuitívne.“
 * DEV-976 — since 28.12.2026 each project once: the server picks the project's one build (its newest, or the one that
 * waits on the person) and the strip draws what it is given.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render as rtlRender, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import type { ReactElement } from "react";
import "@testing-library/jest-dom/vitest";

const { getStanding, openVersion, listSessions } = vi.hoisted(() => ({
  getStanding: vi.fn(),
  openVersion: vi.fn(),
  listSessions: vi.fn(),
}));
vi.mock("@/services/api/standing", () => ({ getStandingApi: getStanding }));
vi.mock("@/services/api/journeys", () => ({ listJourneysApi: vi.fn(() => Promise.resolve([])) }));
vi.mock("@/hooks/useOpenVersionCockpit", () => ({ useOpenVersionCockpit: () => openVersion }));
vi.mock("@/services/api/agentTerminal", () => ({
  listAgentTerminalSessionsApi: listSessions,
  spawnAgentTerminalApi: vi.fn(),
  endAgentTerminalSessionApi: vi.fn(),
}));

import OpenVersionsStrip from "@/components/layout/OpenVersionsStrip";
import { activeContextKey, storedPin, useActiveContextStore } from "@/store/activeContextStore";
import { useAgentTerminalStore } from "@/store/agentTerminalStore";

/** The text a person reads beside the project's badge (DEV-718) — the badge's abbreviation left out. */
function withoutBadge(el: Element | undefined | null): string | undefined {
  if (!el) return undefined;
  const copy = el.cloneNode(true) as Element;
  copy.querySelectorAll("[data-project-badge]").forEach((badge) => badge.remove());
  return copy.textContent ?? undefined;
}


/** The strip lives in the app's router (it opens a journey's screen). */
function render(ui: ReactElement) {
  return rtlRender(<MemoryRouter>{ui}</MemoryRouter>);
}

function version(id: string, number: string, stage: string, status: string) {
  return { version_id: id, version_number: number, stage, status, tasks_done: 0, tasks_total: 0, fast_fix: false };
}

/** DEV-976 — a project's one tab while its build runs. */
function buildTab(projectId: string, name: string, slug: string, build: ReturnType<typeof version> & { waits_on?: string }) {
  return {
    project_id: projectId,
    project_name: name,
    project_slug: slug,
    version_id: build.version_id,
    version_number: build.version_number,
    step: "build",
    build,
    customers_on_uat: 0,
    customers_accepted: 0,
  };
}

const HERMENIA = buildTab("p1", "Orthodox Hermenia", "orthodox-hermenia", version("v1", "2.0.0", "vizual", "awaiting_manazer"));
// NEX Inbox has two builds; the server stands the one waiting on the person for the project.
const INBOX = buildTab("p2", "NEX Inbox", "nex-inbox", version("v3", "1.12.1", "priprava", "blocked"));
const STANDING = { projects: [], strip: [HERMENIA, INBOX] };

beforeEach(() => {
  getStanding.mockReset();
  openVersion.mockReset();
  listSessions.mockReset();
  window.sessionStorage.clear();
  window.localStorage.clear();
  useActiveContextStore.setState({ selectedProject: null, selectedVersion: null });
});
afterEach(() => vi.useRealTimers());

describe("the strip of open versions", () => {
  it("shows each project's build with its phase and light, and counts the ones waiting on the person", async () => {
    getStanding.mockResolvedValue(STANDING);
    // DEV-1091 (the Director 30.12.2026): the selected PROJECT marks its tab, not the selected version — opening a build
    // selects both, as here.
    useActiveContextStore.setState({
      selectedProject: { slug: "nex-inbox", name: "NEX Inbox" },
      selectedVersion: { versionId: "v3", versionNumber: "1.12.1" },
    });
    render(<OpenVersionsStrip />);

    const strip = await screen.findByRole("navigation", { name: "Rozpracované verzie" });
    const chips = within(strip).getAllByRole("button").map((b) => withoutBadge(b));
    expect(chips).toEqual(["Orthodox Hermenia 2.0.0Vizuál · čaká na teba", "NEX Inbox 1.12.1Príprava · zastavená"]);
    expect(within(strip).getByRole("status")).toHaveTextContent("2 čaká na teba");
    expect(within(strip).getByRole("button", { name: /NEX Inbox 1\.12\.1/ })).toHaveAttribute("aria-current", "true");
    expect(within(strip).getByRole("button", { name: /Orthodox Hermenia/ })).not.toHaveAttribute("aria-current");
  });

  it("one click switches this window to that build", async () => {
    getStanding.mockResolvedValue(STANDING);
    render(<OpenVersionsStrip />);

    fireEvent.click(await screen.findByRole("button", { name: /Orthodox Hermenia 2\.0\.0/ }));

    expect(openVersion).toHaveBeenCalledWith("v1", { slug: "orthodox-hermenia", name: "Orthodox Hermenia" });
  });

  it("asks again on its own — a build that starts waiting lights up without a reload", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    getStanding
      .mockResolvedValueOnce({ projects: [], strip: [INBOX] })
      .mockResolvedValue(STANDING);
    render(<OpenVersionsStrip />);
    await screen.findByText("1 čaká na teba");

    await vi.advanceTimersByTimeAsync(15000);

    await waitFor(() => expect(screen.getByText("2 čaká na teba")).toBeInTheDocument());
  });

  it("DEV-571: a build waiting on another project names the project and is not counted as waiting on the person", async () => {
    getStanding.mockResolvedValue({
      projects: [],
      strip: [
        buildTab("p4", "NEX Finance", "nex-finance", {
          ...version("v4", "0.1.0", "programovanie", "blocked"),
          waits_on: "NEX DualBook",
        }),
        HERMENIA,
      ],
    });
    render(<OpenVersionsStrip />);

    const strip = await screen.findByRole("navigation", { name: "Rozpracované verzie" });
    expect(within(strip).getByRole("button", { name: /NEX Finance 0\.1\.0/ })).toHaveTextContent(
      "NEX Finance 0.1.0Programovanie · čaká na NEX DualBook",
    );
    expect(within(strip).getByRole("status")).toHaveTextContent("1 čaká na teba");
  });

  it("nothing open, nothing drawn", async () => {
    getStanding.mockResolvedValue({ projects: [], strip: [] });
    const { container } = render(<OpenVersionsStrip />);
    await waitFor(() => expect(getStanding).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });
});

describe("the pin is the window's", () => {
  const key = activeContextKey(undefined);

  it("two windows keep two builds; a new window starts on the person's last one", async () => {
    // Window A pins Hermenia.
    useActiveContextStore.getState().setSelectedProject({ slug: "orthodox-hermenia", name: "Orthodox Hermenia" });
    const windowA = window.sessionStorage.getItem(key);
    expect(windowA).toContain("orthodox-hermenia");

    // Window B opens: it has nothing of its own and starts on the last pin.
    window.sessionStorage.clear();
    expect(storedPin(key)).toContain("orthodox-hermenia");
    // …and pins NEX Inbox: now the person's last one.
    useActiveContextStore.getState().setSelectedProject({ slug: "nex-inbox", name: "NEX Inbox" });
    expect(window.localStorage.getItem(key)).toContain("nex-inbox");

    // Window A reloads: it reads its own pin, not the one window B wrote.
    window.sessionStorage.setItem(key, windowA!);
    await useActiveContextStore.persist.rehydrate();
    expect(useActiveContextStore.getState().selectedProject?.slug).toBe("orthodox-hermenia");
  });
});

describe("the agent's console is the build's", () => {
  it("the window shows the console of the build it has pinned", async () => {
    const session = (id: string, slug: string) => ({ id, role: "ai-agent", project_slug: slug, ended_at: null });
    listSessions.mockResolvedValue([session("s1", "orthodox-hermenia"), session("s2", "nex-inbox")]);
    useActiveContextStore.setState({ selectedProject: { slug: "nex-inbox", name: "NEX Inbox" } });

    await useAgentTerminalStore.getState().refresh();

    expect(useAgentTerminalStore.getState()["ai-agent"].session?.id).toBe("s2");
  });
});
