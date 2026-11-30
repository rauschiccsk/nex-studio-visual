/**
 * DEV-560, DEV-561 — Sprievodca in the left menu right above the Projektant (Nápady renamed), the Sprievodca asks
 * whether it is a new project or a change of an existing one, and the old address of Nápady still leads to its talk.
 *
 * Director 30.11.2026: „Chcem používať Sprievodcu, ale neviem ako … Premenujme nápady na "Projektant" … Pred
 * Projektantom by sme mohli pridať "Sprievodca". Ak kliknem na to má opýtať, či to bude nový projekt, alebo oprava
 * existujúceho projektu. Následne ponúkať projektanta.“
 */

import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";

const listProjects = vi.hoisted(() => vi.fn());

vi.mock("@/store/authStore", () => ({
  useAuthStore: (sel: (s: unknown) => unknown) => sel({ user: { username: "ri", role: "ri" }, logout: vi.fn() }),
}));
vi.mock("@/store/activeContextStore", () => ({
  useActiveContextStore: (sel: (s: unknown) => unknown) =>
    sel({ selectedProject: null, selectedVersion: null, setSelectedProject: vi.fn() }),
}));
vi.mock("@/services/api/projects", async (importOriginal) => ({
  ...(await importOriginal<object>()),
  listProjectsApi: listProjects,
}));
vi.mock("@/services/api/journeys", async (importOriginal) => ({
  ...(await importOriginal<object>()),
  startJourneyApi: vi.fn(),
}));

import Sidebar from "@/components/layout/Sidebar";
import GuidePage from "@/pages/GuidePage";
import ParamRedirect from "@/components/common/ParamRedirect";

const SRC = resolve(dirname(fileURLToPath(import.meta.url)), "../..");

function Where() {
  return <div data-testid="where">{useLocation().pathname}</div>;
}

beforeEach(() => {
  listProjects.mockReset();
});

describe("Sprievodca and Projektant in the menu (DEV-560, DEV-561)", () => {
  it("Sprievodca stands right above the Projektant, the Projektant right above Projekty, and it opens its page", () => {
    render(
      <MemoryRouter initialEntries={["/"]}>
        <Sidebar />
        <Routes>
          <Route path="*" element={<Where />} />
        </Routes>
      </MemoryRouter>,
    );

    const tabs = screen.getAllByRole("button").map((b) => b.textContent ?? "");
    const projects = tabs.findIndex((t) => t.includes("Projekty"));
    expect(tabs.slice(projects - 2, projects + 1)).toEqual([
      expect.stringContaining("Sprievodca"),
      expect.stringContaining("Projektant"),
      expect.stringContaining("Projekty"),
    ]);
    expect(tabs.some((t) => t.includes("Nápady"))).toBe(false);

    fireEvent.click(screen.getByRole("button", { name: /Sprievodca/ }));
    expect(screen.getByTestId("where")).toHaveTextContent(/^\/sprievodca$/);
  });
});

describe("the Sprievodca asks first (DEV-560)", () => {
  it("asks whether it is a new project or a change of an existing one and offers every project to change", async () => {
    listProjects.mockResolvedValue({ items: [{ id: "p1", name: "NEX DualBook", slug: "nex-dualbook" }], total: 1 });

    render(
      <MemoryRouter initialEntries={["/sprievodca"]}>
        <GuidePage />
      </MemoryRouter>,
    );

    expect(screen.getByRole("heading", { name: "Čo chceš urobiť?" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /Nový projekt/ })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /Úprava existujúceho projektu/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Začať nový projekt" })).toBeEnabled();
    expect(await screen.findByRole("option", { name: "NEX DualBook" })).toBeInTheDocument();
    expect(listProjects).toHaveBeenCalledTimes(1);
    expect(listProjects.mock.calls[0]).toEqual([]);
  });

  it("says why the projects are missing when they cannot be read", async () => {
    listProjects.mockRejectedValue(new Error("down"));

    render(
      <MemoryRouter initialEntries={["/sprievodca"]}>
        <GuidePage />
      </MemoryRouter>,
    );

    expect(await screen.findByText(/Projekty sa nepodarilo načítať/)).toBeInTheDocument();
  });
});

describe("the old address of Nápady (DEV-561)", () => {
  it("leads to the same conversation with the Projektant", () => {
    render(
      <MemoryRouter initialEntries={["/napady/i7"]}>
        <Routes>
          <Route path="napady/:ideaId" element={<ParamRedirect to="/projektant/:ideaId" />} />
          <Route path="*" element={<Where />} />
        </Routes>
      </MemoryRouter>,
    );

    expect(screen.getByTestId("where")).toHaveTextContent(/^\/projektant\/i7$/);
  });

  it("is routed so by the cockpit — the list and one conversation", () => {
    const app = readFileSync(resolve(SRC, "App.tsx"), "utf8");

    expect(app).toMatch(/<Route path="napady" element=\{<Navigate to="\/projektant" replace \/>\} \/>/);
    expect(app).toMatch(/<Route path="napady\/:ideaId" element=\{<ParamRedirect to="\/projektant\/:ideaId" \/>\} \/>/);
    expect(app).toMatch(/<Route path="projektant\/:ideaId" element=\{<IdeasPage \/>\} \/>/);
  });
});
