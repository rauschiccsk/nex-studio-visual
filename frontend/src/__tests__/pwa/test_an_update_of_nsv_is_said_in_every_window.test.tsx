/**
 * DEV-579 — every open window knows when NEX Studio Visual is being updated.
 *
 * Director 01.12.2026: „…a čo ak zmena sa týka ja frontendu?“ — to the proposal: „Súhlasím“. The update is announced
 * (`/api/v1/version` → `updating`), the backend then does not answer for about half a minute, and the screens may be
 * new afterwards: the window says each, no deploy starts meanwhile, the new version is offered at once, and an old
 * window whose request the new backend refuses says why.
 */
import { act, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import "@testing-library/jest-dom/vitest";

import {
  DEPLOY_WAITS_FOR_UPDATE,
  OLD_WINDOW_REFUSED,
  UPDATING_WORDS,
  errorSentence,
  nextUpdating,
  useCockpitUpdatingStore,
  useCockpitUpdatingWatch,
} from "@/pwa/cockpitUpdating";
import { SERVER_BACK_EVENT } from "@/pwa/serverBack";
import { UpdatingBar } from "@/pwa/UpdatingBar";
import { useVersionWatch } from "@/pwa/useVersionWatch";

const fresh = { updating: null, answered: false };

beforeEach(() => useCockpitUpdatingStore.setState({ updating: null, answered: false, newerVersion: false }));
afterEach(() => vi.restoreAllMocks());

describe("what one answer of the backend means", () => {
  it("an announced update is coming; silence after an answer is the restart; silence before one is nothing", () => {
    expect(nextUpdating(fresh, { updating: true })).toEqual({ answered: true, updating: "announced" });
    expect(nextUpdating(fresh, { updating: false })).toEqual({ answered: true, updating: null });
    expect(nextUpdating({ answered: true, updating: "announced" }, undefined)).toEqual({
      answered: true,
      updating: "restarting",
    });
    expect(nextUpdating(fresh, undefined)).toEqual(fresh);
  });
});

describe("the bar in every window", () => {
  it("says nothing while nothing happens", () => {
    const { container } = render(<UpdatingBar />);

    expect(container).toBeEmptyDOMElement();
  });

  it.each(["announced", "restarting"] as const)("says the update while it is %s", (updating) => {
    useCockpitUpdatingStore.setState({ updating });
    render(<UpdatingBar />);

    expect(screen.getByRole("status")).toHaveTextContent(UPDATING_WORDS[updating]);
  });

  it("the words name the app and say the work goes on", () => {
    expect(UPDATING_WORDS).toEqual({
      // DEV-1333 — the work in flight pauses at its boundary and goes on by itself after the update.
      announced: "NEX Studio Visual sa aktualizuje; rozbehnutá práca sa pozastavila a po aktualizácii sama pokračuje.",
      restarting: "NEX Studio Visual sa aktualizuje — o chvíľu pokračuje. Rozpísané správy ostanú uložené.",
    });
    expect(DEPLOY_WAITS_FOR_UPDATE).toBe("NEX Studio Visual sa práve aktualizuje — nasadenie spustíš po aktualizácii.");
  });
});

describe("the watch", () => {
  function Watch() {
    useCockpitUpdatingWatch(1000);
    return null;
  }

  it("the moment the backend answers after the restart, the version watch is asked at once", async () => {
    vi.useFakeTimers();
    const answers: Array<Response | Error> = [
      new Response(JSON.stringify({ version: "5.7.1", updating: true }), { status: 200 }),
      new Response("Bad Gateway", { status: 502 }),
      new Response(JSON.stringify({ version: "5.8.0", updating: false }), { status: 200 }),
    ];
    vi.spyOn(globalThis, "fetch").mockImplementation(async () => {
      const next = answers.shift() ?? new Response(JSON.stringify({ version: "5.8.0" }), { status: 200 });
      if (next instanceof Error) throw next;
      return next;
    });
    const back = vi.fn();
    window.addEventListener(SERVER_BACK_EVENT, back);
    try {
      render(<Watch />);
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
      expect(useCockpitUpdatingStore.getState().updating).toBe("announced");

      await act(async () => {
        await vi.advanceTimersByTimeAsync(1000);
      });
      expect(useCockpitUpdatingStore.getState().updating).toBe("restarting");
      expect(back).not.toHaveBeenCalled();

      await act(async () => {
        await vi.advanceTimersByTimeAsync(1000);
      });
      expect(useCockpitUpdatingStore.getState().updating).toBeNull();
      expect(back).toHaveBeenCalledTimes(1);
    } finally {
      window.removeEventListener(SERVER_BACK_EVENT, back);
      vi.useRealTimers();
    }
  });
});

describe("an old window's request the new backend refuses", () => {
  it("is said as such once the window knows the server is newer", () => {
    useCockpitUpdatingStore.setState({ newerVersion: true });

    expect(errorSentence(422, { detail: [{ msg: "field required" }] })).toBe(OLD_WINDOW_REFUSED);
    expect(errorSentence(404, { detail: "Not Found" })).toBe(OLD_WINDOW_REFUSED);
    expect(errorSentence(409, { detail: "Pre túto inštaláciu už jedno nasadenie beží." })).toBe(
      "Pre túto inštaláciu už jedno nasadenie beží.",
    );
  });

  it("is FastAPI's own sentence as before while the window is current", () => {
    expect(errorSentence(422, { detail: [{ msg: "field required" }] })).toBe("field required");
    expect(errorSentence(400, { detail: "Zlá požiadavka." })).toBe("Zlá požiadavka.");
    expect(errorSentence(500, "Internal Server Error")).toBe("");
  });
});

describe("the window learns that its screens are old", () => {
  it("from the version watch that offers the new version", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async () => new Response(JSON.stringify({ buildId: "newer" })));
    function Watch() {
      useVersionWatch({ autoReload: false, intervalMs: 60_000 });
      return null;
    }

    render(<Watch />);

    await waitFor(() => expect(useCockpitUpdatingStore.getState().newerVersion).toBe(true));
  });
});
