/**
 * DEV-1104 — while the Staviteľ and Poradca agree on where the build stopped, the screens show two agents conferring,
 * not a red cross, and do not count the build in „čaká na teba“; the red cross stays for a real stop.
 *
 * 30.12.2026, NEX DualBook 0.8.3 in Príprava, the Director: „momentálne v projekte ide komunikácia agentov ale na hornej
 * lište je červený krížik, čo je také vystrašujúce a zmätúce, prosím zmeniť ikonu počas takej komunikácie na niečo, čo
 * hovorí o tom že agenti komunikujú“. The build stood `blocked` while the agreement (DEV-540) answered the Staviteľ —
 * the strip said „zastavená“ and counted it, Riadiace centrum said „Agent sa pýta“ in red.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render as rtlRender, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import type { ReactElement } from "react";
import "@testing-library/jest-dom/vitest";

const { getStanding } = vi.hoisted(() => ({ getStanding: vi.fn() }));
vi.mock("@/services/api/standing", () => ({ getStandingApi: getStanding }));
vi.mock("@/services/api/journeys", () => ({ listJourneysApi: vi.fn(() => Promise.resolve([])) }));
vi.mock("@/hooks/useOpenVersionCockpit", () => ({ useOpenVersionCockpit: () => vi.fn() }));

import HonestStatusStrip from "@/components/controlCenter/HonestStatusStrip";
import { nextWords, turnWords } from "@/components/dashboard/standingWords";
import OpenVersionsStrip from "@/components/layout/OpenVersionsStrip";
import { lightOf, waitsOnPerson } from "@/lib/buildLight";
import { waitingOnMe } from "@/lib/projectBoard";
import { TURN_SIGNS } from "@/lib/projectSigns";
import type { PipelineState } from "@/services/api/pipeline";
import type { BoardCard } from "@/services/api/projectBoard";
import type { OpenVersionStanding, StripTab } from "@/services/api/standing";

const CONFERRING = "agenti sa radia";

function render(ui: ReactElement) {
  return rtlRender(<MemoryRouter>{ui}</MemoryRouter>);
}

let n = 0;
function open(over: Partial<OpenVersionStanding>): OpenVersionStanding {
  n += 1;
  return {
    version_id: `v-${n}`,
    version_number: "0.8.3",
    stage: "priprava",
    status: "blocked",
    block_reason: "agent_question",
    waiting_since: "2026-12-30T09:00:00Z",
    tasks_done: 0,
    tasks_total: 0,
    fast_fix: false,
    ...over,
  } as OpenVersionStanding;
}

function tab(build: OpenVersionStanding): StripTab {
  return {
    project_id: `p-${build.version_id}`,
    project_name: `Projekt ${build.version_id}`,
    project_slug: `projekt-${build.version_id}`,
    version_id: build.version_id,
    version_number: build.version_number,
    step: "build",
    build,
    customers_on_uat: 0,
    customers_accepted: 0,
  } as StripTab;
}

/** The agreement answers the Staviteľ's question (blocked) and assesses the Špecifikácia (awaiting the Manažér). */
const ASKED = open({ agreement_running: true });
const SPEC = open({ status: "awaiting_manazer", block_reason: null, agreement_running: true });
/** A real stop — a fault of NEX Studio Visual — and a step that is the person's. */
const STOPPED = open({ block_reason: "framework_issue" });
const ON_PERSON = open({ stage: "vizual", status: "awaiting_manazer", block_reason: null });

/** Each tab's two signs as a person reads them on hover: the step, then whose turn. */
function signs(): string[][] {
  return Array.from(document.querySelectorAll("nav button")).map((chip) =>
    Array.from(chip.querySelectorAll('[role="img"]')).map((sign) => sign.getAttribute("title") ?? ""),
  );
}

beforeEach(() => getStanding.mockReset());

