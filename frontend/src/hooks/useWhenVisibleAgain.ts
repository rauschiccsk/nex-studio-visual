// DEV-1066 — call back when the page comes back into view. A browser freezes or slows a tab in the background, so what
// a page shows may be minutes old when a person looks at it again: 29.12.2026 the Director's UAT page showed cards red
// that Tester had passed five minutes before — his tab had asked nothing while Tibor's asked every 5 s.
import { useEffect, useRef } from "react";

/** Calls *callback* each time the page becomes visible again (the newest callback, without re-subscribing). */
export function useWhenVisibleAgain(callback: () => void): void {
  const latest = useRef(callback);
  useEffect(() => {
    latest.current = callback;
  });
  useEffect(() => {
    const onVisible = () => {
      if (document.visibilityState === "visible") latest.current();
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => document.removeEventListener("visibilitychange", onVisible);
  }, []);
}
