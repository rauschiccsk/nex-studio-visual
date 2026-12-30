/**
 * DEV-663 — while a version waits for its checks on GitHub, the screen says that one thing and offers nothing beside it.
 *
 * 07.12.2026, the fast fix NEX Inbox 2.0.1: the strip Rozpracované read „čaká na teba“ and counted it, the status said
 * „NEX Studio Visual pokračuje samo“, the same wait stood six times on the screen, and „Preniesť do riadnej verzie“ and
 * the message to the Staviteľ were open. Director: „Nepáčia sa mi takéto nejednoznačnosti a nejasnosti, ešte beží CI
 * ale paralelne systém ponúka niečo iné.“ — „…tam má byť všetko čo je dôležité na pochopenie aktuálneho stavu a nemá
 * byť tam nič čo s tým nesúvisí…“ On the proposal: „Súhlasím, založ tiket a implementuj.“
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render as rtlRender, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import type { ReactElement } from "react";
import "@testing-library/jest-dom/vitest";

const { getStanding } = vi.hoisted(() => ({ getStanding: vi.fn() }));
vi.mock("@/services/api/standing", () => ({ getStandingApi: getStanding }));
vi.mock("@/services/api/journeys", () => ({ listJourneysApi: vi.fn(() => Promise.resolve([])) }));
vi.mock("@/hooks/useOpenVersionCockpit", () => ({ useOpenVersionCockpit: () => vi.fn() }));
vi.mock("@/services/api/pipeline", () => ({ postPipelineActionApi: vi.fn() }));

import CiGateBar from "@/components/controlCenter/CiGateBar";
import ConversationComposer from "@/components/controlCenter/ConversationComposer";
import HonestStatusStrip from "@/components/controlCenter/HonestStatusStrip";
import { nextWords, turnWords } from "@/components/dashboard/standingWords";
import OpenVersionsStrip from "@/components/layout/OpenVersionsStrip";
import type { CiGate, CiStatus, PipelineBoard, PipelineState } from "@/services/api/pipeline";
import type { OpenVersionStanding } from "@/services/api/standing";
import { useActiveContextStore } from "@/store/activeContextStore";

const NEXT = "Verifikácia PASS — čaká na kontrolu na GitHube (postup CI, beh 42); Hotovo pôjde schváliť, keď dobehne.";
const GATE_SENTENCE = "Verifikácia prešla. Keď kontroly na GitHube prejdú, ponúkne sa „Schváliť na Hotovo“.";
const PENDING: CiGate = { state: "pending", message: GATE_SENTENCE };
const RUNS: CiStatus = {
  stav: "unknown",
  detail: "CI ešte beží (postup Release smoke gate, beh 41, postup CI, beh 42)",
  sha: "abc1234",
  bezi: true,
  url: "https://github.com/rauschiccsk/nex-inbox/actions/runs/42",
};

function render(ui: ReactElement) {
  return rtlRender(<MemoryRouter>{ui}</MemoryRouter>);
}

function open(over: Partial<OpenVersionStanding>): OpenVersionStanding {
  return {
    version_id: "v-1",
    version_number: "2.0.1",
    stage: "verifikacia",
    status: "awaiting_manazer",
    block_reason: null,
    waiting_since: "2026-12-07T21:42:46Z",
    tasks_done: 2,
    tasks_total: 2,
    fast_fix: true,
    waits_on_checks: true,
    agreement_running: false,
    ...over,
  };
}

/** DEV-976 — the project's one tab while its build runs. */
function tab(projectId: string, name: string, build: OpenVersionStanding) {
  return {
    project_id: projectId,
    project_name: name,
    project_slug: name.toLowerCase().replace(/ /g, "-"),
    version_id: build.version_id,
    version_number: build.version_number,
    step: "build",
    build,
    customers_on_uat: 0,
    customers_accepted: 0,
  };
}

function board(gate: CiGate | null): PipelineBoard {
  return {
    state: { current_stage: "verifikacia", status: "awaiting_manazer", next_action: NEXT },
    recent_messages: [],
    available_actions: [],
    ci_gate: gate,
  } as unknown as PipelineBoard;
}

beforeEach(() => {
  getStanding.mockReset();
  window.sessionStorage.clear();
  window.localStorage.clear();
  useActiveContextStore.setState({ selectedProject: null, selectedVersion: null });
});

