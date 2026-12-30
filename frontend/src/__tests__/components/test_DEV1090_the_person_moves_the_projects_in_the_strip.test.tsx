/**
 * DEV-1090 — the person moves a project's tab in the strip: by dragging it onto another tab (a bar shows where it falls)
 * or by Ctrl+Shift+arrow on the tab picked by Tab; the strip shows the new order at once and the cockpit keeps it for the
 * account. A click opens the project, a drag does not.
 *
 * 30.12.2026 the Director: „Na hornej lište, kde sú záložky rozpracovaných projektov, chcel by som aby bolo možné
 * drag-and-drp spôsobom presúvať projekty.“
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, createEvent, fireEvent, render as rtlRender, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import type { ReactElement } from "react";
import "@testing-library/jest-dom/vitest";

const { getStanding, setStripOrder, listJourneys, openVersion } = vi.hoisted(() => ({
  getStanding: vi.fn(),
  setStripOrder: vi.fn(),
  listJourneys: vi.fn(),
  openVersion: vi.fn(),
}));
vi.mock("@/services/api/standing", () => ({ getStandingApi: getStanding, setStripOrderApi: setStripOrder }));
vi.mock("@/services/api/journeys", () => ({ listJourneysApi: listJourneys }));
vi.mock("@/hooks/useOpenVersionCockpit", () => ({ useOpenVersionCockpit: () => openVersion }));

import OpenVersionsStrip from "@/components/layout/OpenVersionsStrip";
import { MOVE_HINT } from "@/lib/stripOrder";
import { useActiveContextStore } from "@/store/activeContextStore";

function render(ui: ReactElement) {
  return rtlRender(<MemoryRouter>{ui}</MemoryRouter>);
}

function build(projectId: string, name: string, versionId: string) {
  return {
    project_id: projectId,
    project_name: name,
    project_slug: name.toLowerCase().replace(/ /g, "-"),
    version_id: versionId,
    version_number: "1.0.0",
    step: "build",
    build: { version_id: versionId, version_number: "1.0.0", stage: "vizual", status: "agent_working", tasks_done: 0, tasks_total: 0, fast_fix: false },
    customers_on_uat: 0,
    customers_accepted: 0,
  };
}

const FINANCE = build("p1", "NEX Finance", "v1");
const INBOX = build("p2", "NEX Inbox", "v2");
const SHOP = build("p3", "Shopping Assistant", "v3");

const strip = () => screen.getByRole("navigation", { name: "Rozpracované verzie" });
const order = () =>
  within(strip())
    .getAllByRole("button")
    .map((b) => ["NEX Finance", "NEX Inbox", "Shopping Assistant"].find((name) => b.textContent?.includes(name)));
const tab = (name: string) => screen.getByRole("button", { name: new RegExp(name) });
const carrying = () => ({ dataTransfer: { setData: vi.fn(), effectAllowed: "", dropEffect: "" } });

/** The pointer over the left (before) or right half (after) of *onto* — jsdom's boxes are 0 px wide at 0, and it has
 * no DragEvent, so the pointer's place is put on the event by hand. */
function over(onto: HTMLElement, where: "before" | "after") {
  const event = createEvent.dragOver(onto, carrying());
  Object.defineProperty(event, "clientX", { value: where === "after" ? 1 : 0 });
  fireEvent(onto, event);
}

/** Drag *from* onto the left (before) or right half (after) of *onto*. */
function drag(from: HTMLElement, onto: HTMLElement, where: "before" | "after", drop = true) {
  fireEvent.dragStart(from, carrying());
  over(onto, where);
  if (!drop) return;
  fireEvent.drop(onto, carrying());
  fireEvent.dragEnd(from, carrying());
}

/** Browsers drop the focus of an element the page moves (jsdom keeps it) — the test's page does as browsers do. */
function browsersDropTheFocusOfAMovedElement() {
  const insertBefore = Node.prototype.insertBefore;
  const appendChild = Node.prototype.appendChild;
  const dropFocus = (node: Node) => {
    if (node.isConnected && node instanceof HTMLElement && node.contains(document.activeElement)) node.blur();
  };
  return [
    vi.spyOn(Node.prototype, "insertBefore").mockImplementation(function <T extends Node>(this: Node, node: T, child: Node | null) {
      dropFocus(node);
      return insertBefore.call(this, node, child) as T;
    }),
    vi.spyOn(Node.prototype, "appendChild").mockImplementation(function <T extends Node>(this: Node, node: T) {
      dropFocus(node);
      return appendChild.call(this, node) as T;
    }),
  ];
}

