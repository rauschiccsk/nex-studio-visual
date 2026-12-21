/**
 * DEV-830 — the bar of the Claude subscription's limit in the top bar, before the account's name.
 *
 * The Director, 21.12.2026: „Chcem mať aj indikátor a tú bielu čiaru, ktorá ukazuje orientačne kedy mám rezervu a kedy
 * som po. Farby chcem mať takto: zelená, pokiaľ indikátor je pred hranicou, modrá ak prekročí hranicu, žltá po
 * prekročení 75 % a červená po 95 %. Chcel by som mať tlačidlo prekontroluj teraz, to je na prípad ak Dedovia pracujú
 * a kokpit stojí.“ The server decides the colour (thresholds in Nastavenia); the screen shows it, the white line where
 * the server says, and the check on a click.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";
import { MemoryRouter } from "react-router-dom";

const api = vi.hoisted(() => ({ getSubscriptionUsage: vi.fn(), checkSubscriptionUsage: vi.fn() }));
vi.mock("@/services/api/subscriptionUsage", () => api);
vi.mock("@/hooks/useTheme", () => ({ useTheme: () => ({ isDark: false, toggleDark: vi.fn() }) }));

import SubscriptionUsageBar from "@/components/layout/SubscriptionUsageBar";
import Topbar from "@/components/layout/Topbar";
import { useAuthStore } from "@/store/authStore";
import type { SubscriptionUsage, UsageWindow } from "@/services/api/subscriptionUsage";

function week(over: Partial<UsageWindow> = {}): UsageWindow {
  return {
    window: "seven_day",
    label: "Týždeň",
    utilization: 0.24,
    percent: 24,
    resets_at: "2026-12-25T18:00:00Z",
    status: "allowed",
    measured_at: "2026-12-21T12:04:56Z",
    elapsed: 0.43,
    outdated: false,
    tone: "green",
    ...over,
  };
}

function usage(windows: UsageWindow[], over: Partial<SubscriptionUsage> = {}): SubscriptionUsage {
  return { windows, yellow_percent: 75, red_percent: 95, check_interval_seconds: 60, ...over };
}

async function shown() {
  render(<SubscriptionUsageBar />);
  return screen.findByTestId("subscription-usage");
}

beforeEach(() => {
  api.getSubscriptionUsage.mockResolvedValue(usage([week()]));
});
afterEach(() => {
  vi.clearAllMocks();
});

describe("the bar of the subscription's limit", () => {
  it("shows the week's percent, fills the bar so far and puts the white line where the week has gone by", async () => {
    const bar = await shown();
    expect(within(bar).getByText("Týždeň")).toBeInTheDocument();
    expect(within(bar).getByTestId("usage-percent")).toHaveTextContent("24 %");
    expect(within(bar).getByTestId("usage-fill")).toHaveStyle({ width: "24%" });
    expect(within(bar).getByTestId("usage-pace")).toHaveStyle({ left: "43%" });
  });

  it.each([
    ["green", "var(--color-status-success)"],
    ["blue", "var(--color-status-info)"],
    ["yellow", "var(--color-status-warning)"],
    ["red", "var(--color-status-error)"],
    ["grey", "var(--color-text-muted)"],
  ] as const)("the colour the server says (%s) is the bar's colour", async (tone, colour) => {
    api.getSubscriptionUsage.mockResolvedValue(usage([week({ tone })]));
    const bar = await shown();
    expect(within(bar).getByTestId("usage-fill").style.backgroundColor).toBe(colour);
    expect(within(bar).getByTestId("usage-percent").style.color).toBe(colour);
  });

  it("a window without a known length has no white line", async () => {
    api.getSubscriptionUsage.mockResolvedValue(usage([week({ elapsed: null })]));
    const bar = await shown();
    expect(within(bar).queryByTestId("usage-pace")).not.toBeInTheDocument();
  });

  it("a second window, when Claude Code sends one again, gets a bar of its own", async () => {
    const fiveHours = week({ window: "five_hour", label: "5 hodín", percent: 60, utilization: 0.6, tone: "blue" });
    api.getSubscriptionUsage.mockResolvedValue(usage([week(), fiveHours]));
    const bar = await shown();
    expect(within(bar).getByTestId("usage-seven_day")).toHaveTextContent("Týždeň24 %");
    expect(within(bar).getByTestId("usage-five_hour")).toHaveTextContent("5 hodín60 %");
  });

  it("a click opens the details: when it starts again, the white line, what the colour means, when it was measured", async () => {
    api.getSubscriptionUsage.mockResolvedValue(usage([week({ tone: "blue", utilization: 0.5, percent: 50 })]));
    fireEvent.click(await shown());
    const panel = screen.getByTestId("subscription-usage-panel");
    const details = within(panel).getByTestId("usage-details-seven_day");
    expect(details).toHaveTextContent("Týždeň: 50 %");
    expect(details).toHaveTextContent(/Obnoví sa: \d/);
    expect(details).toHaveTextContent("Uplynulo: 43 % (biela čiara)");
    expect(details).toHaveTextContent("Míňaš rýchlejšie, než plynie čas — využitie je za bielou čiarou.");
    expect(details).toHaveTextContent(/Zmerané: \d/);
    expect(panel).toHaveTextContent("žltá: nad 75 % · červená: nad 95 %");
  });

  it.each([
    [{ tone: "green" }, "Máš rezervu — využitie je pred bielou čiarou."],
    [{ tone: "yellow" }, "Využitie prekročilo 75 %."],
    [{ tone: "red" }, "Využitie prekročilo 95 %."],
    [{ tone: "grey", outdated: true }, "Limit sa medzitým obnovil, toto meranie je staré. Prekontroluj ho."],
    [{ tone: "red", status: "rejected" }, "Limit je vyčerpaný — agenti čakajú na jeho obnovenie."],
  ] as const)("the details say what %o means", async (over, sentence) => {
    api.getSubscriptionUsage.mockResolvedValue(usage([week(over)]));
    fireEvent.click(await shown());
    expect(screen.getByTestId("usage-details-seven_day")).toHaveTextContent(sentence);
  });

  it("„Prekontroluj teraz“ brings the state and the bar shows it at once", async () => {
    api.checkSubscriptionUsage.mockResolvedValue({ ...usage([week({ percent: 31, utilization: 0.31 })]), checked: true });
    fireEvent.click(await shown());
    fireEvent.click(screen.getByRole("button", { name: "Prekontroluj teraz" }));
    await waitFor(() => expect(screen.getByTestId("usage-percent")).toHaveTextContent("31 %"));
    expect(api.checkSubscriptionUsage).toHaveBeenCalledTimes(1);
    expect(screen.queryByTestId("subscription-usage-note")).not.toBeInTheDocument();
  });

  it("a fresh state is said, not checked again", async () => {
    api.checkSubscriptionUsage.mockResolvedValue({ ...usage([week()]), checked: false });
    fireEvent.click(await shown());
    fireEvent.click(screen.getByRole("button", { name: "Prekontroluj teraz" }));
    expect(await screen.findByTestId("subscription-usage-note")).toHaveTextContent(
      "Meranie je mladšie ako 60 s — kontrola nebola potrebná.",
    );
  });

  it("a check that failed says the server's sentence and the button can be pressed again", async () => {
    api.checkSubscriptionUsage.mockRejectedValue(new Error("Claude neodpovedal do 90 s. Skús to o chvíľu znova."));
    fireEvent.click(await shown());
    fireEvent.click(screen.getByRole("button", { name: "Prekontroluj teraz" }));
    expect(await screen.findByTestId("subscription-usage-note")).toHaveTextContent(
      "Claude neodpovedal do 90 s. Skús to o chvíľu znova.",
    );
    expect(screen.getByRole("button", { name: "Prekontroluj teraz" })).toBeEnabled();
    expect(screen.getByTestId("usage-percent")).toHaveTextContent("24 %");
  });

  it("nothing measured yet: the bar says so and the details offer the check", async () => {
    api.getSubscriptionUsage.mockResolvedValue(usage([]));
    const bar = await shown();
    expect(bar).toHaveTextContent("Limit ?");
    fireEvent.click(bar);
    expect(screen.getByTestId("subscription-usage-panel")).toHaveTextContent("Stav limitu ešte nie je známy.");
    expect(screen.getByRole("button", { name: "Prekontroluj teraz" })).toBeInTheDocument();
  });

  it("a click outside or Escape closes the details", async () => {
    fireEvent.click(await shown());
    fireEvent.mouseDown(document.body);
    expect(screen.queryByTestId("subscription-usage-panel")).not.toBeInTheDocument();
    fireEvent.click(screen.getByTestId("subscription-usage"));
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByTestId("subscription-usage-panel")).not.toBeInTheDocument();
  });
});

describe("in the top bar", () => {
  beforeEach(() => {
    useAuthStore.setState({
      user: {
        id: "u-zoltan",
        username: "zoltan",
        email: "zoltan@example.com",
        role: "ri",
        is_active: true,
        first_name: "Zoltán",
        last_name: "Rausch",
        accent_color: "#dc2626",
        created_at: "2026-11-07T14:41:23Z",
        updated_at: "2026-11-07T14:41:23Z",
      },
    });
  });

  it("stands right before the signed-in person's name", async () => {
    render(
      <MemoryRouter initialEntries={["/projects"]}>
        <Topbar />
      </MemoryRouter>,
    );
    const bar = await screen.findByTestId("subscription-usage");
    const chip = screen.getByTestId("account-chip");
    expect(bar.closest(".relative")?.nextElementSibling).toBe(chip);
  });

  it("nobody signed in — no bar and no question to the server", () => {
    useAuthStore.setState({ user: null });
    render(
      <MemoryRouter initialEntries={["/projects"]}>
        <Topbar />
      </MemoryRouter>,
    );
    expect(screen.queryByTestId("subscription-usage")).not.toBeInTheDocument();
    expect(api.getSubscriptionUsage).not.toHaveBeenCalled();
  });
});
