/**
 * DEV-618 — a person whose browser follows a Sprievodca journey signs in and lands in the cockpit, signed in.
 *
 * 02.12.2026 the Manažér of Orthodox Typikon could not sign in: „Zadá meno a heslo a editor sa vyprázdni.“ The journey's
 * refresh after every change ran after the sign-in itself, before its token was stored: `GET /journeys/{id}` without a
 * token, 401, and the 401 cleared the fresh token and sent the person back to the sign-in. Reproduced in this browser
 * before the fix; Director, on the fix: „Súhlasím“. The server here answers as the real one: no token, 401.
 */
import { expect, test } from "@playwright/test";

import { serveApi } from "./api";
import { registerFixtures, USER } from "./fixtures";

registerFixtures();

const FRESH = "dev618.fresh.token";
const JOURNEY_ID = "6cde1f3b-20ac-406a-9729-65d66e858bb3";
/** What the server answers without signing in — the version the window watches for (above the router). */
const PUBLIC = new Set(["/api/v1/version"]);

test("signing in with a journey in the browser keeps the session", async ({ page }) => {
  await serveApi(page);
  const withoutToken: string[] = [];
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (request.method() === "POST" && path === "/api/v1/auth/login") {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ access_token: FRESH, token_type: "bearer", user: USER }),
      });
      return;
    }
    if (!PUBLIC.has(path) && request.headers()["authorization"] !== `Bearer ${FRESH}`) {
      withoutToken.push(`${request.method()} ${path}`);
      await route.fulfill({ status: 401, contentType: "application/json", body: JSON.stringify({ detail: "Not authenticated" }) });
      return;
    }
    await route.fallback();
  });
  await page.addInitScript((journey: string) => {
    if (window.sessionStorage.getItem("dev618")) return;
    window.sessionStorage.setItem("dev618", "1");
    window.localStorage.setItem("nex-journey", JSON.stringify({ state: { activeId: journey }, version: 0 }));
  }, JOURNEY_ID);

  await page.goto("/login");
  await page.locator('input[type="password"]').fill("heslo");
  await page.locator("input:not([type=password])").first().fill(USER.username);
  await page.locator('button[type="submit"]').click();

  await expect(page).not.toHaveURL(/\/login/);
  await page.waitForTimeout(1000);
  await expect(page, "the sign-in sent the person back to the sign-in").not.toHaveURL(/\/login/);
  expect(await page.evaluate(() => window.localStorage.getItem("nex_studio_token"))).toBe(FRESH);
  expect(withoutToken, "a request went out without the fresh token").toEqual([]);
});
