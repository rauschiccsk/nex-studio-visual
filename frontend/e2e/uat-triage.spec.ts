/**
 * DEV-1331 — after Tester UAT the UAT page and the Sprievodca bar tell, for every card that did not pass, its group, why
 * and the ONE step the person clicks: the new version with the card's ticket, the agent's group to confirm, a card
 * outside the app marked „Vyskúša sa v PROD“ with why. The person always clicks.
 *
 * Director 01.01.2027: „Založím projekt, kokpit pekne vedie ma až do UAT testov. Potom však podľa výsledkov testov ja
 * neviem ako pokračovať. … sprievodca nebude alternatívna voľba ale jediná cesta od založenia verzie až do PROD.“
 */
import { expect, test, type Page, type Route } from "@playwright/test";

import { override, serveApi, type Body } from "./api";
import { DEPLOY_MATRIX, PROJECT, registerFixtures, STORAGE, VERSION } from "./fixtures";

registerFixtures();

type Progress = Body<"/api/v1/customers/{customer_id}/uat-checks", "get">;
type Card = NonNullable<NonNullable<Progress["triage"]>["cards"]>[number];

const DETAIL = "Detail faktúry sa otvorí aj v staršom prehliadači na serveri";
const ISDOC = "Objednávkový kód z ISDOC";
const WHY_MOVED = "PDF z NEX Genesis sa otvára len na serveri zákazníka, UAT ho nemá.";
const JOURNEY_ID = "13311331-1331-4331-8331-133113311331";
const SUMMARY =
  "Po Testerovi UAT u zákazníka Novák s.r.o.: 1 chyba aplikácie, 1 čaká na tvoje potvrdenie. Začni kartou " +
  "„Detail faktúry sa otvorí aj v staršom prehliadači na serveri“: potvrď skupinu, ktorú navrhol agent, alebo vyber inú.";

const GROUPS = [
  { group: 1, label: "Chyba aplikácie" },
  { group: 2, label: "Chýba príprava" },
  { group: 3, label: "Skúška pre človeka" },
  { group: 4, label: "Mimo aplikácie" },
  { group: 5, label: "Chyba NEX Studio Visual" },
];

const ISDOC_CARD: Card = {
  item: ISDOC,
  title: ISDOC,
  version_number: "1.7.1",
  group: 1,
  label: "Chyba aplikácie",
  why: "Tester UAT zistil, že karta nefunguje.",
  decided_by: "rule",
  confirmed: true,
  step: "new_version",
  said: "Založiť novú verziu s tiketom DEV-1234 — chybu opraví.",
  tickets: ["DEV-1234"],
  fault: null,
  may_decide: false,
};

const DETAIL_PROPOSED: Card = {
  item: DETAIL,
  title: DETAIL,
  version_number: "1.7.1",
  group: 4,
  label: "Mimo aplikácie",
  why: "Agent: PDF otvára program na serveri zákazníka, nie aplikácia.",
  decided_by: "agent",
  confirmed: false,
  step: "confirm",
  said: "Agent navrhol skupinu „Mimo aplikácie“ — potvrď ju alebo vyber inú.",
  tickets: [],
  fault: null,
  may_decide: true,
};

const DETAIL_CONFIRMED: Card = {
  ...DETAIL_PROPOSED,
  confirmed: true,
  step: "outside",
  said:
    "Treba rozhodnúť alebo nastaviť u zákazníka. Keď sa karta v UAT vyskúšať nedá, označ ju „Vyskúša sa v PROD“ a " +
    "napíš prečo.",
};

const progress = (cards: Card[], over: Partial<Progress> = {}): Progress => ({
  version_number: "1.7.1",
  items: [DETAIL, ISDOC],
  checks: [
    {
      item: ISDOC,
      status: "broken",
      note: "Pri položke S093276315 objednávkový kód chýba.",
      checked_by: "Tester UAT",
      updated_at: "2026-12-31T10:00:00Z",
      ticket: "DEV-1234",
    },
  ],
  tested: 0,
  total: 2,
  untested: [DETAIL],
  broken: [ISDOC],
  triage: { version_number: "1.7.1", run: "ended", ready: false, summary: SUMMARY, untried: [], groups: GROUPS, cards },
  moved: [],
  ...over,
});

const BEFORE = progress([ISDOC_CARD, DETAIL_PROPOSED]);
const CONFIRMED = progress([ISDOC_CARD, DETAIL_CONFIRMED]);
const MOVED = progress([ISDOC_CARD], {
  items: [ISDOC],
  at_deploy: [DETAIL],
  untested: [],
  total: 1,
  moved: [{ item: DETAIL, reason: WHY_MOVED, moved_by: "Mária Manažérová", moved_at: "2027-01-01T10:00:00Z" }],
});

/** The customer runs 1.7.1 in UAT and has not accepted it yet — the Manažér decides on its cards. */
const NOT_ACCEPTED = override("get", "/api/v1/projects/{slug}/deploy-matrix", {
  ...DEPLOY_MATRIX,
  rows: (DEPLOY_MATRIX.rows ?? []).map((row) =>
    row.uat_version === "1.7.1" ? { ...row, accepted_versions: [], acceptance_refusal: SUMMARY } : row,
  ),
});

/** The UAT checks as a server that remembers: every decision answers the new state and the next read returns it. */
async function serveUatChecks(page: Page): Promise<{ method: string; path: string; body: unknown }[]> {
  const written: { method: string; path: string; body: unknown }[] = [];
  let now = BEFORE;
  await page.route("**/api/v1/customers/*/uat-checks**", async (route: Route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (request.method() !== "GET") {
      written.push({ method: request.method(), path, body: request.postDataJSON() });
      if (path.endsWith("/uat-checks/group")) now = CONFIRMED;
      if (path.endsWith("/uat-checks/to-prod")) now = request.method() === "PUT" ? MOVED : CONFIRMED;
    }
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(now) });
  });
  return written;
}

