/**
 * DEV-832 — the bar of the Claude subscription's limit in the top bar is four times as long as it was in 5.46.1.
 *
 * DEV-830 drew it 64 px long. The Director, 21.12.2026: „ProgresBar pre token limit sprav 4x dlhšie ako teraz, takto to
 * nie je prehladné.“ Four times as long is measured on the Director's wide screen (1 913 px, width.spec.ts); a narrower
 * screen keeps a shorter bar, and that the top bar with both windows of the limit fits the tablet and the computer, the
 * layout guard (layout.spec.ts) measures.
 */
import { expect, test } from "@playwright/test";

import { serveApi } from "./api";
import { registerFixtures, STORAGE } from "./fixtures";
import { settle } from "./layout";

registerFixtures();

test.use({ viewport: { width: 1920, height: 1080 } });

/** The length of the bar in 5.46.1 (DEV-830), in CSS pixels. */
const LENGTH_IN_5_46_1 = 64;

test("the bar of the subscription's limit is four times as long as in 5.46.1", async ({ page: browser }, info) => {
  test.skip(info.project.name !== "pocitac", "one wide screen is measured once");
  await serveApi(browser, []);
  await browser.addInitScript((storage: Record<string, unknown>) => {
    for (const [key, value] of Object.entries(storage)) {
      window.localStorage.setItem(key, typeof value === "string" ? value : JSON.stringify(value));
    }
  }, STORAGE);
  await browser.goto("/projects");
  await settle(browser);

  for (const window of ["seven_day", "five_hour"]) {
    // The bar is the track the fill is drawn in.
    const track = browser.getByTestId(`usage-${window}`).getByTestId("usage-fill").locator("..");
    const box = await track.boundingBox();
    expect(box, `the bar of ${window} is on the screen`).not.toBeNull();
    expect(box!.width, `the length of the bar of ${window}`).toBe(4 * LENGTH_IN_5_46_1);
  }
});
