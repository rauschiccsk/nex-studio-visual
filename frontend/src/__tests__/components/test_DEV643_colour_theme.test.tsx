/**
 * DEV-643 — the cockpit offers a colour theme on top of light and dark: beside the light/dark switch in the top bar and
 * in Nastavenia → Moje konto, the same choice, kept with the person's layout. Text is coloured by what it is; in the
 * theme „Základná“ (since DEV-656 „Šedé“) every such place keeps the colour it had.
 *
 * The Director, 06.12.2026: „chcel by som mať aj v kokpite ale aj v našich aplikáciach toršku živšie farby … nechcem
 * zahodiť túto farebnú kombináciu čo máme, len by som chcel pridať ako ďaľšie nastavenie (theme)“, „aby "tmavé" a
 * "svetlé" zostali tak ako sú“ and „aby okrem v Nastaveniach bolo možné vybrať theme aj vedľa režimu hore - miesto tam
 * je“. On the ticket: „Súhlasím“.
 */

import { readdirSync, readFileSync, statSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, render, renderHook, screen, waitFor, within } from "@testing-library/react";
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

beforeEach(() => {
  vi.mocked(saveUserLayout)
    .mockReset()
    .mockImplementation(async (changes) => layout({ ...useUserLayoutStore.getState().layout, ...changes }));
  useUserLayoutStore.setState({ layout: layout() });
  delete document.documentElement.dataset.theme;
});

describe("the colour theme beside the light/dark switch", () => {
  it("⚠️ the top bar offers it beside the mode switch and keeps the choice with the person's layout", async () => {
    render(
      <MemoryRouter initialEntries={["/"]}>
        <Topbar />
      </MemoryRouter>,
    );
    const picker = screen.getByRole("combobox", { name: "Téma" });
    expect(picker).toHaveValue("sede");
    // Beside the switch; on a phone the top bar keeps its room for the name of the page (Moje konto has the choice).
    expect(picker.parentElement?.nextElementSibling).toBe(screen.getByRole("button", { name: "Prepnúť na svetlý režim" }));
    expect(picker.parentElement?.className).toBe("hidden sm:inline-flex");

    fireEvent.change(picker, { target: { value: "tlmene" } });

    await waitFor(() => expect(saveUserLayout).toHaveBeenCalledWith({ theme: "tlmene" }));
    await waitFor(() => expect(useUserLayoutStore.getState().layout?.theme).toBe("tlmene"));
  });

  it("the person's theme goes on the page; none chosen is „Šedé“", () => {
    renderHook(() => usePersonTheme());
    expect(document.documentElement.dataset.theme).toBe("sede");

    useUserLayoutStore.setState({ layout: layout({ theme: "tlmene" }) });
    renderHook(() => usePersonTheme());

    expect(document.documentElement.dataset.theme).toBe("tlmene");
  });

  it("the frame of every page puts the theme on the page", () => {
    const frame = readFileSync(resolve(SRC, "components/layout/AppLayout.tsx"), "utf8");
    expect(frame).toMatch(/\n\s+usePersonTheme\(\);\n/);
  });
});

describe("Nastavenia → Moje konto", () => {
  it("offers the same choice and keeps it with the layout", async () => {
    vi.doMock("@/services/api/auth", () => ({
      updateMyProfileApi: vi.fn(),
      telegramTestApi: vi.fn(),
      getAccentColorsApi: vi.fn().mockResolvedValue([]),
    }));
    const { default: SettingsPage } = await import("@/pages/SettingsPage");
    useUserLayoutStore.setState({ layout: layout({ theme: "tlmene" }) });
    render(<SettingsPage />);
    fireEvent.click(screen.getByRole("tab", { name: "Moje konto" }));

    const card = (await screen.findByRole("heading", { name: "Téma" })).parentElement as HTMLElement;
    const picker = within(card).getByRole("combobox", { name: "Téma" });
    expect(picker).toHaveValue("tlmene");
    fireEvent.change(picker, { target: { value: "sede" } });

    await waitFor(() => expect(saveUserLayout).toHaveBeenCalledWith({ theme: "sede" }));
  });
});

// ── „Šedé“ (until DEV-656 „Základná“) stays as it was ─────────────────────────────────────────────────────────────────────────────────────

const SRC = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const ROLES = ["name", "version", "time", "code", "number", "heading", "link"];

function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return name === "__tests__" ? [] : sources(path);
    return /\.(tsx?|css)$/.test(name) ? [path] : [];
  });
}

describe("text coloured by what it is", () => {
  it("⚠️ every role in the cockpit falls back to the colour its place had — „Šedé“ defines no role", () => {
    const uses = sources(SRC).flatMap((file) =>
      [...readFileSync(file, "utf8").matchAll(/var\(--color-role-([a-z]+)([,)])/g)].map((m) => ({ file, role: m[1], next: m[2] })),
    );

    expect(uses.length).toBeGreaterThan(150);
    expect(uses.filter((u) => u.next !== ",").map((u) => u.file)).toEqual([]);
    expect([...new Set(uses.map((u) => u.role))].sort()).toEqual(
      expect.arrayContaining(["code", "heading", "name", "number", "time", "version"]),
    );
    expect(uses.filter((u) => !ROLES.includes(u.role!))).toEqual([]);
  });

  it("the places of the deploy pages carry their roles", () => {
    const page = readFileSync(resolve(SRC, "components/deploy/DeployMatrixPage.tsx"), "utf8");
    for (const place of [
      "text-[var(--color-role-name,var(--color-text-primary))] md:min-w-[10rem]\">{row.customer_name}",
      "text-[var(--color-role-code,var(--color-text-muted))]\">{row.customer_slug}",
      "nasadené <span className=\"text-[var(--color-role-time,currentColor)]\">{fmtDeployTime(lastDeployAt)}</span>",
    ]) {
      expect(page).toContain(place);
    }
  });
});
