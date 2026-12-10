/**
 * DEV-378 — „Inštalácie“: every installation the cockpit deployed, by customer, UAT and PROD side by side.
 *
 * 13.11.2026 the Director lost track of many alike icons (NEX Manager for ICC and MÁGERSTAV, each on UAT and PROD) and
 * asked for something that stays clear with 50+ customers. On the page as explained: „Súhlasím, ideme to robiť.“
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import "@testing-library/jest-dom/vitest";

const { listInstallationsApi, getInstallationStatusApi } = vi.hoisted(() => ({
  listInstallationsApi: vi.fn(),
  getInstallationStatusApi: vi.fn(),
}));
vi.mock("@/services/api/installations", () => ({ listInstallationsApi, getInstallationStatusApi }));
const { uatLaunch } = vi.hoisted(() => ({ uatLaunch: vi.fn() }));
vi.mock("@/services/api/deploy", () => ({ uatLaunch }));

import { appTabName } from "@/lib/appTab";
import InstallationsPage from "@/pages/InstallationsPage";
import { SETTINGS } from "@/config/settings";
import { useActiveContextStore } from "@/store/activeContextStore";

/** The text a person reads beside the project's badge (DEV-718) — the badge's abbreviation left out. */
function withoutBadge(el: Element | undefined | null): string | undefined {
  if (!el) return undefined;
  const copy = el.cloneNode(true) as Element;
  copy.querySelectorAll("[data-project-badge]").forEach((badge) => badge.remove());
  return copy.textContent ?? undefined;
}


const env = (version: string, url: string, extra = {}) => ({
  version,
  url,
  links: [],
  last_attempt_failed: false,
  opens: "link",
  ...extra,
});

const GROUPS = [
  {
    key: "icc",
    name: "ICC s.r.o.",
    apps: [
      {
        customer_id: "c-icc-nm",
        project_slug: "nex-manager",
        project_name: "NEX Manager",
        uat: env("1.6.0", "https://uat-icc-manager.isnex.eu"),
        prod: env("1.6.0", "https://icc-manager.icc.sk"),
      },
      {
        customer_id: "c-icc-lw",
        project_slug: "nex-legal-watch",
        project_name: "NEX Legal Watch",
        uat: env("0.1.0", "https://uat-icc-legal-watch.isnex.eu", { last_attempt_failed: true }),
        prod: null,
      },
    ],
  },
  {
    key: "mager",
    name: "MÁGERSTAV s.r.o.",
    apps: [
      {
        customer_id: "c-mager-nm",
        project_slug: "nex-manager",
        project_name: "NEX Manager",
        uat: env("1.6.0", "https://uat-mager-manager.isnex.eu"),
        prod: env("1.6.0", "https://mager-manager.icc.sk", {
          links: [
            { label: "Administrácia", url: "https://mager-manager.icc.sk" },
            { label: "Web", url: "https://mager-manager-web.icc.sk" },
          ],
        }),
      },
    ],
  },
];