describe("the strip Rozpracované", () => {
  it("names the wait for GitHub and does not count it as waiting on the person", async () => {
    getStanding.mockResolvedValue({ projects: [], strip: [tab("p1", "NEX Inbox", open({}))] });

    render(<OpenVersionsStrip />);

    expect(await screen.findByText("Verifikácia · čaká na GitHub")).toBeInTheDocument();
    expect(screen.queryByText(/čaká na teba/)).not.toBeInTheDocument();
  });

  it("still counts a build that waits on the person", async () => {
    getStanding.mockResolvedValue({
      projects: [],
      strip: [
        tab("p1", "NEX Inbox", open({})),
        tab("p2", "NEX DualBook", open({ version_id: "v-2", version_number: "0.9.0", waits_on_checks: false })),
      ],
    });

    render(<OpenVersionsStrip />);

    expect(await screen.findByText("Verifikácia · čaká na teba")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("1 čaká na teba");
  });
});

describe("Prehľad — Kde stojíme", () => {
  it("says the build waits for GitHub and that nothing is needed", () => {
    expect(turnWords(open({}))).toBe("Čaká na kontroly na GitHube");
    expect(nextWords(open({}))).toBe("Netreba nič — keď kontroly na GitHube dobehnú, NEX Studio Visual pokračuje samo.");
  });

  it("a build waiting on the person keeps its words", () => {
    const person = open({ waits_on_checks: false, waiting_since: null });
    expect(turnWords(person)).toBe("Čaká na teba");
    expect(nextWords(person)).toBe("Čaká na tvoje schválenie fázy Verifikácia v Riadiacom centre.");
  });
});

describe("the status strip", () => {
  function strip(gate: CiGate | null) {
    return (
      <HonestStatusStrip
        state={{ current_stage: "verifikacia", status: "awaiting_manazer", next_action: NEXT } as PipelineState}
        projectName="NEX Inbox"
        versionNumber="2.0.1"
        reconnecting={false}
        error={null}
        ciGate={gate}
      />
    );
  }

  it("names the state only — the next step is said in the bar below", () => {
    render(strip(PENDING));

    expect(screen.getByText("Čaká na kontroly na GitHube")).toBeInTheDocument();
    expect(screen.queryByText(NEXT)).not.toBeInTheDocument();
  });

  it("without the wait it still says the next step", () => {
    render(strip(null));

    expect(screen.getByText(NEXT)).toBeInTheDocument();
  });
});

describe("the bar beside the held step", () => {
  it("says the wait once: the sentence, the runs it waits for and the link to them", () => {
    render(<CiGateBar board={board(PENDING)} versionId="v-1" onBoard={vi.fn()} ci={RUNS} />);

    expect(screen.getByText(GATE_SENTENCE)).toBeInTheDocument();
    expect(screen.getByTestId("ci-gate-runs")).toHaveTextContent(RUNS.detail);
    expect(screen.getByRole("link", { name: "Pozrieť beh" })).toHaveAttribute("href", RUNS.url);
    expect(screen.queryByText(/Čakám na kontroly na GitHube/)).not.toBeInTheDocument();
    expect(screen.getByRole("button")).toBeDisabled(); // the held step, greyed — the only button in the bar
  });

  it("red checks keep their title and show no runs line", () => {
    render(
      <CiGateBar
        board={board({ state: "red", message: "Kontroly na GitHube po Programovaní zlyhali." })}
        versionId="v-1"
        onBoard={vi.fn()}
        ci={RUNS}
      />,
    );

    expect(screen.getByText("Kontroly na GitHube zlyhali")).toBeInTheDocument();
    expect(screen.queryByTestId("ci-gate-runs")).not.toBeInTheDocument();
  });
});

describe("the message to the Staviteľ", () => {
  it("is closed while the checks run and says why", () => {
    render(<ConversationComposer onRelay={vi.fn(async () => ({ deferred: false }))} checksPending />);

    const box = screen.getByRole("textbox");
    expect(box).toBeDisabled();
    expect(box).toHaveAttribute("placeholder", "Kontroly na GitHube ešte bežia — Staviteľovi napíšeš, keď dobehnú.");
    expect(screen.getByRole("button", { name: /Poslať/ })).toBeDisabled();
  });

  it("is open otherwise", () => {
    render(<ConversationComposer onRelay={vi.fn(async () => ({ deferred: false }))} />);

    expect(screen.getByRole("textbox")).not.toBeDisabled();
  });
});
