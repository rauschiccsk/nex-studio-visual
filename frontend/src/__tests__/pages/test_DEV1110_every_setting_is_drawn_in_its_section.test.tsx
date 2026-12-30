/**
 * DEV-1110 — Nastavenia → Systém draws every system setting in the section it names; none falls out of them.
 *
 * 30.12.2026, asked how many runs of Tester UAT may go at once: DEV-999 promised „Tester UAT — behy naraz“ in
 * Nastavenia, and no section of the page showed it. The page sorted settings into sections by a hand-kept list of key
 * prefixes — a key matching none was left out of every named section; 9 of the 33 were. Director on fixing the cause:
 * „Súhlasím“.
 *
 * The settings are the registry's own (`system-settings.generated.json`, written by
 * `backend/scripts/dump_system_settings.py` from `DEFAULT_SETTINGS`; `tests/test_DEV1110_every_setting_has_its_section.py`
 * fails when it goes stale). The real page is drawn from them, every tab opened, and each setting looked for in the tab
 * of the section it names — a setting registered tomorrow is checked without anyone adding it here. Miera autonómie
 * keeps its own control at the top of the tab.
 */
import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

import registered from "../fixtures/system-settings.generated.json";

vi.mock("@/services/api/systemSettings", () => ({
  listSystemSettingsApi: vi.fn(() => Promise.resolve(registered)),
  updateSystemSettingApi: vi.fn(),
}));
vi.mock("@/services/api/userAgentSettings", () => ({
  listAgentModelsApi: vi.fn().mockResolvedValue([]),
  listUserAgentSettingsApi: vi.fn().mockResolvedValue([]),
  upsertUserAgentSettingApi: vi.fn(),
}));
vi.mock("@/services/api/users", () => ({
  listUsersApi: vi.fn().mockResolvedValue([]),
  createUserApi: vi.fn(),
  updateUserApi: vi.fn(),
  deleteUserApi: vi.fn(),
  changePasswordApi: vi.fn(),
}));
vi.mock("@/services/api/auth", () => ({ updateMyProfileApi: vi.fn(), telegramTestApi: vi.fn() }));
vi.mock("@/services/api/userSessions", () => ({
  listUserSessionsApi: vi.fn().mockResolvedValue([]),
  deleteUserSessionApi: vi.fn(),
}));
vi.mock("@/store/authStore", () => ({
  useAuthStore: (sel: (s: unknown) => unknown) =>
    sel({ user: { id: "u1", username: "admin", role: "ri" }, login: vi.fn(), fetchMe: vi.fn() }),
}));

import SettingsPage from "@/pages/SettingsPage";

interface Row {
  key: string;
  label: string;
  category: { id: string; label: string; position: number } | null;
}

/** The setting with its own control — drawn above the tabs, never as a row. */
const DIAL = "miera_autonomie";
const ROWS = registered as Row[];

// The kit keeps the open section in the address (DEV-679) — each test starts on the page's own first one.
afterEach(() => window.history.replaceState(null, "", "/settings"));

/** Opens every tab of the sections and says which keys each one draws, by the tab's name. */
async function drawnBySection(): Promise<Record<string, string[]>> {
  render(<SettingsPage />);
  await waitFor(() => expect(screen.getAllByRole("tab").length).toBeGreaterThan(5));
  const sections = screen.getAllByRole("tab").filter((tab) => tab.hasAttribute("data-category"));
  const drawn: Record<string, string[]> = {};
  for (const tab of sections) {
    fireEvent.click(tab);
    const panel = screen.getByRole("tabpanel");
    const name = within(panel).getByRole("heading", { level: 3 }).textContent ?? "";
    drawn[name] = ROWS.filter((row) => within(panel).queryByText(row.key, { exact: true }) !== null).map((r) => r.key);
  }
  return drawn;
}

describe("every setting of the registry is drawn in its section (DEV-1110)", () => {
  it("each setting names a section, and the page draws it in that section's tab", async () => {
    const drawn = await drawnBySection();

    const misplaced = ROWS.filter((row) => row.key !== DIAL)
      .filter((row) => !row.category || !(drawn[row.category.label] ?? []).includes(row.key))
      .map((row) => `${row.key} → ${row.category?.label ?? "bez časti"}`);
    expect(misplaced).toEqual([]);
  });

  it("no section is left for settings nobody placed, and no setting is drawn twice", async () => {
    const drawn = await drawnBySection();

    expect(Object.keys(drawn)).not.toContain("Ostatné");
    const all = Object.values(drawn).flat();
    expect(all).toHaveLength(new Set(all).size);
    expect(all).not.toContain(DIAL);
  });

  it("the sections go in the registry's order", async () => {
    const drawn = await drawnBySection();

    const order = [...new Map(
      ROWS.filter((row) => row.key !== DIAL && row.category)
        .sort((a, b) => a.category!.position - b.category!.position)
        .map((row) => [row.category!.label, true]),
    ).keys()];
    expect(Object.keys(drawn)).toEqual(order);
  });

  it("Miera autonómie keeps its own control above the sections", async () => {
    render(<SettingsPage />);

    expect(await screen.findByRole("radiogroup", { name: "Miera autonómie" })).toBeInTheDocument();
  });
});
