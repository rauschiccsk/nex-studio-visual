/**
 * DEV-618 — a person whose browser follows a Sprievodca journey signs in and stays signed in.
 *
 * 02.12.2026 the Manažér of Orthodox Typikon could not sign in: „Zadá meno a heslo a editor sa vyprázdni. Ak zadá zle
 * heslo to vypíše.“ The journey's refresh after every change (DEV-312) ran after the sign-in itself, before its token
 * was stored — `GET /journeys/{id}` without a token, 401, and the 401 cleared the fresh token and sent the person back
 * to the sign-in. Director, on the fix: „Súhlasím“. Walked with the real client, the real stores and their listeners.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { TOKEN_STORAGE_KEY } from "@/services/api";
import { updateProjectApi } from "@/services/api/projects";
import { useAuthStore } from "@/store/authStore";
import { useJourneyStore } from "@/store/journeyStore";

const JOURNEY = "6cde1f3b-20ac-406a-9729-65d66e858bb3";
const FRESH = "fresh-token";
const USER = { id: "nazar", username: "nazar", email: "n@example.com", first_name: "N", last_name: "T", role: "ri" };

/** The server: a request without the fresh token is 401, as the real one answers it; what was asked, with its token. */
function serve(): string[] {
  const asked: string[] = [];
  vi.stubGlobal("fetch", async (url: string, init: RequestInit = {}) => {
    const method = (init.method ?? "GET").toUpperCase();
    const path = url.replace(/^.*\/api\/v1/, "");
    const auth = new Headers(init.headers).get("Authorization");
    asked.push(`${method} ${path} ${auth === `Bearer ${FRESH}` ? "signed-in" : "no-token"}`);
    const json = (status: number, body: unknown) =>
      new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
    if (method === "POST" && path === "/auth/login") return json(200, { access_token: FRESH, user: USER });
    if (auth !== `Bearer ${FRESH}`) return json(401, { detail: "Not authenticated" });
    if (path === "/auth/me") return json(200, USER);
    return json(200, { id: JOURNEY });
  });
  return asked;
}

let left: ReturnType<typeof vi.fn>;

beforeEach(() => {
  window.localStorage.removeItem(TOKEN_STORAGE_KEY);
  useAuthStore.setState({ token: null, user: null });
  useJourneyStore.setState({ activeId: JOURNEY, current: null, warnings: [] });
  left = vi.fn();
  vi.spyOn(window, "location", "get").mockReturnValue({
    ...window.location,
    pathname: "/",
    search: "",
    assign: left,
  } as unknown as Location);
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("signing in while the browser follows a journey (DEV-618)", () => {
  it("keeps the fresh session and never asks without a token", async () => {
    const asked = serve();

    await useAuthStore.getState().login("nazar", "heslo");
    await new Promise((settled) => setTimeout(settled, 50));

    expect(useAuthStore.getState().token).toBe(FRESH);
    expect(window.localStorage.getItem(TOKEN_STORAGE_KEY)).toBe(FRESH);
    expect(left).not.toHaveBeenCalled();
    expect(asked.filter((line) => line.endsWith("no-token") && !line.startsWith("POST /auth/login"))).toEqual([]);
  });

  it("still reads the journey again after a change the signed-in person made", async () => {
    window.localStorage.setItem(TOKEN_STORAGE_KEY, FRESH);
    useAuthStore.setState({ token: FRESH, user: USER as never });
    const asked = serve();

    await updateProjectApi("orthodox-typikon", { name: "Orthodox Typikon" } as never);

    await vi.waitFor(() => expect(asked).toContain(`GET /journeys/${JOURNEY} signed-in`));
  });

  it("a journey the server no longer lets this window read does not sign the person out", async () => {
    window.localStorage.setItem(TOKEN_STORAGE_KEY, FRESH);
    useAuthStore.setState({ token: FRESH, user: USER as never });
    vi.stubGlobal("fetch", async (url: string) => {
      const status = url.replace(/^.*\/api\/v1/, "").startsWith("/journeys/") ? 401 : 200;
      return new Response(JSON.stringify(status === 401 ? { detail: "Not authenticated" } : { id: "x" }), {
        status,
        headers: { "Content-Type": "application/json" },
      });
    });

    await updateProjectApi("orthodox-typikon", { name: "Orthodox Typikon" } as never);
    await new Promise((settled) => setTimeout(settled, 50));

    expect(left).not.toHaveBeenCalled();
    expect(window.localStorage.getItem(TOKEN_STORAGE_KEY)).toBe(FRESH);
    expect(useAuthStore.getState().token).toBe(FRESH);
  });
});
