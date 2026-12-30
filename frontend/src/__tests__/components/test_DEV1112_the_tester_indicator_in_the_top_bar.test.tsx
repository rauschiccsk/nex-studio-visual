/**
 * DEV-1112 — the blue indicator of Tester UAT in the top bar, and its list of runs going and waiting.
 *
 * The Director, 30.12.2026: „Na hornej lište kokpitu, kde máme indikátor tokenov, chcem pridať ďalší indikátor na
 * testerov. Tento indikátor bude vždy modrý. … Pri tom indikátore malú ikonku, ktorý otvorí zoznam testov, tie ktoré už
 * bežia a tie ktoré čakajú. V tomto zozname, aby som mohol meniť poradie čakajúcich testov.“ — „Nie, poradie môže meniť
 * len admin“. A run of a project the person has no access to is only „beh iného projektu“.
 */

import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";
import { MemoryRouter } from "react-router-dom";

import SkusacQueueBar from "@/components/layout/SkusacQueueBar";
import Topbar from "@/components/layout/Topbar";
import { useAuthStore } from "@/store/authStore";
import { runSummary } from "@/lib/skusac";
import { ApiError } from "@/services/api";
import type { SkusacQueue, SkusacQueueRun, SkusacRun } from "@/types/deploy";
import { asTheServerAnswers } from "@/__tests__/skusacRunAnswer";

const api = vi.hoisted(() => ({ getSkusacQueue: vi.fn(), reorderSkusacQueue: vi.fn() }));
vi.mock("@/services/api/skusac", () => api);
vi.mock("@/services/api/subscriptionUsage", () => ({
  getSubscriptionUsage: vi.fn(async () => ({ windows: [] })),
  checkSubscriptionUsage: vi.fn(),
}));
vi.mock("@/hooks/useTheme", () => ({ useTheme: () => ({ isDark: false, toggleDark: vi.fn() }) }));

const HIDDEN: SkusacQueueRun = { visible: false, place: null };

function going(over: Partial<SkusacQueueRun> = {}): SkusacQueueRun {
  return {
    visible: true,
    id: "run-going",
    project_name: "NEX Inbox",
    customer_name: "MÁGERSTAV s.r.o.",
    version_number: "2.5.1",
    started_by: "Zoltán Rausch",
    since: "2026-12-30T09:15:00Z",
    card: 11,
    cards: 19,
    place: null,
    waits_for: null,
    ...over,
  };
}

function waiting(id: string, place: number, project: string, waitsFor: string): SkusacQueueRun {
  return {
    visible: true,
    id,
    project_name: project,
    customer_name: "ICC s.r.o.",
    version_number: "1.0.0",
    started_by: "Zoltán Rausch",
    since: "2026-12-30T09:20:00Z",
    card: null,
    cards: null,
    place,
    waits_for: waitsFor,
  };
}

function queue(over: Partial<SkusacQueue> = {}): SkusacQueue {
  return {
    going: [going(), { ...HIDDEN }, going({ id: "run-3", project_name: "NEX DualBook", card: null })],
    waiting: [
      waiting("w-1", 1, "NEX HelpDesk", "čaká na MÁGERSTAV s.r.o. — beží NEX Inbox 2.5.1"),
      { ...HIDDEN, place: 2 },
      waiting("w-3", 3, "NEX Legal Watch", "čaká na voľné miesto (3 z 8)"),
    ],
    runs_at_once: 8,
    can_reorder: false,
    ...over,
  };
}

const opener = () => screen.getByRole("button", { name: "Zoznam behov Testera UAT" });

beforeEach(() => {
  api.getSkusacQueue.mockReset();
  api.reorderSkusacQueue.mockReset();
});

