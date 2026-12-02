/**
 * DEV-607 — NEX Studio Visual has no page of its own that shows the store of secrets („Prístupy“). The customers'
 * secrets are entered in the customer's row and only the Administrator reveals them there (DEV-437).
 *
 * 02.12.2026 the Director: „…ja vôbec nepoužívam, načo tam je, načo používať, a vôbec či potrebujeme, ja evidujem
 * všetky prístupové údaje v Bitwarden.“ Nobody had founded an entry on the page; all its 11 entries were customers'
 * secrets, readable as text, changeable and deletable there by every one of the 8 active accounts (all of role ri).
 * On the fix: „Súhlasím“.
 */

import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import "@testing-library/jest-dom/vitest";

const navigate = vi.hoisted(() => vi.fn());

vi.mock("react-router-dom", async (importOriginal) => ({
  ...(await importOriginal<object>()),
  useNavigate: () => navigate,
}));
vi.mock("@/store/authStore", () => ({
  useAuthStore: (sel: (s: unknown) => unknown) => sel({ user: { username: "zoltan", role: "ri" }, logout: vi.fn() }),
}));
vi.mock("@/store/activeContextStore", () => ({
  useActiveContextStore: (sel: (s: unknown) => unknown) =>
    sel({ selectedProject: { slug: "nex-inbox", name: "NEX Inbox" }, selectedVersion: null, setSelectedProject: vi.fn() }),
}));

import Sidebar from "@/components/layout/Sidebar";

describe("the store of secrets has no page", () => {
  it("the menu of an account of role ri has no „Prístupy“", () => {
    render(
      <MemoryRouter initialEntries={["/"]}>
        <Sidebar />
      </MemoryRouter>,
    );

    expect(screen.getByRole("button", { name: /Zákazníci/ })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Prístupy/ })).toBeNull();
  });

  it("no page and no API module of the frontend reads the store", () => {
    const sources = import.meta.glob(["/src/pages/**/*.tsx", "/src/services/api/*.ts", "/src/App.tsx"], {
      query: "?raw",
      import: "default",
      eager: true,
    }) as Record<string, string>;

    expect(Object.keys(sources).length).toBeGreaterThan(20);
    const reading = Object.entries(sources)
      .filter(([path, source]) => !path.endsWith("pipeline.generated.ts") && /\/credentials\b/.test(source))
      .map(([path]) => path);
    expect(reading).toEqual([]);
  });
});
