/**
 * DEV-579 — every open window knows when NEX Studio Visual is being updated.
 *
 * Director 01.12.2026: „…a čo ak zmena sa týka ja frontendu?“ — to the proposal: „Súhlasím“. Right before the backend
 * restarts, `scripts/deploy-prod.sh` announces the update (`/api/v1/version` → `updating`); while it restarts, the
 * backend does not answer. The window says both, offers no new deploy meanwhile, and — the moment the backend answers
 * again — asks the version watch at once whether the screens are new too (`announceServerBack`), so „Načítať novú
 * verziu“ comes right after the update on every page, not only on those with a live build connection.
 */
import { useEffect } from "react";
import { create } from "zustand";

import { announceServerBack } from "./serverBack";

/** `announced` — the update is coming; `restarting` — the backend does not answer for the update; `null` — neither. */
export type CockpitUpdating = "announced" | "restarting" | null;

/** How often an open window asks — cheap, and the restart takes about half a minute. */
const UPDATING_INTERVAL_MS = 15_000;

/**
 * What the bar says. DEV-1333 — while the update is announced, the work in flight stands paused at its boundary (a card
 * of Tester UAT, a step of Verifikácia, a Poradca answer) and goes on by itself after the update.
 */
export const UPDATING_WORDS: Record<Exclude<CockpitUpdating, null>, string> = {
  announced: "NEX Studio Visual sa aktualizuje; rozbehnutá práca sa pozastavila a po aktualizácii sama pokračuje.",
  restarting: "NEX Studio Visual sa aktualizuje — o chvíľu pokračuje. Rozpísané správy ostanú uložené.",
};

/** Why Nasadiť waits meanwhile — the deploy would be cut in half by the restart. */
export const DEPLOY_WAITS_FOR_UPDATE = "NEX Studio Visual sa práve aktualizuje — nasadenie spustíš po aktualizácii.";

interface UpdatingState {
  updating: CockpitUpdating;
  /** Whether the backend has answered at least once in this window — before that, silence is not a restart. */
  answered: boolean;
}

// Kópia údajov zo servera: žiadna — stav aktualizácie sa servera pýta sám, každých 15 s (useCockpitUpdatingWatch).
export const useCockpitUpdatingStore = create<UpdatingState & { newerVersion: boolean }>(() => ({
  updating: null,
  answered: false,
  newerVersion: false,
}));

/** What an old window says when the new backend does not take its request — instead of a raw 404 or 422.
 * @internal — exported for its test (DEV-579). */
export const OLD_WINDOW_REFUSED =
  "NEX Studio Visual má novú verziu a toto okno ešte beží na starej — načítaj ju tlačidlom „Načítať novú verziu“ dole.";

/** Statuses by which a backend refuses a request of screens older than itself: a gone route, a changed body. */
const OLD_SCREENS_STATUSES = new Set([404, 405, 422]);

/**
 * The API client's error sentence (DEV-579): once this window knows the screens are older than the server, a refusal
 * of the kind old screens get is said as such; otherwise FastAPI's `{detail}` as before (nex-shared's default).
 */
export function errorSentence(status: number, body: unknown): string {
  if (OLD_SCREENS_STATUSES.has(status) && useCockpitUpdatingStore.getState().newerVersion) return OLD_WINDOW_REFUSED;
  if (body && typeof body === "object" && "detail" in body) {
    const detail = (body as { detail: unknown }).detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail) && detail.length > 0 && typeof detail[0]?.msg === "string") return detail[0].msg;
  }
  return "";
}

/**
 * The next state from one answer of `/api/v1/version`: `undefined` when the backend did not answer (a network error,
 * or the proxy's 502/503/504 while the backend restarts). Pure, so the rules are verified without a browser.
 * @internal — exported for its test (DEV-579).
 */
export function nextUpdating(
  state: UpdatingState,
  answer: { updating?: unknown } | undefined,
): UpdatingState {
  if (answer === undefined) return { ...state, updating: state.answered ? "restarting" : null };
  return { answered: true, updating: answer.updating === true ? "announced" : null };
}

async function ask(): Promise<{ updating?: unknown } | undefined> {
  try {
    const res = await fetch("/api/v1/version", { cache: "no-store" });
    if (!res.ok) return res.status >= 500 ? undefined : {};
    return (await res.json()) as { updating?: unknown };
  } catch {
    return undefined;
  }
}

/** Asks now and every `intervalMs`; mounted once, for the whole app. */
export function useCockpitUpdatingWatch(intervalMs: number = UPDATING_INTERVAL_MS): void {
  useEffect(() => {
    let alive = true;
    const check = async () => {
      const answer = await ask();
      if (!alive) return;
      const before = useCockpitUpdatingStore.getState();
      const after = nextUpdating({ updating: before.updating, answered: before.answered }, answer);
      useCockpitUpdatingStore.setState(after);
      if (before.updating === "restarting" && after.updating !== "restarting") announceServerBack();
    };
    void check();
    const timer = setInterval(() => void check(), intervalMs);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, [intervalMs]);
}