beforeEach(() => {
  getStanding.mockReset();
  getStanding.mockImplementation(() => Promise.resolve({ projects: [], strip: [FINANCE, INBOX, SHOP] }));
  setStripOrder.mockReset();
  setStripOrder.mockImplementation((ids: string[]) =>
    Promise.resolve(ids.map((id) => [FINANCE, INBOX, SHOP].find((t) => t.project_id === id))),
  );
  listJourneys.mockReset();
  listJourneys.mockResolvedValue([]);
  openVersion.mockReset();
  useActiveContextStore.setState({ selectedProject: null, selectedVersion: null });
  Element.prototype.scrollIntoView = vi.fn();
});

describe("the person moves the projects in the strip (DEV-1090)", () => {
  it("a tab dragged onto the right half of another falls after it — shown at once and kept for the account", async () => {
    render(<OpenVersionsStrip />);
    await screen.findByRole("button", { name: /Shopping Assistant/ });

    drag(tab("NEX Finance"), tab("Shopping Assistant"), "after");

    expect(order()).toEqual(["NEX Inbox", "Shopping Assistant", "NEX Finance"]);
    expect(setStripOrder).toHaveBeenCalledExactlyOnceWith(["p2", "p3", "p1"]);
  });

  it("onto the left half it falls before it", async () => {
    render(<OpenVersionsStrip />);
    await screen.findByRole("button", { name: /Shopping Assistant/ });

    drag(tab("Shopping Assistant"), tab("NEX Inbox"), "before");

    expect(order()).toEqual(["NEX Finance", "Shopping Assistant", "NEX Inbox"]);
    expect(setStripOrder).toHaveBeenCalledExactlyOnceWith(["p1", "p3", "p2"]);
  });

  it("while dragging a bar shows where the tab falls and the dragged tab fades; after the drop neither", async () => {
    render(<OpenVersionsStrip />);
    await screen.findByRole("button", { name: /Shopping Assistant/ });

    drag(tab("NEX Finance"), tab("Shopping Assistant"), "after", false);
    expect(tab("Shopping Assistant").className).toContain("shadow-[6px_0_0_-1px_var(--color-accent-primary)]");
    expect(tab("NEX Finance").className).toContain("opacity-50");
    over(tab("Shopping Assistant"), "before");
    expect(tab("Shopping Assistant").className).toContain("shadow-[-6px_0_0_-1px_var(--color-accent-primary)]");
    expect(tab("NEX Inbox").className).not.toContain("shadow-[");

    fireEvent.drop(tab("Shopping Assistant"), carrying());
    fireEvent.dragEnd(tab("NEX Finance"), carrying());
    for (const name of ["NEX Finance", "NEX Inbox", "Shopping Assistant"]) {
      expect(tab(name).className).not.toContain("shadow-[");
      expect(tab(name).className).not.toContain("opacity-50");
    }
  });

  it("a tab dropped on itself moves nothing and keeps nothing", async () => {
    render(<OpenVersionsStrip />);
    await screen.findByRole("button", { name: /Shopping Assistant/ });

    fireEvent.dragStart(tab("NEX Inbox"), carrying());
    over(tab("NEX Inbox"), "after");
    fireEvent.drop(tab("NEX Inbox"), carrying());

    expect(order()).toEqual(["NEX Finance", "NEX Inbox", "Shopping Assistant"]);
    expect(setStripOrder).not.toHaveBeenCalled();
  });

  it("a drag does not open the project; a click does", async () => {
    render(<OpenVersionsStrip />);
    await screen.findByRole("button", { name: /Shopping Assistant/ });

    drag(tab("NEX Finance"), tab("Shopping Assistant"), "after");
    fireEvent.click(tab("NEX Finance"));
    expect(openVersion).not.toHaveBeenCalled();

    await act(() => new Promise((resolve) => window.setTimeout(resolve, 5)));
    fireEvent.click(tab("NEX Finance"));
    expect(openVersion).toHaveBeenCalledExactlyOnceWith("v1", { slug: "nex-finance", name: "NEX Finance" });
  });

  it("Ctrl+Shift+arrow moves the tab in focus one place, keeps the focus and says where it stands", async () => {
    render(<OpenVersionsStrip />);
    await screen.findByRole("button", { name: /Shopping Assistant/ });
    const spies = browsersDropTheFocusOfAMovedElement();
    tab("NEX Inbox").focus();

    fireEvent.keyDown(tab("NEX Inbox"), { key: "ArrowLeft", ctrlKey: true, shiftKey: true });

    expect(order()).toEqual(["NEX Inbox", "NEX Finance", "Shopping Assistant"]);
    expect(setStripOrder).toHaveBeenCalledExactlyOnceWith(["p2", "p1", "p3"]);
    await waitFor(() => expect(document.activeElement).toBe(tab("NEX Inbox")));
    expect(screen.getByText("NEX Inbox je teraz na 1. mieste z 3.")).toHaveAttribute("aria-live", "polite");

    // Moved right, the tab's own element is the one the page moves — the browser drops its focus, the strip gives it back.
    tab("NEX Finance").focus();
    fireEvent.keyDown(tab("NEX Finance"), { key: "ArrowRight", ctrlKey: true, shiftKey: true });
    expect(order()).toEqual(["NEX Inbox", "Shopping Assistant", "NEX Finance"]);
    await waitFor(() => expect(document.activeElement).toBe(tab("NEX Finance")));
    spies.forEach((spy) => spy.mockRestore());
  });

  it("an arrow alone, or at the strip's edge, moves nothing", async () => {
    render(<OpenVersionsStrip />);
    await screen.findByRole("button", { name: /Shopping Assistant/ });

    fireEvent.keyDown(tab("NEX Inbox"), { key: "ArrowLeft" });
    fireEvent.keyDown(tab("NEX Inbox"), { key: "ArrowLeft", ctrlKey: true });
    fireEvent.keyDown(tab("NEX Finance"), { key: "ArrowLeft", ctrlKey: true, shiftKey: true });
    fireEvent.keyDown(tab("Shopping Assistant"), { key: "ArrowRight", ctrlKey: true, shiftKey: true });

    expect(order()).toEqual(["NEX Finance", "NEX Inbox", "Shopping Assistant"]);
    expect(setStripOrder).not.toHaveBeenCalled();
  });

  it("an answer asked for before the move does not put the strip back", async () => {
    render(<OpenVersionsStrip />);
    await screen.findByRole("button", { name: /Shopping Assistant/ });
    let late: (value: unknown) => void = () => undefined;
    getStanding.mockImplementationOnce(() => new Promise((resolve) => (late = resolve)));
    await act(async () => {
      window.dispatchEvent(new Event("focus"));
    });

    drag(tab("NEX Finance"), tab("Shopping Assistant"), "after");
    await act(async () => late({ projects: [], strip: [FINANCE, INBOX, SHOP] }));

    expect(order()).toEqual(["NEX Inbox", "Shopping Assistant", "NEX Finance"]);
  });

  it("a move that could not be kept says so and the strip shows the kept order again", async () => {
    setStripOrder.mockRejectedValue(new Error("500"));
    render(<OpenVersionsStrip />);
    await screen.findByRole("button", { name: /Shopping Assistant/ });

    drag(tab("NEX Finance"), tab("Shopping Assistant"), "after");

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Poradie projektov sa nepodarilo uložiť — pás ukazuje uložené poradie.",
    );
    await waitFor(() => expect(order()).toEqual(["NEX Finance", "NEX Inbox", "Shopping Assistant"]));
  });

  it("every project's tab can be moved and tells a screen reader how", async () => {
    render(<OpenVersionsStrip />);
    await screen.findByRole("button", { name: /Shopping Assistant/ });

    for (const name of ["NEX Finance", "NEX Inbox", "Shopping Assistant"]) {
      expect(tab(name)).toHaveAttribute("draggable", "true");
      expect(tab(name)).toHaveAccessibleDescription(MOVE_HINT);
    }
  });
});