function renderPage() {
  return render(
    <MemoryRouter initialEntries={["/instalacie"]}>
      <Routes>
        <Route path="/instalacie" element={<InstallationsPage />} />
        <Route path="/uat" element={<p>Stránka UAT</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

function section(name: string): HTMLElement {
  return screen.getByRole("region", { name });
}

beforeEach(() => {
  listInstallationsApi.mockReset();
  getInstallationStatusApi.mockReset();
  listInstallationsApi.mockResolvedValue(GROUPS);
  getInstallationStatusApi.mockResolvedValue({ state: "up", version: "1.6.0", detail: "" });
  useActiveContextStore.getState().setSelectedProject(null);
});

describe("Inštalácie (DEV-378)", () => {
  it("shows every customer with its apps, UAT and PROD side by side, and a dash where nothing is deployed", async () => {
    renderPage();

    const icc = await screen.findByRole("region", { name: "ICC s.r.o." });
    expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)).toEqual([
      "ICC s.r.o.",
      "MÁGERSTAV s.r.o.",
    ]);
    const rows = within(icc).getAllByRole("row").slice(1);
    expect(rows.map((r) => withoutBadge(within(r).getAllByRole("cell")[0]))).toEqual(["NEX Manager", "NEX Legal Watch"]);
    const legalWatch = rows[1]!;
    expect(within(legalWatch).getByText("— ešte nenasadené")).toBeInTheDocument();
    expect(within(legalWatch).getByText("posledný pokus o nasadenie zlyhal")).toBeInTheDocument();
  });

  it("„Otvoriť“ opens the installation in a new window — every frontend of a Web project by its own name", async () => {
    renderPage();
    await screen.findByRole("region", { name: "ICC s.r.o." });

    const open = within(section("ICC s.r.o.")).getAllByRole("link", { name: "Otvoriť" })[0];
    expect(open).toHaveAttribute("href", "https://uat-icc-manager.isnex.eu");
    // DEV-702: in the app's own tab — a second opening reuses it.
    expect(open).toHaveAttribute("target", appTabName("https://uat-icc-manager.isnex.eu"));
    const mager = section("MÁGERSTAV s.r.o.");
    expect(within(mager).getByRole("link", { name: "Otvoriť: Web" })).toHaveAttribute(
      "href",
      "https://mager-manager-web.icc.sk",
    );
  });

  it.each([
    [{ state: "up", version: "1.6.0", detail: "" }, "● beží"],
    [{ state: "answers", version: null, detail: "aplikácia odpovedá, stav nehlási" }, "◐ odpovedá"],
    [{ state: "down", version: null, detail: "certifikát nie je platný" }, "○ neodpovedá"],
  ])("says what the installation answered: %o", async (answer, text) => {
    getInstallationStatusApi.mockResolvedValue(answer);
    renderPage();

    await waitFor(() => expect(screen.getAllByText(text).length).toBe(5));
  });

  it("a reason the installation does not answer goes under it, not between the state and „Otvoriť“", async () => {
    getInstallationStatusApi.mockResolvedValue({ state: "down", version: null, detail: "certifikát nie je platný" });
    renderPage();

    await waitFor(() => expect(screen.getAllByText("certifikát nie je platný")).toHaveLength(5));
    expect(screen.queryByText(/neodpovedá — /)).toBeNull();
  });

  // DEV-382: 14.11.2026 the Director, with a picture: „aby obrazovka nebola tak porozhadzovaná“ — each customer's
  // table split its columns by its own content, so UAT started at a different place for every customer.
  it.each([["all"], ["prod"]])("every customer's table has the same columns, also with the filter %s", async (filter) => {
    renderPage();
    await screen.findByRole("region", { name: "ICC s.r.o." });
    fireEvent.change(screen.getByLabelText(/Prostredie/), { target: { value: filter } });

    const tables = screen.getAllByRole("table");
    expect(tables.length).toBe(2);
    const widths = tables.map((t) => [...t.querySelectorAll("col")].map((c) => c.style.width));
    // DEV-659: PROD brings its own column „Server“ (10 %).
    expect(widths[0]).toEqual(filter === "all" ? ["22%", "34%", "34%", "10%"] : ["22%", "68%", "10%"]);
    expect(widths.every((w) => JSON.stringify(w) === JSON.stringify(widths[0]))).toBe(true);
    expect(tables.every((t) => t.classList.contains("table-fixed"))).toBe(true);
  });

  it("asks the installations a few at a time, never all at once", async () => {
    let inFlight = 0;
    let most = 0;
    const waiting: (() => void)[] = [];
    getInstallationStatusApi.mockImplementation(
      () =>
        new Promise((resolve) => {
          inFlight += 1;
          most = Math.max(most, inFlight);
          waiting.push(() => {
            inFlight -= 1;
            resolve({ state: "up", version: null, detail: "" });
          });
        }),
    );
    renderPage();
    await screen.findByRole("region", { name: "ICC s.r.o." });

    while (getInstallationStatusApi.mock.calls.length < 5 || waiting.length) {
      await waitFor(() => expect(waiting.length).toBeGreaterThan(0));
      await act(async () => waiting.shift()!());
    }
    expect(getInstallationStatusApi.mock.calls.map((c) => c.join(":")).sort()).toEqual(
      ["c-icc-lw:uat", "c-icc-nm:prod", "c-icc-nm:uat", "c-mager-nm:prod", "c-mager-nm:uat"],
    );
    expect(most).toBe(SETTINGS.INSTALLATION_STATUS_CONCURRENCY);
  });

  it("the search finds a customer without its accents, and an app by its name", async () => {
    renderPage();
    await screen.findByRole("region", { name: "ICC s.r.o." });

    fireEvent.change(screen.getByLabelText("Hľadať zákazníka alebo aplikáciu"), { target: { value: "mager" } });
    expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)).toEqual(["MÁGERSTAV s.r.o."]);

    fireEvent.change(screen.getByLabelText("Hľadať zákazníka alebo aplikáciu"), { target: { value: "legal" } });
    expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)).toEqual(["ICC s.r.o."]);
    expect(within(section("ICC s.r.o.")).getAllByRole("row")).toHaveLength(2);
  });

  it("the environment filter keeps only that column and the apps deployed there; the app filter one app", async () => {
    renderPage();
    await screen.findByRole("region", { name: "ICC s.r.o." });

    fireEvent.change(screen.getByLabelText(/Prostredie/), { target: { value: "prod" } });
    const icc = section("ICC s.r.o.");
    expect(within(icc).getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Aplikácia", "PROD", "Server"]);
    expect(within(icc).queryByText("NEX Legal Watch")).toBeNull();

    fireEvent.change(screen.getByLabelText(/Prostredie/), { target: { value: "all" } });
    fireEvent.change(screen.getByLabelText(/Aplikácia/), { target: { value: "NEX Legal Watch" } });
    expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)).toEqual(["ICC s.r.o."]);
  });

  it("the app's name leads to its deploy page, with its project pinned", async () => {
    renderPage();
    await screen.findByRole("region", { name: "ICC s.r.o." });

    fireEvent.click(within(section("MÁGERSTAV s.r.o.")).getByRole("button", { name: "NEX Manager" }));

    expect(await screen.findByText("Stránka UAT")).toBeInTheDocument();
    expect(useActiveContextStore.getState().selectedProject).toEqual({ slug: "nex-manager", name: "NEX Manager" });
  });

  it("says so when the cockpit has deployed nothing yet", async () => {
    listInstallationsApi.mockResolvedValue([]);
    renderPage();

    expect(await screen.findByText("NEX Studio Visual zatiaľ nenasadilo žiadnu inštaláciu.")).toBeInTheDocument();
  });
});