describe("the indicator of Tester UAT in the top bar (DEV-1112)", () => {
  it("every signed-in person has it in the top bar, before the limit of the subscription", async () => {
    api.getSkusacQueue.mockResolvedValue(queue());
    useAuthStore.setState({
      user: {
        id: "u-1",
        username: "manazer",
        email: "manazer@example.com",
        role: "shu",
        is_active: true,
        created_at: "2026-11-07T14:41:23Z",
        updated_at: "2026-11-07T14:41:23Z",
      },
    });

    render(
      <MemoryRouter initialEntries={["/projects"]}>
        <Topbar />
      </MemoryRouter>,
    );

    const indicator = await screen.findByTestId("skusac-queue");
    const limit = (await screen.findByTestId("subscription-usage")).closest(".relative");
    expect(indicator.nextElementSibling).toBe(limit);
    expect(limit?.nextElementSibling).toBe(screen.getByTestId("account-chip"));
    useAuthStore.setState({ user: null });
  });

  it("is always blue and filled with the runs going out of the runs at once, with how many wait", async () => {
    api.getSkusacQueue.mockResolvedValue(queue());

    render(<SkusacQueueBar />);

    expect(await screen.findByTestId("skusac-queue-count")).toHaveTextContent("3 z 8");
    expect(screen.getByTestId("skusac-queue-waiting-count")).toHaveTextContent("· 3 čakajú");
    const fill = screen.getByTestId("skusac-queue-fill");
    expect(fill.style.width).toBe("37.5%");
    expect(fill.style.backgroundColor).toBe("var(--color-status-info)");
    expect(screen.getByTestId("skusac-queue-count").style.color).toBe("var(--color-status-info)");
  });

  it("is there with no run too, and stays away when the list is not for the person", async () => {
    api.getSkusacQueue.mockResolvedValueOnce(queue({ going: [], waiting: [] }));
    const { unmount } = render(<SkusacQueueBar />);
    expect(await screen.findByTestId("skusac-queue-count")).toHaveTextContent("0 z 8");
    expect(screen.queryByTestId("skusac-queue-waiting-count")).not.toBeInTheDocument();
    fireEvent.click(opener());
    expect(screen.getByRole("dialog")).toHaveTextContent("Žiadny beh Testera UAT nebeží ani nečaká.");
    unmount();

    api.getSkusacQueue.mockRejectedValue(new ApiError(403, "Na toto nemáš oprávnenie."));
    render(<SkusacQueueBar />);
    await waitFor(() => expect(api.getSkusacQueue).toHaveBeenCalledTimes(2));
    expect(screen.queryByTestId("skusac-queue")).not.toBeInTheDocument();
  });

  it("the small icon opens the runs going and waiting, each waiting run with why, another project unnamed", async () => {
    api.getSkusacQueue.mockResolvedValue(queue());
    render(<SkusacQueueBar />);

    fireEvent.click(await screen.findByRole("button", { name: "Zoznam behov Testera UAT" }));

    const dialog = screen.getByRole("dialog", { name: "Behy Testera UAT" });
    const goingRows = within(dialog).getAllByTestId("skusac-queue-going");
    expect(goingRows[0]).toHaveTextContent("NEX Inbox 2.5.1 — MÁGERSTAV s.r.o.");
    expect(goingRows[0]).toHaveTextContent(/spustil Zoltán Rausch · od 30\.12\.2026 \d\d:\d\d · karta 11 z 19/);
    expect(goingRows[1]).toHaveTextContent(/^beh iného projektu$/);
    expect(goingRows[2]).toHaveTextContent("pripravuje sa");
    const waitingRows = within(dialog).getAllByTestId("skusac-queue-waiting");
    expect(waitingRows.map((row) => row.textContent)).toEqual([
      "1. NEX HelpDesk 1.0.0 — ICC s.r.o.čaká na MÁGERSTAV s.r.o. — beží NEX Inbox 2.5.1",
      "2. beh iného projektu",
      "3. NEX Legal Watch 1.0.0 — ICC s.r.o.čaká na voľné miesto (3 z 8)",
    ]);
    expect(within(dialog).queryByRole("button", { name: /Posunúť/ })).not.toBeInTheDocument();
    expect(dialog).toHaveTextContent("Poradie čakajúcich mení admin.");
  });

  it("only the admin moves a waiting run, and the list shows the order the server stored", async () => {
    const before = queue({
      can_reorder: true,
      waiting: [
        waiting("w-1", 1, "NEX HelpDesk", "čaká na voľné miesto (3 z 8)"),
        waiting("w-2", 2, "NEX Chat Desk", "čaká na voľné miesto (3 z 8)"),
        waiting("w-3", 3, "NEX Legal Watch", "čaká na voľné miesto (3 z 8)"),
      ],
    });
    const after = queue({
      can_reorder: true,
      waiting: [
        waiting("w-1", 1, "NEX HelpDesk", "čaká na voľné miesto (3 z 8)"),
        waiting("w-3", 2, "NEX Legal Watch", "čaká na voľné miesto (3 z 8)"),
        waiting("w-2", 3, "NEX Chat Desk", "čaká na voľné miesto (3 z 8)"),
      ],
    });
    api.getSkusacQueue.mockResolvedValue(before);
    api.reorderSkusacQueue.mockResolvedValue(after);
    render(<SkusacQueueBar />);
    fireEvent.click(await screen.findByRole("button", { name: "Zoznam behov Testera UAT" }));

    expect(screen.getByRole("button", { name: "Posunúť vyššie: NEX HelpDesk 1.0.0 — ICC s.r.o." })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Posunúť nižšie: NEX Legal Watch 1.0.0 — ICC s.r.o." })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Posunúť vyššie: NEX Legal Watch 1.0.0 — ICC s.r.o." }));

    expect(api.reorderSkusacQueue).toHaveBeenCalledWith(["w-1", "w-3", "w-2"]);
    await waitFor(() =>
      expect(screen.getAllByTestId("skusac-queue-waiting")[1]).toHaveTextContent("2. NEX Legal Watch"),
    );
    expect(screen.getByRole("dialog")).not.toHaveTextContent("Poradie čakajúcich mení admin.");
  });

  it("a refused move says why and reads the list again", async () => {
    api.getSkusacQueue.mockResolvedValue(
      queue({
        can_reorder: true,
        waiting: [
          waiting("w-1", 1, "NEX HelpDesk", "čaká na voľné miesto (3 z 8)"),
          waiting("w-2", 2, "NEX Chat Desk", "čaká na voľné miesto (3 z 8)"),
        ],
      }),
    );
    const changed = "Rad sa medzitým zmenil — poradie ostalo, aké bolo. Pozri zoznam znova a posuň beh ešte raz.";
    api.reorderSkusacQueue.mockRejectedValue(new ApiError(409, changed));
    render(<SkusacQueueBar />);
    fireEvent.click(await screen.findByRole("button", { name: "Zoznam behov Testera UAT" }));

    fireEvent.click(screen.getByRole("button", { name: "Posunúť nižšie: NEX HelpDesk 1.0.0 — ICC s.r.o." }));

    expect(await screen.findByTestId("skusac-queue-note")).toHaveTextContent(changed);
    expect(api.getSkusacQueue).toHaveBeenCalledTimes(2);
  });
});

function queued(over: Partial<SkusacRun>): SkusacRun {
  return asTheServerAnswers({
    id: "run-1",
    customer_id: "tibi",
    version_number: "0.2.0",
    status: "queued",
    cards: ["Dátum v hľadaní", "Export"],
    current: null,
    started_by: "Manažér",
    error: null,
    created_at: "2026-12-30T12:31:00Z",
    started_at: null,
    finished_at: null,
    runs_at_once: 8,
    steps: [],
    results: [],
    come_backs: [],
    ...over,
  });
}

describe("the UAT page says the place of a waiting run (DEV-1112)", () => {
  it("names its place in the queue and why it waits, instead of a refusal", () => {
    expect(
      runSummary(queued({ queue_place: 3, waits_for: "čaká na MÁGERSTAV s.r.o. — beží NEX Inbox 2.5.1" })),
    ).toBe("V rade — 3. — čaká na MÁGERSTAV s.r.o. — beží NEX Inbox 2.5.1.");
  });

  it("a run the queue let in prepares its cards", () => {
    expect(runSummary(queued({ queue_place: null, waits_for: null }))).toBe("Spúšťa sa — 2 karty na skúšku.");
  });
});
