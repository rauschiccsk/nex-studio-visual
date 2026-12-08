/**
 * Lišta Sprievodcu (DEV-538) — the journey this window follows, above every screen: the whole way with the step it
 * stands on, one sentence what to do now, and the button that opens the step's screen with the right project and
 * version. When a step is done the bar moves on, and when the person was on that step's screen it takes him to the
 * next one; the person always clicks. Director 28.11.2026: „…Sprievodca automaticky nás presunie do Riadiaceho
 * centra…“ — on leading to PROD: „Súhlasím, je to vynikajúci nápad.“
 *
 * DEV-596 — the button is there only when it helps: the person is on turn and the step's screen, with its project and
 * version, is not the one open. It names the screen („Otvoriť Riadiace centrum“); „Pokračovať“ is the build's own word.
 * Director 02.12.2026: „…tlačidlo malo by byť zobrazené len vtedy ak skutočne má zmysel - teraz je tam stále.“
 */
import { useCallback, useEffect, useRef } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { Check, Compass, X } from "lucide-react";

import { ApiError } from "@/services/api";
import { cancelJourneyApi, getJourneyApi, type Journey } from "@/services/api/journeys";
import { useActiveContextStore } from "@/store/activeContextStore";
import { useJourneyStore } from "@/store/journeyStore";
import { standsHere } from "@/lib/guidePlace";

/** How often the bar asks where the journey stands — and at once when the window comes back to the front.
 * @internal — exported for its test. */
export const GUIDE_POLL_MS = 10000;

/** DEV-598 — the server says the journey is not there or not the person's: the window forgets it. Anything else (an
 * update of NEX Studio Visual answering 502, a network hiccup) passes; the next read asks again. 02.12.2026 one 502
 * at 11:54:57 during the update to 5.10.2 made the Director's window forget a journey that stayed open. */
function journeyGone(error: unknown): boolean {
  return error instanceof ApiError && (error.status === 404 || error.status === 403);
}

export default function GuideBar() {
  const navigate = useNavigate();
  const location = useLocation();
  const activeId = useJourneyStore((s) => s.activeId);
  const journey = useJourneyStore((s) => s.current);
  const warnings = useJourneyStore((s) => s.warnings);
  const { follow, update, leave, setWarnings } = useJourneyStore.getState();
  const setSelectedProject = useActiveContextStore((s) => s.setSelectedProject);
  const setSelectedVersion = useActiveContextStore((s) => s.setSelectedVersion);
  const pinned = useActiveContextStore((s) => s.selectedProject?.slug ?? null);
  const pinnedVersion = useActiveContextStore((s) => s.selectedVersion?.versionId ?? null);
  const previous = useRef<Journey | null>(null);
  const path = useRef(location.pathname);
  path.current = location.pathname;

  const goTo = useCallback(
    (target: Journey["target"]) => {
      if (!target) return;
      if (target.project_slug && target.project_name) {
        setSelectedProject({ slug: target.project_slug, name: target.project_name });
      }
      if (target.version_id && target.version_number) {
        setSelectedVersion({ versionId: target.version_id, versionNumber: target.version_number });
      }
      navigate(target.path);
    },
    [navigate, setSelectedProject, setSelectedVersion],
  );

  const read = useCallback(() => {
    if (!activeId) return;
    getJourneyApi(activeId)
      .then((fresh) => {
        const before = previous.current;
        previous.current = fresh;
        if (useJourneyStore.getState().current === null) follow(fresh);
        else update(fresh);
        // The step is done and the person was on its screen: the next step's screen opens by itself.
        if (before && before.current !== fresh.current && before.target?.path === path.current && fresh.target) {
          goTo(fresh.target);
        }
      })
      .catch((error: unknown) => {
        if (journeyGone(error)) leave();
      });
  }, [activeId, follow, update, leave, goTo]);

  useEffect(() => {
    previous.current = null;
    read();
    if (!activeId) return;
    const timer = window.setInterval(read, GUIDE_POLL_MS);
    window.addEventListener("focus", read);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("focus", read);
    };
  }, [activeId, read]);

  if (!activeId || !journey || !standsHere(journey, location.pathname, pinned)) return null;

  const target = journey.target;
  // DEV-596: the step's screen is open when the address and the pinned project and version are the step's.
  const onTarget =
    target !== null &&
    target !== undefined &&
    location.pathname === target.path &&
    (!target.project_slug || pinned === target.project_slug) &&
    (!target.version_id || pinnedVersion === target.version_id);
  const offersScreen = Boolean(target) && journey.waits === "manazer" && !onTarget;

  const end = async () => {
    await cancelJourneyApi(journey.id).catch(() => undefined);
    leave();
  };

  return (
    <section
      aria-label="Sprievodca"
      className="sticky top-0 z-10 flex flex-col gap-2 border-b border-primary-600/30 bg-primary-600/5 px-4 py-3"
    >
      <div className="flex flex-wrap items-center gap-2">
        <span className="flex items-center gap-1.5 text-xs font-bold text-primary-700 dark:text-primary-400">
          <Compass className="h-4 w-4" aria-hidden="true" /> Sprievodca · {journey.title}
        </span>
        <ol className="flex flex-wrap items-center gap-1" aria-label="Kroky cesty">
          {journey.steps.map((step, i) => (
            <li key={step.key} className="flex items-center gap-1">
              <span
                aria-current={step.state === "current" ? "step" : undefined}
                className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2.5 py-0.5 text-[11px] ${
                  step.state === "current"
                    ? "bg-primary-600 font-semibold text-white"
                    : step.state === "done"
                      ? "border border-[var(--color-state-success-fg)]/40 text-[var(--color-state-success-fg)]"
                      : "border border-[var(--color-border-default)] text-[var(--color-text-muted)]"
                }`}
              >
                {step.state === "done" && <Check className="h-3 w-3" aria-hidden="true" />}
                {step.label}
              </span>
              {i < journey.steps.length - 1 && (
                <span aria-hidden="true" className="text-[11px] text-[var(--color-text-muted)]">
                  ›
                </span>
              )}
            </li>
          ))}
        </ol>
        <span className="flex-1" />
        <button
          type="button"
          onClick={() => void end()}
          title="Ukončiť cestu — práca ostáva, len ju Sprievodca prestane viesť"
          className="flex items-center gap-1 rounded-md px-2 py-1 text-[11px] text-[var(--color-text-muted)] hover:bg-[var(--color-surface-hover)]"
        >
          <X className="h-3 w-3" aria-hidden="true" /> Ukončiť cestu
        </button>
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <p className="min-w-0 flex-1 text-sm text-[var(--color-text-primary)]">{journey.sentence}</p>
        {journey.finished ? (
          <button
            type="button"
            onClick={leave}
            className="rounded-lg bg-primary-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-primary-500"
          >
            Zavrieť
          </button>
        ) : (
          offersScreen &&
          target && (
            <button
              type="button"
              onClick={() => goTo(target)}
              className="rounded-lg bg-primary-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-primary-500"
            >
              {target.label}
            </button>
          )
        )}
      </div>
      {warnings.length > 0 && (
        <ul className="list-disc pl-5 text-xs text-[var(--color-state-warning-fg)]">
          {warnings.map((warning) => (
            <li key={warning}>{warning}</li>
          ))}
          <li className="list-none">
            <button type="button" onClick={() => setWarnings([])} className="underline">
              Beriem na vedomie
            </button>
          </li>
        </ul>
      )}
    </section>
  );
}