describe("the strip Rozpracované (DEV-1104)", () => {
  it("shows the agents conferring, not „zastavená“, and counts only what waits on the person", async () => {
    getStanding.mockResolvedValue({ projects: [], strip: [ASKED, SPEC, STOPPED, ON_PERSON].map(tab) });

    render(<OpenVersionsStrip />);

    await waitFor(() => expect(signs()).toHaveLength(4));
    expect(signs()).toEqual([
      ["Príprava", CONFERRING],
      ["Príprava", CONFERRING],
      ["Príprava", "zastavená"],
      ["Vizuál", "čaká na teba"],
    ]);
    expect(screen.getByRole("status")).toHaveTextContent("2 čaká na teba");
    expect(screen.getAllByText(`Príprava · ${CONFERRING}`)).toHaveLength(2);
  });

  it("the conferring sign is its own icon, in no colour of a stop; the red cross stays for the real stop", async () => {
    getStanding.mockResolvedValue({ projects: [], strip: [ASKED, STOPPED].map(tab) });

    render(<OpenVersionsStrip />);

    await waitFor(() => expect(signs()).toHaveLength(2));
    const [agents, stop] = Array.from(document.querySelectorAll("[data-turn]"));
    expect(agents!.getAttribute("data-turn")).toBe("agents");
    expect(agents!.className).not.toMatch(/--color-status-(error|warning)/);
    expect(stop!.getAttribute("data-turn")).toBe("blocked");
    expect(stop!.className).toContain("--color-status-error");
    expect(TURN_SIGNS.agents.Icon).not.toBe(TURN_SIGNS.blocked.Icon);
    const icons = Object.values(TURN_SIGNS).map((sign) => sign.Icon);
    expect(new Set(icons).size).toBe(icons.length);
  });
});

describe("one light for the strip and the board of Projekty (DEV-1104)", () => {
  it("a build the agents settle has their light and waits on nobody, at a question and at the Špecifikácia", () => {
    for (const build of [ASKED, SPEC]) {
      expect(lightOf(build)).toEqual({ label: CONFERRING, turn: "agents" });
      expect(waitsOnPerson(build)).toBe(false);
    }
  });

  it("without the agreement the same stop waits on the person as before", () => {
    const asked = { ...ASKED, agreement_running: false };
    expect(lightOf(asked)).toEqual({ label: "zastavená", turn: "blocked" });
    expect(waitsOnPerson(asked)).toBe(true);
    expect(waitsOnPerson({ ...SPEC, agreement_running: false })).toBe(true);
  });

  it("the board of Projekty does not count it as waiting on the person", () => {
    const card = { column: "development", open_versions: [ASKED, ON_PERSON] } as unknown as BoardCard;

    expect(waitingOnMe(card)).toEqual([ON_PERSON]);
  });
});

describe("Riadiace centrum — the status label (DEV-1104)", () => {
  function label(state: Partial<PipelineState>) {
    return render(
      <HonestStatusStrip
        state={{ current_stage: "priprava", next_action: "", ...state } as PipelineState}
        projectName="NEX DualBook"
        versionNumber="0.8.3"
        reconnecting={false}
        error={null}
      />,
    );
  }

  it("says the agents confer, with their icon and in no red, instead of „Agent sa pýta“", () => {
    label({ status: "blocked", block_reason: "agent_question", agreement_running: true });

    const pill = screen.getByText("Agenti sa radia").closest("span.rounded-full") as HTMLElement;
    expect(pill).not.toBeNull();
    expect(pill.className).not.toMatch(/state-error/);
    expect(pill.querySelector("[data-agents-conferring]")).not.toBeNull();
    expect(screen.queryByText("Agent sa pýta")).not.toBeInTheDocument();
  });

  it("at the Špecifikácia the agents confer too — not „Čaká na súhlas“", () => {
    label({ status: "awaiting_manazer", agreement_running: true });

    expect(screen.getByText("Agenti sa radia")).toBeInTheDocument();
    expect(screen.queryByText("Čaká na súhlas")).not.toBeInTheDocument();
  });

  it("a stop the agreement does not settle keeps its own red label", () => {
    label({ status: "blocked", block_reason: "agent_question" });

    const pill = screen.getByText("Agent sa pýta").closest("span.rounded-full") as HTMLElement;
    expect(pill.className).toMatch(/state-error/);
    expect(pill.querySelector("[data-agents-conferring]")).toBeNull();
  });
});

describe("Prehľad — Kde stojíme (DEV-1104)", () => {
  it("says the agents confer and that nothing is needed — not „Čaká na teba“", () => {
    expect(turnWords(ASKED)).toBe("Agenti sa radia");
    expect(nextWords(ASKED)).toBe(
      "Netreba nič — Staviteľ a Poradca sa dohodnú sami; ak sa nedohodnú, pokračuje sa v Riadiacom centre.",
    );
  });
});
