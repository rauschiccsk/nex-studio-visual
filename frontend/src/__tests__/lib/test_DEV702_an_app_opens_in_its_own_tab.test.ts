/**
 * DEV-702 — an app opened from the cockpit opens in one tab per app address: a second opening loads the new address into
 * the tab opened before and brings it forward; another app (another customer, another environment) gets its own tab.
 *
 * 09.12.2026 the Director had over 25 tabs of NEX Finance and NEX DualBook open — every „Otvoriť v UAT“ opened a new one.
 * „Súhlasím, pridaj tiket do balíka.“
 */
import { beforeEach, describe, expect, it, vi } from "vitest";

import { appTabName, forgetAppTabs, openInAppTab } from "@/lib/appTab";

function tab() {
  return { closed: false, location: { href: "" }, focus: vi.fn() };
}

let open: ReturnType<typeof vi.fn>;
beforeEach(() => {
  forgetAppTabs();
  open = vi.fn(() => tab());
  vi.stubGlobal("open", open);
});

describe("one tab per app (DEV-702)", () => {
  it("the second opening of the same app loads into the tab opened before and brings it forward", () => {
    openInAppTab("https://uat-mager-finance.icc.sk/api/v1/launch?lt=1");
    const first = open.mock.results[0]!.value;
    openInAppTab("https://uat-mager-finance.icc.sk/api/v1/launch?lt=2");

    expect(open).toHaveBeenCalledTimes(1);
    expect(open).toHaveBeenCalledWith("https://uat-mager-finance.icc.sk/api/v1/launch?lt=1", "nex-app-uat-mager-finance.icc.sk");
    expect(first.location.href).toBe("https://uat-mager-finance.icc.sk/api/v1/launch?lt=2");
    expect(first.focus).toHaveBeenCalled();
  });

  it("another app, customer or environment opens its own tab", () => {
    openInAppTab("https://uat-mager-finance.icc.sk/");
    openInAppTab("https://uat-mager-dualbook.icc.sk/");
    openInAppTab("https://mager-finance.icc.sk/");

    expect(open.mock.calls.map(([, name]) => name)).toEqual([
      "nex-app-uat-mager-finance.icc.sk",
      "nex-app-uat-mager-dualbook.icc.sk",
      "nex-app-mager-finance.icc.sk",
    ]);
  });

  it("a tab the person closed opens anew", () => {
    openInAppTab("https://uat-mager-finance.icc.sk/");
    open.mock.results[0]!.value.closed = true;
    openInAppTab("https://uat-mager-finance.icc.sk/sync");

    expect(open).toHaveBeenCalledTimes(2);
  });

  it("the tab's name is the app's host", () => {
    expect(appTabName("https://uat-icc-inbox.isnex.eu/api/v1/launch?lt=x")).toBe("nex-app-uat-icc-inbox.isnex.eu");
  });
});
