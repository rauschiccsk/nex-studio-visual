/**
 * DEV-566 — the strips above a screen (Rozpracované, the bar of Sprievodca) take their height and the page the rest:
 * the shell's <main> never scrolls as a whole, so a page as tall as the window keeps its bottom — the composer of the
 * Riadiace centrum and of the Projektant — on the screen. A long page scrolls inside its own area.
 *
 * 30.11.2026 NEX DualBook 0.2.0 with the journey „Nový projekt“ followed: the bottom of the Riadiace centrum
 * („Schváliť vizuál“, the composer) was below the window. The layout guard (layout.spec.ts) never had a journey
 * followed, and a page pushed down inside a scrolling <main> breaks none of its rules. Director: „…nevidno dole editor
 * chatu - v riadiacom cetre a aj v Projektante.“
 */
import { expect, test } from "@playwright/test";

import { override, serveApi } from "./api";
import { PROJECT, registerFixtures, STORAGE, VERSION } from "./fixtures";
import { settle } from "./layout";
import { pages } from "./routes";

registerFixtures();

const KEYS = ["napad", "aplikacia", "priprava", "navrh", "vizual", "programovanie", "verifikacia", "uat", "prod"];
const LABELS = ["Projektant", "Projekt", "Príprava", "Návrh", "Vizuál", "Programovanie", "Verifikácia", "UAT", "PROD"];

/** A journey of the pinned project at its Vizuál, with a long sentence — the bar as tall as it gets. */
const JOURNEY = {
  id: "77777777-7777-4777-8777-777777777777",
  kind: "new_app",
  title: "NEX Inbox pre MÁGERSTAV s dlhým menom",
  steps: KEYS.map((key, i) => ({ key, label: LABELS[i]!, state: i < 4 ? "done" : i === 4 ? "current" : "next" })),
  current: "vizual",
  sentence: "Prezri si vizuál v náhľade, prejdi zoznam toho, čo treba skontrolovať, a keď všetko sedí, schváľ ho.",
  waits: "manazer",
  target: {
    path: "/riadiace-centrum",
    label: "Otvoriť Riadiace centrum",
    project_slug: PROJECT.slug,
    project_name: PROJECT.name,
    version_id: VERSION.id,
    version_number: VERSION.version_number,
  },
  finished: false,
  idea_id: null,
  project_id: PROJECT.id,
  version_id: VERSION.id,
  warnings: [],
};

const WITH_JOURNEY = [
  override("get", "/api/v1/journeys", [JOURNEY]),
  override("get", "/api/v1/journeys/{journey_id}", JOURNEY),
];

for (const page of pages().filter((p) => p.signedIn)) {
  test(`${page.pattern} keeps its bottom on the screen under the strips`, async ({ page: browser }) => {
    await serveApi(browser, WITH_JOURNEY);
    await browser.addInitScript(
      (storage: Record<string, unknown>) => {
        for (const [key, value] of Object.entries(storage)) {
          window.localStorage.setItem(key, typeof value === "string" ? value : JSON.stringify(value));
        }
      },
      { ...STORAGE, "nex-journey": { state: { activeId: JOURNEY.id }, version: 0 } },
    );
    await browser.goto(page.url);
    await settle(browser);

    await expect(browser.getByRole("region", { name: "Sprievodca" }), "the bar of Sprievodca is above the page").toBeVisible();
    await expect(browser.getByRole("navigation", { name: "Rozpracované verzie" })).toBeVisible();
    const main = await browser.evaluate(() => {
      const el = document.querySelector("main");
      return el ? { scroll: el.scrollHeight, client: el.clientHeight } : null;
    });
    expect(main, "the shell has its <main>").not.toBeNull();
    expect(main!.scroll, "the shell's <main> scrolls — the strips pushed the page's bottom out of the window").toBeLessThanOrEqual(
      main!.client + 1,
    );
  });
}
