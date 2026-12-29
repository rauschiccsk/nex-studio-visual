/**
 * DEV-1038 — the strip „Rozpracované“ and the board of Projekty show what happens to a project as two signs: the icon of
 * the step and, beside it, whose turn it is (an agent works — Tester UAT too —, the person, someone else, stopped,
 * paused); no coloured dot. Each sign says itself in words.
 *
 * 29.12.2026 the Director: „Hore na lište máme označené jednotlivé aplikácie s farebnou bodkou, a toto neodzrkadluje mi
 * čo sa deje s projektom. Chcel by som aby sme na to používali radšej rôzne ikonky z ktorého je jednoznačne jasné čo
 * presne sa deje s daným projektom, plus nejaký znak ak agent pracuje a nejaký znak keď čaká.“
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import "@testing-library/jest-dom/vitest";

const { getStanding } = vi.hoisted(() => ({ getStanding: vi.fn() }));
vi.mock("@/services/api/standing", () => ({ getStandingApi: getStanding }));
vi.mock("@/services/api/journeys", () => ({ listJourneysApi: vi.fn(() => Promise.resolve([])) }));
vi.mock("@/hooks/useOpenVersionCockpit", () => ({ useOpenVersionCockpit: () => vi.fn() }));

import ProjectSigns from "@/components/project/ProjectSigns";
import OpenVersionsStrip from "@/components/layout/OpenVersionsStrip";
import { STEP_SIGNS } from "@/lib/projectSigns";
import { tabStep, tabTurn } from "@/lib/stripTab";
import type { StripTab } from "@/services/api/standing";

let n = 0;
function tab(over: Partial<StripTab>): StripTab {
  n += 1;
  return {
    project_id: `p${n}`,
    project_name: `Projekt ${n}`,
    project_slug: `projekt-${n}`,
    version_id: `v${n}`,
    version_number: "1.0.0",
    step: "build",
    customers_on_uat: 0,
    customers_accepted: 0,
    ...over,
  } as StripTab;
}

function build(stage: string, status: string, over: Record<string, unknown> = {}): StripTab {
  return tab({
    build: {
      version_id: `b${n}`,
      version_number: "1.0.0",
      stage,
      status,
      tasks_done: 0,
      tasks_total: 0,
      fast_fix: false,
      ...over,
    } as StripTab["build"],
  });
}

const WORKING = build("programovanie", "agent_working");
const ON_GITHUB = build("verifikacia", "agent_working", { waits_on_checks: true });
const ON_PERSON = build("vizual", "awaiting_manazer");
const STOPPED = build("priprava", "blocked");
const PAUSED = build("navrh", "paused");
const TO_UAT = tab({ step: "uat_deploy" });
const SKUSAC_WORKS = tab({ step: "uat_test", customers_on_uat: 1, customer_name: "MÁGERSTAV s.r.o.", skusac: "running" });
const SKUSAC_IN_LINE = tab({ step: "uat_test", customers_on_uat: 1, customer_name: "ICC s.r.o.", skusac: "queued" });
const TESTED_BY_PEOPLE = tab({ step: "uat_test", customers_on_uat: 1, customer_name: "TIBOR" });
const TO_PROD = tab({ step: "prod_deploy", customers_on_uat: 2, customers_accepted: 2 });
const ALL = [WORKING, ON_GITHUB, ON_PERSON, STOPPED, PAUSED, TO_UAT, SKUSAC_WORKS, SKUSAC_IN_LINE, TESTED_BY_PEOPLE, TO_PROD];

/** Each tab's two signs as a person reads them on hover: the step, then whose turn. */
function signs(): string[][] {
  return Array.from(document.querySelectorAll("nav button")).map((chip) =>
    Array.from(chip.querySelectorAll('[role="img"]')).map((sign) => sign.getAttribute("title") ?? ""),
  );
}

beforeEach(() => getStanding.mockReset());

describe("the strip says the step and whose turn it is (DEV-1038)", () => {
  it("each tab: the icon of its step and the sign of whose turn, both in words — no coloured dot", async () => {
    getStanding.mockResolvedValue({ projects: [], strip: ALL });

    render(
      <MemoryRouter>
        <OpenVersionsStrip />
      </MemoryRouter>,
    );

    await waitFor(() => expect(signs()).toHaveLength(ALL.length));
    expect(signs()).toEqual([
      ["Programovanie", "agent pracuje"],
      ["Verifikácia", "čaká na GitHub"],
      ["Vizuál", "čaká na teba"],
      ["Príprava", "zastavená"],
      ["Návrh", "pozastavená"],
      ["Nasadenie do UAT", "čaká na teba"],
      ["Skúška v UAT", "pracuje Tester UAT"],
      ["Skúška v UAT", "Tester UAT čaká v rade"],
      ["Skúška v UAT", "čaká na teba"],
      ["Nasadenie do PROD", "čaká na teba"],
    ]);
    expect(document.querySelectorAll("nav .rounded-full.h-2\\.5, nav .rounded-full.h-2")).toHaveLength(0);
    // the counter stays: only builds that wait on the person (DEV-537)
    expect(screen.getByRole("status")).toHaveTextContent("2 čaká na teba");
  });

  it("an agent at work spins — Tester UAT too; only the turn has a colour", async () => {
    getStanding.mockResolvedValue({ projects: [], strip: [WORKING, SKUSAC_WORKS, ON_PERSON] });

    render(
      <MemoryRouter>
        <OpenVersionsStrip />
      </MemoryRouter>,
    );

    await waitFor(() => expect(signs()).toHaveLength(3));
    const turns = Array.from(document.querySelectorAll("[data-turn]"));
    expect(turns.map((t) => [t.getAttribute("data-turn"), !!t.querySelector(".animate-spin")])).toEqual([
      ["working", true],
      ["working", true],
      ["person", false],
    ]);
    expect(turns[2]!.className).toContain("--color-status-warning");
    expect(document.querySelector("[data-step]")!.className).not.toMatch(/--color-status/);
  });
});

describe("one table of signs (DEV-1038)", () => {
  it("every step of the way to PROD has its own icon", () => {
    const icons = Object.values(STEP_SIGNS).map((sign) => sign.Icon);
    expect(Object.keys(STEP_SIGNS)).toEqual([
      "priprava",
      "navrh",
      "vizual",
      "programovanie",
      "verifikacia",
      "uat_deploy",
      "uat_test",
      "prod_deploy",
    ]);
    expect(new Set(icons).size).toBe(icons.length);
  });

  it("the tab's step and turn come from its build while it is built, else from the step after it", () => {
    expect([tabStep(WORKING), tabTurn(WORKING)]).toEqual(["programovanie", { label: "agent pracuje", turn: "working" }]);
    expect([tabStep(TO_UAT), tabTurn(TO_UAT)]).toEqual(["uat_deploy", { label: "čaká na teba", turn: "person" }]);
  });

  it("the board of Projekty draws the same signs", () => {
    render(<ProjectSigns step="vizual" turn="archived" turnLabel="stojí v archíve" />);

    expect(screen.getByRole("img", { name: "Vizuál" })).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "stojí v archíve" })).toBeInTheDocument();
  });
});
