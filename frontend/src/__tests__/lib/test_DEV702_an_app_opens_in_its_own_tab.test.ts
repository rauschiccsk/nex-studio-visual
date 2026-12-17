/**
 * DEV-702 — an app opened from the cockpit opens in one tab per app address: a second opening loads the new address into
 * the tab opened before and brings it forward; another app (another customer, another environment) gets its own tab.
 *
 * 09.12.2026 the Director had over 25 tabs of NEX Finance and NEX DualBook open — every „Otvoriť v UAT“ opened a new one.
 * „Súhlasím, pridaj tiket do balíka.“
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { SETTINGS } from "@/config/settings";
import { appTabName, forgetAppTabs, openInAppTab } from "@/lib/appTab";

/** The template's own words (nex-app-kit src/frame/opener.ts pins the same). */
const REOPEN = "nex-app-reopen";
const REOPENED = "nex-app-reopened";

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

/**
 * DEV-780 — an app on nex-app-kit lets go of the cockpit as it starts (DEV-702), and since then Chromium 145 refuses the
 * cockpit's loading a new address into its tab: „SecurityError: … does not have permission to navigate the target
 * frame“. UAT NEX DualBook 17.12.2026: every second opening made a second tab (3 runs of 3). The cockpit asks the tab by
 * a message instead; the app loads the address itself and answers. Without an answer in time a new tab opens as before.
 */
describe("the app's tab loads the next opening by a message (DEV-780)", () => {
  const APP = "https://uat-mager-dualbook.icc.sk";
  const FIRST = `${APP}/api/v1/launch?lt=1`;
  const SECOND = `${APP}/api/v1/launch?lt=2`;

  function droppedTab() {
    const t = { closed: false, focus: vi.fn(), postMessage: vi.fn(), location: {} as { href: string } };
    Object.defineProperty(t.location, "href", {
      set: () => {
        throw new DOMException("does not have permission to navigate the target frame", "SecurityError");
      },
    });
    return t;
  }

  function answer(from: unknown, data: unknown, origin = APP) {
    window.dispatchEvent(Object.assign(new Event("message"), { data, origin, source: from }));
  }

  beforeEach(() => {
    vi.useFakeTimers();
    open = vi.fn(() => droppedTab());
    vi.stubGlobal("open", open);
  });
  afterEach(() => vi.useRealTimers());

  it("the app answers: it loads the address in its tab, brought forward, and no new tab opens", async () => {
    void openInAppTab(FIRST);
    const kept = open.mock.results[0]!.value;
    const done = openInAppTab(SECOND);

    expect(kept.postMessage).toHaveBeenCalledWith({ kind: REOPEN, url: SECOND }, APP);
    expect(kept.focus).toHaveBeenCalled();
    answer(kept, { kind: REOPENED, url: SECOND });
    await done;
    await vi.advanceTimersByTimeAsync(SETTINGS.APP_TAB_ANSWER_WAIT_MS * 2);

    expect(open).toHaveBeenCalledTimes(1);
  });

  it("no answer in time — an app on an older template: a new tab opens as before", async () => {
    void openInAppTab(FIRST);
    const done = openInAppTab(SECOND);

    await vi.advanceTimersByTimeAsync(SETTINGS.APP_TAB_ANSWER_WAIT_MS - 1);
    expect(open).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(1);
    await done;

    expect(open).toHaveBeenCalledTimes(2);
    expect(open).toHaveBeenLastCalledWith(SECOND, "nex-app-uat-mager-dualbook.icc.sk");
  });

  it("an answer from another window, another site or about another address does not count", async () => {
    void openInAppTab(FIRST);
    const kept = open.mock.results[0]!.value;
    const done = openInAppTab(SECOND);

    answer({}, { kind: REOPENED, url: SECOND });
    answer(kept, { kind: REOPENED, url: SECOND }, "https://elsewhere.example");
    answer(kept, { kind: REOPENED, url: FIRST });
    answer(kept, { kind: "something-else", url: SECOND });
    await vi.advanceTimersByTimeAsync(SETTINGS.APP_TAB_ANSWER_WAIT_MS);
    await done;

    expect(open).toHaveBeenCalledTimes(2);
  });
});
