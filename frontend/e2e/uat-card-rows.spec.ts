/**
 * DEV-994 — a collapsed card of the UAT test is as low as its title: its lines and a thin frame, nothing more, so as many
 * cards as possible fit on the screen. Under a finger it is as high as a touch target must be (24 px, nex-shared tokens:
 * WCAG 2.2 AA, DEV-1102) when its title is lower.
 *
 * 29.12.2026 the Director, the UAT page of NEX Knowledge 1.6.1 at ICC s.r.o.: „Ďalej v zbalenom stave by bolo dobré
 * zúžiť výšku riadku na čo najmenšiu.“
 */
import { expect, test } from "@playwright/test";

import { serveApi } from "./api";
import { registerFixtures, STORAGE } from "./fixtures";
import { settle } from "./layout";

registerFixtures();

/** The frame of a collapsed card around its title: the padding of its button and its border, top and bottom. */
const FRAME_PX = 6;
/** The border of a card, top and bottom, around a button as high as a touch target. */
const BORDER_PX = 2;

test("a collapsed card is as low as its title and a thin frame", async ({ page }) => {
  await serveApi(page, []);
  await page.addInitScript((storage: Record<string, unknown>) => {
    for (const [key, value] of Object.entries(storage)) {
      window.localStorage.setItem(key, typeof value === "string" ? value : JSON.stringify(value));
    }
  }, STORAGE);
  await page.goto("/uat");
  await settle(page);

  const cards = page.getByRole("list", { name: /^Karty skúšky verzie / }).locator(":scope > li");
  await expect(cards).toHaveCount(2);

  const rows = await cards.evaluateAll((items) =>
    items.map((item) => {
      const title = item.querySelector("button span.flex-1") as HTMLElement;
      return {
        text: title.textContent,
        row: item.getBoundingClientRect().height,
        title: title.getBoundingClientRect().height,
        target: parseFloat(getComputedStyle(item.querySelector("button")!).minHeight) || 0,
      };
    }),
  );
  for (const row of rows) {
    const lowest = Math.max(row.title + FRAME_PX, row.target + BORDER_PX);
    expect(row.row, `„${row.text}“ is as low as its title`).toBeLessThanOrEqual(lowest + 0.5);
  }
});
