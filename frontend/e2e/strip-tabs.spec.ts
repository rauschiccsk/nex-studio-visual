/**
 * DEV-996 — the strip of open projects has no heading, and a tab's second line wraps into two lines at most, as wide as
 * the project's name or 12rem — so as many projects as possible fit on the screen.
 *
 * 29.12.2026 the Director: „V hornom pásiku kde sú zobrazené rozpracované projekty zbytočne máme roztiahnuté záložky,
 * radšej dajme ten popis do dvoch riadkov aby som mal na obrazovke zobrazené čo najviac projektov. Okrem toho dáme preč
 * slovo "ROZROBENO", už každý pochopil čo sú tie záložky takže zbytočne berie miesto.“
 */
import { expect, test } from "@playwright/test";

import { override, serveApi } from "./api";
import { registerFixtures, STORAGE } from "./fixtures";
import { settle } from "./layout";

registerFixtures();

/** The longest second lines a tab says: a customer with a long name, at a UAT test (the screenshot of 29.12.2026). */
const TABS = [
  ["Orthodox Register", "0.3.0", "Michalovsko-košická pravoslávna eparchia", null],
  ["NEX Finance", "0.7.0", "MÁGERSTAV s.r.o.", 66],
  ["SA", "0.1.0", "ICC s.r.o.", 31],
].map(([name, version, customer, tested], i) => ({
  project_id: `aaaaaaaa-aaaa-4aaa-8aaa-00000000000${i}`,
  project_name: name as string,
  project_slug: (name as string).toLowerCase().replace(/ /g, "-"),
  version_id: `bbbbbbbb-bbbb-4bbb-8bbb-00000000000${i}`,
  version_number: version as string,
  step: "uat_test" as const,
  customer_id: `cccccccc-cccc-4ccc-8ccc-00000000000${i}`,
  customer_name: customer as string,
  tested: tested as number | null,
  total: tested == null ? null : 69,
  customers_on_uat: 1,
  customers_accepted: 0,
}));

test("a tab of the strip is as wide as its name or 12rem, its second line two lines at most", async ({ page }) => {
  await serveApi(page, [override("get", "/api/v1/standing", { projects: [], strip: TABS })]);
  await page.addInitScript((storage: Record<string, unknown>) => {
    for (const [key, value] of Object.entries(storage)) {
      window.localStorage.setItem(key, typeof value === "string" ? value : JSON.stringify(value));
    }
  }, STORAGE);
  await page.goto("/");
  await settle(page);

  const strip = page.getByRole("navigation", { name: "Rozpracované verzie" });
  await expect(strip.getByRole("button")).toHaveCount(TABS.length);
  await expect(strip, "the strip has no heading").not.toContainText("Rozpracované");

  const tabs = await strip.getByRole("button").evaluateAll((buttons) =>
    buttons.map((button) => {
      const [name, line] = Array.from(button.querySelectorAll(":scope > span:last-child > span")) as HTMLElement[];
      const height = parseFloat(getComputedStyle(line!).lineHeight);
      return {
        name: name!.getBoundingClientRect().width,
        line: line!.getBoundingClientRect().width,
        lines: Math.round(line!.getBoundingClientRect().height / height),
        title: line!.title,
        text: line!.textContent,
      };
    }),
  );
  const rem = await page.evaluate(() => parseFloat(getComputedStyle(document.documentElement).fontSize));
  for (const tab of tabs) {
    expect(tab.lines, `„${tab.text}“ in two lines at most`).toBeLessThanOrEqual(2);
    expect(tab.line, `„${tab.text}“ as wide as its name or 12rem`).toBeLessThanOrEqual(Math.max(tab.name, 12 * rem) + 1);
    expect(tab.title, "the whole sentence on hover").toBe(tab.text);
  }
  expect(tabs.map((tab) => tab.lines)).toContain(2);
});
