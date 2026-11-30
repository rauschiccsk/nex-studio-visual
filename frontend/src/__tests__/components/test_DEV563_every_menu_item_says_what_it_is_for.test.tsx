/**
 * DEV-563 — every entry of the left menu says on hover its name and what the page it opens is for: the very sentence
 * the top bar shows on that page (DEV-562), read from one place.
 *
 * Director 30.11.2026: „Chcem, aby z prvého pohľadu bola jasná na čo vlastne môže slúžiť daná funkcia.“ On the place:
 * the menu on hover and the top bar — „Súhlasím“.
 *
 * The guard takes the entries from the menu itself: every button that opens a page must say so — a new entry without
 * its sentence, or with the sentence of another page, turns this red.
 */

import { describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

const navigate = vi.hoisted(() => vi.fn());

vi.mock("react-router-dom", async (importOriginal) => ({
  ...(await importOriginal<object>()),
  useNavigate: () => navigate,
}));
vi.mock("@/store/authStore", () => ({
  useAuthStore: (sel: (s: unknown) => unknown) => sel({ user: { username: "ri", role: "ri" }, logout: vi.fn() }),
}));
vi.mock("@/store/activeContextStore", () => ({
  useActiveContextStore: (sel: (s: unknown) => unknown) =>
    sel({
      selectedProject: { slug: "nex-inbox", name: "NEX Inbox" },
      selectedVersion: null,
      setSelectedProject: vi.fn(),
    }),
}));

import Sidebar from "@/components/layout/Sidebar";
import { purposeFor } from "@/lib/pagePurpose";

function menu(): HTMLElement[] {
  render(
    <MemoryRouter initialEntries={["/"]}>
      <Sidebar />
    </MemoryRouter>,
  );
  return screen.getAllByRole("button");
}

interface Entry {
  label: string;
  title: string | null;
  opens: string;
}

/** Every button of the menu that opens a page — each clicked in a fresh menu, so a toggle cannot change the next. */
function entries(): Entry[] {
  const count = menu().length;
  cleanup();
  const found: Entry[] = [];
  for (let i = 0; i < count; i += 1) {
    navigate.mockReset();
    const button = menu().at(i);
    if (!button) throw new Error(`the menu lost its entry ${i}`);
    const label = button.querySelector("span.truncate")?.textContent ?? "";
    const title = button.getAttribute("title");
    fireEvent.click(button);
    const opens = navigate.mock.calls[0]?.[0];
    cleanup();
    // Signing out leads to the login page, which is no function of the cockpit.
    if (typeof opens === "string" && opens !== "/login") found.push({ label, title, opens });
  }
  return found;
}

describe("DEV-563 — every entry of the left menu says what it is for", () => {
  const all = entries();

  it("the menu gives this guard its entries", () => {
    expect(all.length).toBeGreaterThan(20);
    expect(all.map((e) => e.label)).toEqual(
      expect.arrayContaining(["Sprievodca", "Projektant", "Projekty", "Verzie", "Riadiace centrum", "Nastavenia"]),
    );
  });

  it.each(all.map((e) => [e.label, e] as const))("%s says its name and the sentence of the page it opens", (_l, e) => {
    const sentence = purposeFor(e.opens);
    expect(sentence, `${e.opens} has no sentence`).not.toBeNull();
    expect(e.title).toBe(`${e.label} — ${sentence}`);
  });
});
