/**
 * DEV-538 — the journey this window follows with Sprievodca, and its latest reading.
 *
 * Like the pin (DEV-537) the active journey is the window's: two windows can follow two journeys; a new window
 * starts on the person's last one. The journey itself lives on the server — this keeps only which one and what the
 * server last said about it (the bar reads it again every few seconds).
 */
import { create } from "zustand";
import { createJSONStorage, persist, type StateStorage } from "zustand/middleware";

import { onServerChange } from "nex-shared";

import { getJourneyApi, linkJourneyIdeaApi, linkJourneyVersionApi, type Journey } from "@/services/api/journeys";

const windowFirst: StateStorage = {
  getItem: (name) => {
    try {
      return window.sessionStorage.getItem(name) ?? window.localStorage.getItem(name);
    } catch {
      return null;
    }
  },
  setItem: (name, value) => {
    try {
      window.sessionStorage.setItem(name, value);
      window.localStorage.setItem(name, value);
    } catch {
      // not remembered
    }
  },
  removeItem: (name) => {
    try {
      window.sessionStorage.removeItem(name);
      window.localStorage.removeItem(name);
    } catch {
      // nothing to forget
    }
  },
};

interface JourneyState {
  activeId: string | null;
  /** What the server last said about the active journey — read by the screens that move it on. */
  current: Journey | null;
  /** What a move finished only partly (the idea's ticket not put into the version) — said once in the bar. */
  warnings: string[];
  follow: (journey: Journey) => void;
  update: (journey: Journey) => void;
  setWarnings: (warnings: string[]) => void;
  leave: () => void;
}

export const useJourneyStore = create<JourneyState>()(
  persist(
    (set) => ({
      activeId: null,
      current: null,
      warnings: [],
      follow: (journey) => set({ activeId: journey.id, current: journey, warnings: [] }),
      update: (journey) => set((s) => (s.activeId === journey.id ? { current: journey } : s)),
      setWarnings: (warnings) => set({ warnings }),
      leave: () => set({ activeId: null, current: null, warnings: [] }),
    }),
    {
      name: "nex-journey",
      storage: createJSONStorage(() => windowFirst),
      partialize: (state) => ({ activeId: state.activeId }),
    },
  ),
);

/** The idea the person just started belongs to the journey this window follows, when that journey has none yet. */
export async function ideaStartedOnJourney(ideaId: string): Promise<void> {
  const { activeId, current, update } = useJourneyStore.getState();
  if (!activeId || !current || current.idea_id) return;
  try {
    update(await linkJourneyIdeaApi(activeId, ideaId));
  } catch {
    // the journey finds the idea's outcome anyway once linked by hand; the idea is not lost
  }
}

/** The version just founded belongs to the change this window follows, when it stands on „Nová verzia“ of the same
 *  application — the server then puts the idea's ticket into it. */
export async function versionFoundedOnJourney(versionId: string, projectSlug: string): Promise<void> {
  const { activeId, current, update, setWarnings } = useJourneyStore.getState();
  if (!activeId || !current || current.current !== "nova_verzia" || current.target?.project_slug !== projectSlug) return;
  try {
    const next = await linkJourneyVersionApi(activeId, versionId);
    update(next);
    setWarnings(next.warnings ?? []);
  } catch {
    // the version stays; the journey finds it by its project
  }
}

// DEV-312: the journey's view is read from the cockpit's records — the idea, the build, the deploys — which other
// screens change. Any change made through the cockpit reads it again at once (GuideBar also asks every few seconds and
// when the window comes back, for what other windows and the agents change).
//
// DEV-618: only a change a signed-in person made — never the sign-in or sign-out itself — and quietly. 02.12.2026 the
// sign-in's own POST set it off before its token was stored: the read went without a token, its 401 cleared the fresh
// token and the person stood on the sign-in again with an empty form.
onServerChange(({ path }) => {
  const { activeId, update } = useJourneyStore.getState();
  if (!activeId || path === `/journeys/${activeId}` || path.startsWith("/auth/")) return;
  void getJourneyApi(activeId, { quiet: true })
    .then(update)
    .catch(() => undefined);
});
