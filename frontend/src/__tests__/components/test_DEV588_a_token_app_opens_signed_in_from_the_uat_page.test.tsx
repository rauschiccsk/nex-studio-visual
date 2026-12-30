/**
 * DEV-588 — every place on the UAT page that opens an app which signs in by a ticket from NEX Manager (auth_mode
 * „token“) opens it through the cockpit's one launch way (lib/uatLaunch → „Spustiť“): a ticket in the name of who
 * clicked. A plain link lands on the app's „Chýba lístok na spustenie. Otvor aplikáciu z NEX Managera.“
 *
 * Director 01.12.2026, on NEX DualBook 0.2.2 at ICC s.r.o.: „Spustil som Skúška so Sprievodcom potom spustiť v UAT,
 * avšak neotvorí - predpokladám, kvoli tomu že aplikácie ja tokenová, prekontroluj.“ — on the fix: „Súhlasím“.
 * DEV-982 — on the cards of the UAT test, which replaced Sprievodca and the list „Čo otestovať“.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render as rtlRender, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import "@testing-library/jest-dom/vitest";

const { deploy } = vi.hoisted(() => ({
  deploy: {
    getInstallationDrift: vi.fn(() => new Promise(() => {})),
    getDeployMatrix: vi.fn(),
    deployCustomer: vi.fn(),
    acceptCustomerUat: vi.fn(),
    uatLaunch: vi.fn(),
    getDeployProgress: vi.fn(() => Promise.resolve({ bezi: false, krok: null, trva_sekund: 0, krok_trva_sekund: 0 })),
    getUatGuide: vi.fn(),
    getUatChecks: vi.fn(),
    setUatCheck: vi.fn(),
  },
}));
vi.mock("@/services/api/deploy", () => deploy);
vi.mock("@/services/api/customers", () => ({ listCustomers: vi.fn(() => Promise.resolve([])), updateCustomer: vi.fn() }));
vi.mock("@/services/api/versions", () => ({
  getTaskPlan: vi.fn(() => Promise.resolve({ plan: [], epic_count: 0, feat_count: 0, task_count: 0 })),
}));
vi.mock("@/services/api/pipeline", () => ({ postPipelineActionApi: vi.fn() }));
const context = vi.hoisted(() => ({
  selectedProject: { slug: "nex-dualbook", name: "NEX DualBook" },
  setSelectedProject: vi.fn(),
}));
vi.mock("@/store/activeContextStore", () => ({
  useActiveContextStore: (selector: (s: typeof context) => unknown) => selector(context),
}));

import { appTabName } from "@/lib/appTab";
import DeployMatrixPage from "@/components/deploy/DeployMatrixPage";
import { useCockpitUpdatingStore } from "@/pwa/cockpitUpdating";
import { ApiError } from "@/services/api";
import type { DeployMatrix } from "@/types/deploy";

const render = (ui: Parameters<typeof rtlRender>[0]) => rtlRender(ui, { wrapper: MemoryRouter });

const APP = "https://uat-icc-dualbook.isnex.eu";
const LAUNCH = `${APP}/api/v1/launch?lt=vstupenka`;
const SECTIONS = [
  {
    title: "Kľúč pre NEX Finance sa nezadáva",
    screen: "Nastavenia",
    data: null,
    steps: [
      "Otvor aplikáciu https://<adresa-inštalácie> a vráť sa späť.",
      "Stav servera over na `https://<adresa-inštalácie>/api/v1/health`.",
    ],
    expected: ["Stránka https://<adresa-inštalácie>/settings ukáže prepojenia."],
  },
];
const READY = { settings: [], admin_password: false, apps: [], said: [] };

function matrix(authMode: "token" | "password"): DeployMatrix {
  return {
    project_slug: "nex-dualbook",
    auth_mode: authMode,
    verified_versions: ["0.2.2"],
    deployability: { cause: "ok", version_number: null, version_id: null, can_reverify: false },
    can_accept: true,
    can_deploy_prod: true,
    can_deploy: true,
    rows: [
      {
        customer_id: "cust-icc",
        customer_name: "ICC s.r.o.",
        customer_slug: "icc",
        subdomain: "icc",
        uat_missing: READY,
        prod_missing: READY,
        uat_version: "0.2.2",
        prod_version: null,
        uat_last_attempt_failed: false,
        prod_last_attempt_failed: false,
        uat_last_deploy_at: "2026-12-01T21:10:00Z",
        uat_last_deploy_detail: null,
        uat_last_deploy_warnings: [],
        prod_last_deploy_at: null,
        prod_last_deploy_detail: null,
        prod_last_deploy_warnings: [],
        uat_last_deploy_information: [],
        prod_last_deploy_information: [],
        accepted_versions: [],
        uat_versions_to_test: ["0.2.2"],
        uat_older_versions: [],
        prod_older_versions: [],
        uat_url: APP,
        prod_url: null,
      },
    ],
  } as unknown as DeployMatrix;
}

/** The UAT page with the card of the change opened — every place that can open the app. */
async function openTheWholePage(authMode: "token" | "password") {
  deploy.getDeployMatrix.mockResolvedValue(matrix(authMode));
  render(<DeployMatrixPage environment="uat" />);
  const cards = await screen.findByRole("region", { name: "Skúšky verzie 0.2.2" });
  fireEvent.click(await within(cards).findByRole("button", { name: /Kľúč pre NEX Finance sa nezadáva/ }));
  await within(cards).findByText(/Stránka/);
  return cards;
}

