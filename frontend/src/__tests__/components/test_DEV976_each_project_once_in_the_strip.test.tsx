/**
 * DEV-976 — the strip „Rozpracované“ shows each project once, at the one step its newest version stands at on its way
 * to PROD, and leads to that step's screen; a change Sprievodca prepares for the project is its step while no build of
 * it waits on the person.
 *
 * 28.12.2026 the Director, NEX Manager 1.12.1 twice in the strip: „projekt nemôže mať súčasne niekoľko stavov, treba to
 * prerobiť tak aby bola absolútne jasné, že projekt v akom stave je, záložka projektu vždy bude zobrazený len raz a
 * z horného pásiku zmizne po nasadení do PROD.“
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import "@testing-library/jest-dom/vitest";

const { getStanding, listJourneys, openVersion } = vi.hoisted(() => ({
  getStanding: vi.fn(),
  listJourneys: vi.fn(),
  openVersion: vi.fn(),
}));
vi.mock("@/services/api/standing", () => ({ getStandingApi: getStanding }));
vi.mock("@/services/api/journeys", () => ({ listJourneysApi: listJourneys }));
vi.mock("@/hooks/useOpenVersionCockpit", () => ({ useOpenVersionCockpit: () => openVersion }));

import OpenVersionsStrip from "@/components/layout/OpenVersionsStrip";
import type { Journey } from "@/services/api/journeys";
import type { OpenVersionStanding, StripTab } from "@/services/api/standing";
import { useActiveContextStore } from "@/store/activeContextStore";
import { useJourneyStore } from "@/store/journeyStore";

function tab(projectId: string, name: string, over: Partial<StripTab>): StripTab {
  return {
    project_id: projectId,
    project_name: name,
    project_slug: name.toLowerCase().replace(/ /g, "-"),
    version_id: `v-${projectId}`,
    version_number: "1.0.0",
    step: "uat_deploy",
    customers_on_uat: 0,
    customers_accepted: 0,
    ...over,
  };
}

function build(status: string): OpenVersionStanding {
  return {
    version_id: "v-sas",
    version_number: "0.1.0",
    stage: "programovanie",
    status,
    tasks_done: 3,
    tasks_total: 12,
    fast_fix: false,
    waits_on_checks: false,
    agreement_running: false,
  };
}

function journey(id: string, projectId: string | null, title: string): Journey {
  return {
    id,
    kind: projectId ? "change_app" : "new_app",
    title,
    steps: [
      { key: "napad", label: "Projektant", state: "done" },
      { key: "zadanie", label: "Zadanie verzie", state: "current" },
    ],
    sentence: "",
    finished: false,
    project_id: projectId,
    version_id: null,
    target: { path: `/journey/${id}`, label: "Otvoriť" },
    warnings: [],
  } as Journey;
}

const MANAGER = tab("p-nm", "NEX Manager", {
  version_number: "1.12.1",
  step: "uat_test",
  customers_on_uat: 5,
  customers_accepted: 2,
});
const ARCHIVE = tab("p-na", "NEX Archive", { version_number: "0.2.2", step: "uat_deploy" });
const WEBSITES = tab("p-nw", "NEX Websites", {
  version_number: "1.3.0",
  step: "prod_deploy",
  customers_on_uat: 1,
  customers_accepted: 1,
  customer_id: "c-icc",
  customer_name: "ICC s.r.o.",
});
const FINANCE = tab("p-fin", "NEX Finance", {
  version_number: "0.7.0",
  step: "uat_test",
  customers_on_uat: 1,
  customer_id: "c-mager",
  customer_name: "MÁGERSTAV s.r.o.",
});
const SHOPPING = tab("p-sas", "Shopping Assistant", { version_number: "0.1.0", step: "build", build: build("awaiting_manazer") });

function shown() {
  render(
    <MemoryRouter initialEntries={["/projects"]}>
      <Routes>
        <Route path="*" element={<OpenVersionsStrip />} />
      </Routes>
      <Routes>
        <Route path="/uat" element={<p>stránka UAT</p>} />
        <Route path="/prod" element={<p>stránka PROD</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

/** The text a person reads beside the project's badge (DEV-718) — the badge's abbreviation left out. */
function withoutBadge(el: Element): string | null {
  const copy = el.cloneNode(true) as Element;
  copy.querySelectorAll("[data-project-badge]").forEach((badge) => badge.remove());
  return copy.textContent;
}

