// DEV-702 — an app opened from the cockpit opens in one tab per app address: the first opening opens the tab, every
// next one loads the new address (a new launch ticket too) into it and brings it forward. The address's host names the
// tab — each app of each customer in each environment has its own host, so they never take each other's tab.
//
// 09.12.2026 the Director tested NEX Finance with Sprievodca and had over 25 tabs of NEX Finance and NEX DualBook open —
// every „Otvoriť v UAT“ opened a new one. Measured in Chromium the same day: an opening with „noopener“ never finds its
// named tab again across origins (3 clicks, 3 tabs); a named opening whose window the cockpit keeps does (3 clicks,
// 1 tab). The app drops its link back to the cockpit itself on load (nex-app-kit), so the cockpit's tab stays out of
// its reach.
//
// DEV-780 — since then Chromium 145 refuses the cockpit's loading a new address into that tab („SecurityError: … does
// not have permission to navigate the target frame“; UAT NEX DualBook 17.12.2026, 3 runs of 3 made a second tab). The
// cockpit still holds the tab and may post to it: it asks by a message, the app (nex-app-kit 0.40.0 and newer) loads
// the address itself and answers. Without an answer in time — an app on an older template — a new tab opens as before.
import { SETTINGS } from "@/config/settings";

/** What the cockpit posts to an app's tab — the template's own words (nex-app-kit ``src/frame/opener.ts``). */
const REOPEN = "nex-app-reopen";
/** The app's answer: the address is loading in its tab. */
const REOPENED = "nex-app-reopened";

const opened = new Map<string, Window>();

/** The name of the tab an app address opens in — one per host. */
export function appTabName(url: string): string {
  try {
    return `nex-app-${new URL(url, window.location.href).host}`;
  } catch {
    return "nex-app";
  }
}

/** Open *url* in the tab of its app: the one opened before, while it is still open, else a new one. Settles once the
 *  address is on its way — in the kept tab or in a new one. */
export async function openInAppTab(url: string): Promise<void> {
  const name = appTabName(url);
  const known = opened.get(name);
  if (known && !known.closed) {
    try {
      known.location.href = url;
      known.focus();
      return;
    } catch {
      // DEV-780 — the app let go of the cockpit: ask its tab by a message
      if (await askToReopen(known, url)) return;
    }
  }
  const tab = window.open(url, name);
  if (tab) opened.set(name, tab);
}

/** DEV-780 — post *url* to the app's *tab* and wait for its answer; ``false`` when none came in time. */
function askToReopen(tab: Window, url: string): Promise<boolean> {
  let origin: string;
  try {
    origin = new URL(url, window.location.href).origin;
  } catch {
    return Promise.resolve(false);
  }
  return new Promise((resolve) => {
    const settle = (answered: boolean) => {
      window.removeEventListener("message", onMessage);
      clearTimeout(timer);
      resolve(answered);
    };
    const onMessage = (event: MessageEvent) => {
      const data = event.data as { kind?: unknown; url?: unknown } | null;
      if (event.source === tab && event.origin === origin && data?.kind === REOPENED && data.url === url) settle(true);
    };
    window.addEventListener("message", onMessage);
    const timer = setTimeout(() => settle(false), SETTINGS.APP_TAB_ANSWER_WAIT_MS);
    try {
      tab.postMessage({ kind: REOPEN, url }, origin);
      tab.focus();
    } catch {
      settle(false);
    }
  });
}

/** @internal — the tests start from no tab opened. */
export function forgetAppTabs(): void {
  opened.clear();
}