/** Plain links into the app itself — everything at its address except its interface under /api/. */
function plainLinksIntoTheApp(): string[] {
  return Array.from(document.querySelectorAll<HTMLAnchorElement>("a[href]"))
    .map((a) => a.getAttribute("href") ?? "")
    .filter((href) => href.startsWith(APP) && !new URL(href).pathname.startsWith("/api/"));
}

const opened = vi.fn();

beforeEach(() => {
  for (const fn of Object.values(deploy)) fn.mockClear();
  deploy.getUatGuide.mockReset().mockResolvedValue({
    source: "guide",
    sections: SECTIONS,
    addresses: [{ customer_id: "cust-icc", placeholder: "<adresa-inštalácie>", url: APP }],
    logins: [],
  });
  // DEV-1124: the cards on the page are the ones the server names to try (``items``).
  const items = SECTIONS.map((s) => s.title);
  deploy.getUatChecks.mockReset().mockResolvedValue({ items, checks: [], total: 1, tested: 0, untested: [], broken: [] });
  deploy.uatLaunch.mockReset().mockResolvedValue({ launch_url: LAUNCH });
  opened.mockReset();
  vi.spyOn(window, "open").mockImplementation((...args) => {
    opened(...args);
    return null;
  });
  window.sessionStorage.clear();
  useCockpitUpdatingStore.setState({ updating: null, answered: true, newerVersion: false });
});

describe("an app that signs in by a ticket from NEX Manager", () => {
  it("the UAT page has no plain link into the app — only its interface under /api/ stays a link", async () => {
    await openTheWholePage("token");

    expect(plainLinksIntoTheApp()).toEqual([]);
    // Not an empty page: the interface address is on it as a plain link, in the card's step.
    const api = Array.from(document.querySelectorAll<HTMLAnchorElement>("a[href]")).filter(
      (a) => a.getAttribute("href") === `${APP}/api/v1/health`,
    );
    expect(api).toHaveLength(1);
  });

  it("„Otvoriť v UAT“ opens the app with a ticket in the name of who clicked", async () => {
    const cards = await openTheWholePage("token");

    fireEvent.click(within(cards).getByRole("button", { name: "Otvoriť NEX DualBook v UAT" }));

    await waitFor(() => expect(opened).toHaveBeenCalledWith(LAUNCH, appTabName(LAUNCH)));
    expect(deploy.uatLaunch).toHaveBeenCalledWith("cust-icc", "nex-dualbook");
  });

  it("every other way into the app on the page opens it with a ticket too — the step and the expected page", async () => {
    const cards = await openTheWholePage("token");
    // the step's address and the expected page on the opened card
    const steps = within(cards).getAllByRole("button", { name: APP });
    const pages = within(cards).getAllByRole("button", { name: `${APP}/settings` });
    expect([steps.length, pages.length]).toEqual([1, 1]);
    const ways = [...steps, ...pages];

    for (const way of ways) {
      deploy.uatLaunch.mockClear();
      opened.mockClear();
      fireEvent.click(way);
      await waitFor(() => expect(opened).toHaveBeenCalledWith(LAUNCH, appTabName(LAUNCH)));
      expect(deploy.uatLaunch).toHaveBeenCalledWith("cust-icc", "nex-dualbook");
    }
  });

  it("when the app cannot be opened, the cards say why, next to the button", async () => {
    const why =
      "NEX Manager tejto aplikácie nepozná meno „zoltan“. Priraď si v ňom prístup (Používatelia), alebo aplikáciu " +
      "otvor z NEX Managera pod menom, ktoré tam máš.";
    deploy.uatLaunch.mockRejectedValue(new ApiError(400, why));
    const cards = await openTheWholePage("token");

    fireEvent.click(within(cards).getByRole("button", { name: "Otvoriť NEX DualBook v UAT" }));

    expect(await within(cards).findByText(why)).toBeInTheDocument();
    expect(opened).not.toHaveBeenCalled();
  });

  it("when a step's address cannot open the app, the cards say why", async () => {
    const why = "Launch kľúč pre UAT nie je nastavený (chýba spárovaný NEX Manager).";
    deploy.uatLaunch.mockRejectedValue(new ApiError(400, why));
    const cards = await openTheWholePage("token");

    fireEvent.click(within(cards).getByRole("button", { name: APP }));

    expect(await within(cards).findByText(why)).toBeInTheDocument();
  });
});

describe("an app that signs in by a password", () => {
  it("keeps plain links — it has its own sign-in page", async () => {
    const cards = await openTheWholePage("password");

    expect(within(cards).getByRole("link", { name: /Otvoriť NEX DualBook v UAT/ })).toHaveAttribute("href", APP);
    expect(plainLinksIntoTheApp()).toContain(`${APP}/settings`);
    expect(deploy.uatLaunch).not.toHaveBeenCalled();
  });
});
