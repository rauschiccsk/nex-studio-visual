// DEV-702 — an app opened from the cockpit opens in one tab per app address: the first opening opens the tab, every
// next one loads the new address (a new launch ticket too) into it and brings it forward. The address's host names the
// tab — each app of each customer in each environment has its own host, so they never take each other's tab.
//
// 09.12.2026 the Director tested NEX Finance with Sprievodca and had over 25 tabs of NEX Finance and NEX DualBook open —
// every „Otvoriť v UAT“ opened a new one. Measured in Chromium the same day: an opening with „noopener“ never finds its
// named tab again across origins (3 clicks, 3 tabs); a named opening whose window the cockpit keeps does (3 clicks,
// 1 tab). The app drops its link back to the cockpit itself on load (nex-app-kit), so the cockpit's tab stays out of
// its reach.

const opened = new Map<string, Window>();

/** The name of the tab an app address opens in — one per host. */
export function appTabName(url: string): string {
  try {
    return `nex-app-${new URL(url, window.location.href).host}`;
  } catch {
    return "nex-app";
  }
}

/** Open *url* in the tab of its app: the one opened before, while it is still open, else a new one. */
export function openInAppTab(url: string): void {
  const name = appTabName(url);
  const known = opened.get(name);
  if (known && !known.closed) {
    try {
      known.location.href = url;
      known.focus();
      return;
    } catch {
      // the tab went where the cockpit cannot reach it — a new one below
    }
  }
  const tab = window.open(url, name);
  if (tab) opened.set(name, tab);
}

/** @internal — the tests start from no tab opened. */
export function forgetAppTabs(): void {
  opened.clear();
}
