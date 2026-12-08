/**
 * DEV-678, DEV-679 — Nastavenia → Systém: categories in tabs, the tab in the address, an unsaved edit marked on its
 * tab and its row (nex-shared v0.49.0, the component every app shares).
 *
 * 08.12.2026 Director: „Nastavenia v každej aplikácie sú neprehladné, monolitné, nepoužívajú žiadné farby…“ — „…aby boli
 * tie systémové parametre rozdelené do kariet.“ — „Súhlasím, implementuj DEV-678, DEV-679 a DEV-680.“
 */
import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";
import { SystemSettingsPanel } from "nex-shared";

const setting = (over: Record<string, unknown>) => ({
  key: "github_owner",
  value: "rauschiccsk",
  value_type: "string",
  label: "Vlastník repozitárov",
  description: null,
  unit: null,
  updated_at: null,
  updated_by: null,
  updated_by_username: null,
  is_default: true,
  ...over,
});

const SETTINGS = [
  setting({}),
  setting({ key: "port_block_size", value: "10", value_type: "int", label: "Veľkosť bloku portov" }),
];
const CATEGORIES = [
  { id: "github", label: "GitHub", description: "", prefixes: ["github_"] },
  { id: "ports", label: "Rozsah portov", description: "", prefixes: ["port_"] },
];

function show() {
  return render(
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    <SystemSettingsPanel settings={SETTINGS as any} categories={CATEGORIES} canEdit onSave={vi.fn()} />,
  );
}

afterEach(() => window.history.replaceState(null, "", "/settings"));

describe("the tabs of the categories (DEV-679)", () => {
  it("opens the tab the address names", () => {
    window.history.replaceState(null, "", "/settings?kategoria=ports");
    show();

    expect(screen.getByRole("tab", { name: /Rozsah portov/ })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("tabpanel")).toHaveTextContent("Veľkosť bloku portov");
    expect(screen.queryByText("Vlastník repozitárov")).not.toBeInTheDocument();
  });

  it("a tab chosen is put into the address, so a link opens it", () => {
    window.history.replaceState(null, "", "/settings?tab=system");
    show();

    fireEvent.click(screen.getByRole("tab", { name: /Rozsah portov/ }));

    expect(new URLSearchParams(window.location.search).get("kategoria")).toBe("ports");
    expect(new URLSearchParams(window.location.search).get("tab")).toBe("system");
    expect(screen.getByRole("tabpanel")).toHaveTextContent("Veľkosť bloku portov");
  });
});

describe("the state of a setting (DEV-678)", () => {
  it("an edit not saved is marked on its row and on its tab", () => {
    show();

    fireEvent.change(screen.getByDisplayValue("rauschiccsk"), { target: { value: "icc" } });

    const row = screen.getByDisplayValue("icc").closest("[data-state]") as HTMLElement;
    expect(row).toHaveAttribute("data-state", "unsaved");
    expect(within(row).getByText("neuložené")).toBeInTheDocument();
    const tab = screen.getByRole("tab", { name: /GitHub/ });
    expect(tab.querySelector('[data-mark="unsaved"]')).not.toBeNull();
    expect(screen.getByRole("tab", { name: /Rozsah portov/ }).querySelector("[data-mark]")).toBeNull();
  });
});