describe("„Otvoriť“ the way the app is really started (DEV-391)", () => {
  const TOKEN_APPS = [
    {
      key: "icc",
      name: "ICC s.r.o.",
      apps: [
        {
          customer_id: "c-icc-inbox",
          project_slug: "nex-inbox",
          project_name: "NEX Inbox",
          uat: env("1.11.0", "https://uat-icc-inbox.isnex.eu", { opens: "uat_launch" }),
          prod: env("1.10.3", "https://icc-inbox.icc.sk", { opens: "manager", manager_url: "https://icc-manager.icc.sk" }),
        },
      ],
    },
    {
      key: "skit",
      name: "SKIT o.z.",
      apps: [
        {
          customer_id: "c-skit-typikon",
          project_slug: "orthodox-typikon",
          project_name: "Orthodox Typikon",
          uat: null,
          prod: env("0.1.0", "https://skit-typikon.icc.sk", { opens: "manager", manager_url: null }),
        },
      ],
    },
  ];

  beforeEach(() => {
    listInstallationsApi.mockResolvedValue(TOKEN_APPS);
    uatLaunch.mockReset();
  });

  it("⚠️ a token app opens in UAT signed in — through the launch ticket, not by its bare address", async () => {
    uatLaunch.mockResolvedValue({ launch_url: "https://uat-icc-inbox.isnex.eu/api/v1/launch?lt=listok" });
    const opened = vi.spyOn(window, "open").mockReturnValue(null);
    try {
      renderPage();
      const row = within(await screen.findByRole("region", { name: "ICC s.r.o." })).getAllByRole("row")[1]!;

      fireEvent.click(within(row).getByRole("button", { name: "Otvoriť" }));

      await waitFor(() =>
        expect(opened).toHaveBeenCalledWith(
          "https://uat-icc-inbox.isnex.eu/api/v1/launch?lt=listok",
          appTabName("https://uat-icc-inbox.isnex.eu"),
        ),
      );
      expect(uatLaunch).toHaveBeenCalledWith("c-icc-inbox", "nex-inbox");
      expect(within(row).queryByRole("link", { name: "Otvoriť" })).toBeNull();
    } finally {
      opened.mockRestore();
    }
  });

  it("says why a token app did not open in UAT, in the backend's own sentence", async () => {
    const { ApiError } = await import("@/services/api");
    uatLaunch.mockRejectedValue(
      new ApiError(400, "NEX Manager tejto aplikácie nepozná meno „zoltan“. Priraď si v ňom prístup (Používatelia)."),
    );
    renderPage();
    const row = within(await screen.findByRole("region", { name: "ICC s.r.o." })).getAllByRole("row")[1]!;

    fireEvent.click(within(row).getByRole("button", { name: "Otvoriť" }));

    expect(
      await within(row).findByText("NEX Manager tejto aplikácie nepozná meno „zoltan“. Priraď si v ňom prístup (Používatelia)."),
    ).toBeInTheDocument();
  });

  it("⚠️ a live token app opens from the customer's NEX Manager, and says so where there is none", async () => {
    renderPage();
    const icc = within(await screen.findByRole("region", { name: "ICC s.r.o." })).getAllByRole("row")[1]!;

    const manager = within(icc).getByRole("link", { name: "Otvoriť v NEX Manageri" });
    expect([manager.getAttribute("href"), manager.getAttribute("target")]).toEqual([
      "https://icc-manager.icc.sk",
      appTabName("https://icc-manager.icc.sk"),
    ]);
    expect(within(icc).queryByRole("link", { name: "Otvoriť" })).toBeNull();
    const skit = within(section("SKIT o.z.")).getAllByRole("row")[1]!;
    expect(within(skit).getByText("spúšťa sa z NEX Managera zákazníka")).toBeInTheDocument();
    expect(within(skit).queryByRole("link")).toBeNull();
  });
});

