/**
 * DEV-1102 — on a touch screen the rows are as low as on a computer: a tab of the left panel 26 px, a collapsed card of
 * the UAT test as low as its title and a thin frame. A control under a finger is at least 24 px (nex-shared tokens,
 * WCAG 2.2 AA), no longer 44 px.
 *
 * 30.12.2026 the Director: „Na PC to funguje ale na mobilných zariadeniach zostali roztiahnuté riadky“ — on the proposal
 * of 24 px: „Súhlasím“.
 */
import { expect, test, type Page } from "@playwright/test";

import { serveApi } from "./api";
import { registerFixtures, STORAGE } from "./fixtures";
import { settle } from "./layout";

registerFixtures();

/** A tab of the left panel in NEX Studio Visual — a dense sidebar with compact rows (nex-shared DEV-318). */
const TAB_PX = 26;
/** The frame of a collapsed card around its title: the padding of its button and its border, top and bottom. */
const FRAME_PX = 6;

async function open(page: Page, url: string) {
  await serveApi(page, []);
  await page.addInitScript((storage: Record<string, unknown>) => {
    for (const [key, value] of Object.entries(storage)) {
      window.localStorage.setItem(key, typeof value === "string" ? value : JSON.stringify(value));
    }
  }, STORAGE);
  await page.goto(url);
  await settle(page);
}

test.beforeEach(() => {
  test.skip(test.info().project.name === "pocitac", "a touch screen — the phone and the tablet");
});

test("the browser is a touch screen here — the rule for a finger applies", async ({ page }) => {
  await open(page, "/riadiace-centrum");
  expect(await page.evaluate(() => window.matchMedia("(pointer: coarse)").matches)).toBe(true);
});

test("a tab of the left panel is as low under a finger as on a computer", async ({ page }) => {
  await open(page, "/riadiace-centrum");
  await page.getByRole("button", { name: "Ponuka" }).click();
  const tabs = await page.locator("aside nav").evaluate((nav) =>
    [...nav.querySelectorAll(":scope > button, :scope > a")].map((tab) => ({
      text: (tab.textContent ?? "").trim(),
      height: tab.getBoundingClientRect().height,
      least: getComputedStyle(tab).minHeight,
    })),
  );
  expect(tabs.length).toBeGreaterThan(10);
  for (const tab of tabs) {
    expect(tab.height, `„${tab.text}“ is ${TAB_PX} px high`).toBeCloseTo(TAB_PX, 0);
    if (tab.least !== "0px" && tab.least !== "auto") expect(tab.least).toBe("24px");
  }
});

test("a collapsed card of the UAT test is as low under a finger as its title and a thin frame", async ({ page }) => {
  await open(page, "/uat");
  const cards = page.getByRole("list", { name: /^Karty skúšky verzie / }).locator(":scope > li");
  await expect(cards).toHaveCount(2);
  const rows = await cards.evaluateAll((items) =>
    items.map((item) => {
      const title = item.querySelector("button span.flex-1") as HTMLElement;
      return {
        text: title.textContent,
        row: item.getBoundingClientRect().height,
        title: title.getBoundingClientRect().height,
      };
    }),
  );
  for (const row of rows) {
    expect(row.row, `„${row.text}“ is as low as its title`).toBeLessThanOrEqual(row.title + FRAME_PX + 0.5);
  }
});
