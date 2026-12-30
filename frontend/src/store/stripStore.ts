import { create } from "zustand";
import { onServerChange } from "nex-shared";

import type { StripTab } from "@/services/api/standing";

interface StripState {
  /** The tabs the strip shows. */
  tabs: StripTab[];
  /** The person's changes on the server so far — the strip reads anew at each. */
  changes: number;
}

/**
 * DEV-1100 — the tabs the strip „Rozpracované“ shows, for a screen that says where a project stands without asking the
 * server a second time: Riadiace centrum names the version the project stands at. Written by the strip alone
 * (:file:`components/layout/OpenVersionsStrip.tsx`), emptied when it goes away.
 */
export const useStripStore = create<StripState>(() => ({ tabs: [], changes: 0 }));

// DEV-312 — a change the person makes anywhere (a build started, a deploy, an acceptance) can move a project to another
// step: the strip reads anew at once, not at its next round, so Riadiace centrum never names a step that is gone.
onServerChange(() => useStripStore.setState((s) => ({ changes: s.changes + 1 })));