async function signedIn(page: Page, journey = false) {
  await page.addInitScript(
    ({ storage, journeyId }: { storage: Record<string, unknown>; journeyId: string | null }) => {
      for (const [key, value] of Object.entries(storage)) {
        window.localStorage.setItem(key, typeof value === "string" ? value : JSON.stringify(value));
      }
      if (journeyId) {
        window.localStorage.setItem("nex-journey", JSON.stringify({ state: { activeId: journeyId }, version: 0 }));
      }
    },
    { storage: STORAGE, journeyId: journey ? JOURNEY_ID : null },
  );
}

const cardRow = (page: Page, title: string) =>
  page
    .getByRole("list", { name: /^Karty skúšky verzie / })
    .locator(":scope > li")
    .filter({ hasText: title });

test("the UAT page after Tester UAT shows every card in its group with why and its one step", async ({ page }) => {
  await serveApi(page, [NOT_ACCEPTED]);
  await serveUatChecks(page);
  await signedIn(page);
  await page.goto("/uat");

  await expect(page.getByRole("status", { name: "Po Testerovi UAT" })).toHaveText(SUMMARY);
  const isdoc = cardRow(page, ISDOC);
  await expect(isdoc.getByRole("button", { name: new RegExp(ISDOC) })).toContainText("Chyba aplikácie");
  await expect(cardRow(page, DETAIL).getByRole("button", { name: new RegExp(DETAIL) })).toContainText("Mimo aplikácie");

  await isdoc.getByRole("button", { name: new RegExp(ISDOC) }).click();
  await expect(isdoc.getByText("Tester UAT zistil, že karta nefunguje.", { exact: false })).toBeVisible();
  await expect(isdoc.getByText("Založiť novú verziu s tiketom DEV-1234 — chybu opraví.")).toBeVisible();
  await expect(isdoc.getByRole("link", { name: "Založiť novú verziu" })).toHaveAttribute(
    "href",
    /\/versions\/new\?tickets=DEV-1234$/,
  );
});

test("the Manažér confirms the agent's group, then marks the card „Vyskúša sa v PROD“ with why", async ({ page }) => {
  await serveApi(page, [NOT_ACCEPTED]);
  const written = await serveUatChecks(page);
  await signedIn(page);
  await page.goto("/uat");

  const detail = cardRow(page, DETAIL);
  await detail.getByRole("button", { name: new RegExp(DETAIL) }).click();
  await expect(detail.getByText("Agent navrhol skupinu „Mimo aplikácie“ — potvrď ju alebo vyber inú.")).toBeVisible();
  await detail.getByRole("button", { name: "Potvrdiť" }).click();

  await expect(detail.getByRole("button", { name: "Vyskúša sa v PROD" })).toBeVisible();
  expect(written[0]).toMatchObject({
    method: "PUT",
    body: { version_number: "1.7.1", item: DETAIL, group: null, reason: null },
  });

  await detail.getByRole("button", { name: "Vyskúša sa v PROD" }).click();
  const mark = detail.getByRole("button", { name: "Označiť „Vyskúša sa v PROD“" });
  await expect(mark).toBeDisabled();
  await detail.getByRole("textbox", { name: "Prečo sa karta v UAT vyskúšať nedá" }).fill(WHY_MOVED);
  await mark.click();

  const apart = page.getByRole("list", { name: "Karty skúšané pri nasadení na PROD" });
  await expect(apart).toContainText(DETAIL);
  expect(written.at(-1)).toMatchObject({
    method: "PUT",
    path: expect.stringMatching(/\/uat-checks\/to-prod$/),
    body: { version_number: "1.7.1", item: DETAIL, reason: WHY_MOVED },
  });
  // The card stays open where it went — its why and the way back are in sight.
  await expect(
    apart.getByText(/Vyskúša sa v PROD — PDF z NEX Genesis sa otvára len na serveri zákazníka/),
  ).toBeVisible();
  await expect(apart.getByRole("button", { name: "Vrátiť do UAT" })).toBeVisible();
});

test("the Sprievodca bar says the same sentence and leads to the UAT page", async ({ page }) => {
  await serveApi(page, [
    override("get", "/api/v1/journeys/{journey_id}", {
      id: JOURNEY_ID,
      kind: "change_app",
      title: `Zmena aplikácie ${PROJECT.name}`,
      project_id: PROJECT.id,
      version_id: VERSION.id,
      idea_id: null,
      current: "uat",
      finished: false,
      sentence: SUMMARY,
      waits: "manazer",
      steps: [
        { key: "version", label: "Verzia", state: "done" },
        { key: "uat", label: "UAT", state: "current" },
        { key: "prod", label: "PROD", state: "todo" },
      ],
      // The UAT step is pinned to the UAT page of its project and version (journeys._pinned).
      target: {
        path: "/uat",
        label: "Otvoriť UAT",
        project_slug: PROJECT.slug,
        project_name: PROJECT.name,
        version_id: VERSION.id,
        version_number: VERSION.version_number,
      },
      warnings: [],
    }),
  ]);
  await serveUatChecks(page);
  await signedIn(page, true);
  await page.goto("/");

  const bar = page.getByRole("region", { name: "Sprievodca" });
  await expect(bar).toContainText(SUMMARY);
  await bar.getByRole("button", { name: "Otvoriť UAT" }).click();
  await expect(page).toHaveURL(/\/uat$/);
  await expect(page.getByRole("status", { name: "Po Testerovi UAT" })).toHaveText(SUMMARY);
});
