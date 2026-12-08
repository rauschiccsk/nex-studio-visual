/**
 * DEV-656 and DEV-657 — the cockpit's colour themes are „Šedé“, „Tlmené“ and „Ostré“: „Základná“ and „Živá“ renamed, a
 * person who chose one keeps its colours, and „Ostré“ is offered beside the light/dark switch like the others.
 *
 * The Director, 07.12.2026, beside the cockpit in „Živá“ and Claude Code: „Je tam výrazný rozdiel, čo sa týka ostrosti
 * farieb. Chcem však ponechať toto farebné nastavenie pod názvom "Pastel" (alebo niečo podobné). Následne vytvoreme
 * ostrejšie farby ako je to v Claude toto nazveme "Ostré", a to čo je teraz "Základné" premenujeme na "Šedé"“; then:
 * „názvy budú: "Šedé", "Tlmené", "Ostré"“.
 */

import { describe, it, expect, vi, beforeEach } from "vitest";
import { cleanup, fireEvent, render, renderHook, screen, waitFor, within } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";
import { MemoryRouter } from "react-router-dom";

vi.mock("@/hooks/useTheme", () => ({ useTheme: () => ({ isDark: true, toggleDark: vi.fn() }) }));
vi.mock("@/services/api/userLayout", () => ({ getUserLayout: vi.fn(), saveUserLayout: vi.fn() }));
vi.mock("@/store/authStore", () => ({
  useAuthStore: (sel: (s: unknown) => unknown) =>
    sel({ user: { id: "u1", username: "maria", role: "ri" }, login: vi.fn(), fetchMe: vi.fn() }),
}));

import Topbar from "@/components/layout/Topbar";
import { usePersonTheme } from "@/hooks/usePersonTheme";
import { saveUserLayout } from "@/services/api/userLayout";
import { useUserLayoutStore } from "@/store/userLayoutStore";

const layout = (over: object = {}) => ({
  sidebar_width: null,
  sidebar_collapsed: false,
  plan_width: null,
  theme: null,
  limits: { sidebar_width: { min: 180, max: 360, default: 224 }, plan_width: { min: 280, max: 640, default: 320 } },
  ...over,
});

function topbar() {
  render(
    <MemoryRouter initialEntries={["/"]}>
      <Topbar />
    </MemoryRouter>,
  );
  return screen.getByRole("combobox", { name: "Téma" });
}

beforeEach(() => {
  vi.mocked(saveUserLayout)
    .mockReset()
    .mockImplementation(async (changes) => layout({ ...useUserLayoutStore.getState().layout, ...changes }));
  useUserLayoutStore.setState({ layout: layout() });
  delete document.documentElement.dataset.theme;
});

describe("the colour themes", () => {
  // DEV-686 — the Director, 08.12.2026: „Nastavenie Tlmené je zle čitateľné, prosím vyhodiť nevidím v tom zmysel. Zostane
  // Šedé a Ostré“ (nex-shared 0.51.0).
  it("⚠️ are „Šedé“ and „Ostré“, in that order, „Šedé“ for whoever chose none", () => {
    const picker = topbar();

    expect(within(picker).getAllByRole("option").map((o) => [o.getAttribute("value"), o.textContent])).toEqual([
      ["sede", "Šedé"],
      ["ostre", "Ostré"],
    ]);
    expect(picker).toHaveValue("sede");
  });

  it("⚠️ a person who chose „Tlmené“ — or „Živá“ before the rename — has „Šedé“ now that it is gone", () => {
    for (const word of ["tlmene", "ziva"]) {
      useUserLayoutStore.setState({ layout: layout({ theme: word }) });

      expect(topbar()).toHaveValue("sede");
      renderHook(() => usePersonTheme());
      expect(document.documentElement.dataset.theme).toBe("sede");
      cleanup();
    }
  });

  it("a person who chose „Základná“ keeps it — as „Šedé“", () => {
    useUserLayoutStore.setState({ layout: layout({ theme: "zakladna" }) });

    expect(topbar()).toHaveValue("sede");
    renderHook(() => usePersonTheme());
    expect(document.documentElement.dataset.theme).toBe("sede");
  });

  it("⚠️ „Ostré“ is chosen in the top bar, kept with the person's layout and put on the page", async () => {
    fireEvent.change(topbar(), { target: { value: "ostre" } });

    await waitFor(() => expect(saveUserLayout).toHaveBeenCalledWith({ theme: "ostre" }));
    await waitFor(() => expect(useUserLayoutStore.getState().layout?.theme).toBe("ostre"));
    renderHook(() => usePersonTheme());
    expect(document.documentElement.dataset.theme).toBe("ostre");
  });
});