const lines = async () =>
  within(await screen.findByRole("navigation", { name: "Rozpracované verzie" }))
    .getAllByRole("button")
    .map(withoutBadge);

beforeEach(() => {
  getStanding.mockReset();
  listJourneys.mockReset().mockResolvedValue([]);
  openVersion.mockReset();
  window.sessionStorage.clear();
  useActiveContextStore.setState({ selectedProject: null, selectedVersion: null });
  useJourneyStore.setState({ activeId: null });
});

describe("each project once, at its one step (DEV-976)", () => {
  it("says the step of each project in one line, in the order the server gives", async () => {
    getStanding.mockResolvedValue({ projects: [], strip: [MANAGER, ARCHIVE, FINANCE, WEBSITES, SHOPPING] });
    shown();

    expect(await lines()).toEqual([
      "NEX Manager 1.12.1Skúška v UAT · akceptované 2 z 5 zákazníkov",
      "NEX Archive 0.2.2Čaká na nasadenie do UAT",
      "NEX Finance 0.7.0V UAT MÁGERSTAV s.r.o. · čaká na skúšku",
      "NEX Websites 1.3.0Akceptované · čaká na nasadenie do PROD",
      "Shopping Assistant 0.1.0Programovanie · čaká na teba",
    ]);
    expect(screen.getByRole("status")).toHaveTextContent("1 čaká na teba");
  });

  it("a version on UAT at several customers leads to the UAT page without picking one of them", async () => {
    getStanding.mockResolvedValue({ projects: [], strip: [MANAGER] });
    shown();

    fireEvent.click(await screen.findByRole("button", { name: /NEX Manager 1\.12\.1/ }));

    expect(await screen.findByText("stránka UAT")).toBeInTheDocument();
    expect(useActiveContextStore.getState().selectedProject).toMatchObject({ slug: "nex-manager", name: "NEX Manager" });
    expect(window.sessionStorage.getItem("nex-uat-customer:nex-manager")).toBeNull();
  });

  it("one customer's test leads to that customer's cards (DEV-982); an accepted version leads to the PROD page", async () => {
    getStanding.mockResolvedValue({ projects: [], strip: [FINANCE, WEBSITES] });
    shown();

    fireEvent.click(await screen.findByRole("button", { name: /NEX Finance 0\.7\.0/ }));
    expect(await screen.findByText("stránka UAT")).toBeInTheDocument();
    expect(window.sessionStorage.getItem("nex-uat-customer:nex-finance")).toBe("c-mager");

    fireEvent.click(screen.getByRole("button", { name: /NEX Websites 1\.3\.0/ }));
    expect(await screen.findByText("stránka PROD")).toBeInTheDocument();
    expect(openVersion).not.toHaveBeenCalled();
  });

  it("a change Sprievodca prepares is the project's step, once; a build waiting on the person keeps its place", async () => {
    getStanding.mockResolvedValue({ projects: [], strip: [ARCHIVE, SHOPPING] });
    listJourneys.mockResolvedValue([
      journey("j-na", "p-na", "Zmena NEX Archive"),
      journey("j-sas", "p-sas", "Zmena Shopping Assistant"),
      journey("j-new", null, "Pravoslávny kalendár"),
      journey("j-nw", "p-nw", "Zmena NEX Websites"),
    ]);
    shown();

    expect(await lines()).toEqual([
      "NEX ArchiveSprievodca · Zadanie verzie",
      "Shopping Assistant 0.1.0Programovanie · čaká na teba",
      "Pravoslávny kalendárZadanie verzie · rozpracovaný",
      "Zmena NEX WebsitesZadanie verzie · rozpracovaný",
    ]);

    fireEvent.click(screen.getByRole("button", { name: /NEX Archive/ }));
    expect(useJourneyStore.getState().activeId).toBe("j-na");
  });
});
