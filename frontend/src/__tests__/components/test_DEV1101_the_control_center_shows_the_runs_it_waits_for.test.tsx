/**
 * DEV-1101 — while a version waits for its checks on GitHub, Riadiace centrum shows the runs of the commit it waits for
 * as the repository tab shows them — a card each — and asks again as often as the server asks GitHub; the one line
 * with „Pozrieť beh“ stays only while there is no answer.
 *
 * 30.12.2026 the Director: „dlho čakáme vždy na CI, chcel by som aby počas čakania by bolo zobrazené stav CI, už to máme
 * urobené v záložke Repozitár“.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import "@testing-library/jest-dom/vitest";

const { getCiRuns } = vi.hoisted(() => ({ getCiRuns: vi.fn() }));
vi.mock("@/services/api/ciRuns", () => ({ getCiRuns }));
vi.mock("@/services/api/pipeline", () => ({ postPipelineActionApi: vi.fn() }));
vi.mock("@/config/settings", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/config/settings")>();
  return { SETTINGS: { ...actual.SETTINGS, CI_GATE_RUNS_RETRY_MS: 50 } };
});

import CiGateBar from "@/components/controlCenter/CiGateBar";
import type { CiRun, CiRuns } from "@/services/api/ciRuns";
import type { CiGate, CiStatus, PipelineBoard } from "@/services/api/pipeline";
import { useActiveContextStore } from "@/store/activeContextStore";

const SHA = "f4d586f0c1a2b3c4d5e6f708192a3b4c5d6e7f80";
const PENDING: CiGate = {
  state: "pending",
  message: "Čaká sa na kontroly projektu (postup Secrets, beh 69, postup CI, beh 226) — verzia sa vyhlási až podľa ich výsledku.",
};
const RED: CiGate = { state: "red", message: "Kontroly projektu zlyhali: postup CI, beh 225." };
const CI: CiStatus = {
  stav: "unknown",
  detail: "CI ešte beží (postup Secrets, beh 69, postup CI, beh 226)",
  sha: SHA,
  bezi: true,
  url: "https://github.com/rauschiccsk/nex-finance/actions/runs/226",
};

function run(over: Partial<CiRun>): CiRun {
  return {
    id: 1,
    number: 226,
    attempt: 1,
    workflow: "CI",
    subject: "chore(memory): TASK 43.1.1 state (TASK #43.1.1)",
    event: "push",
    event_label: "odoslanie",
    state: "running",
    state_label: "Beží",
    branch: "main",
    sha: SHA,
    actor: "rauschiccsk",
    created_at: "2026-12-30T09:17:00Z",
    duration_seconds: 190,
    url: "https://github.com/rauschiccsk/nex-finance/actions/runs/226",
    failed_step: null,
    task: null,
    deployed: [],
    ...over,
  };
}

function listing(runs: CiRun[], over: Partial<CiRuns> = {}): CiRuns {
  return {
    project_name: "NEX Finance",
    repo: "rauschiccsk/nex-finance",
    actions_url: "https://github.com/rauschiccsk/nex-finance/actions",
    total_count: runs.length,
    fetched_at: "2026-12-30T09:20:00Z",
    error: null,
    stale: false,
    refresh_seconds: 30,
    runs,
    ...over,
  };
}

function board(gate: CiGate | null): PipelineBoard {
  return { ci_gate: gate, available_actions: [] } as unknown as PipelineBoard;
}

function bar(gate: CiGate | null) {
  return render(
    <MemoryRouter>
      <CiGateBar board={board(gate)} versionId="v-072" onBoard={vi.fn()} ci={CI} />
    </MemoryRouter>,
  );
}

const cards = () => within(screen.getByRole("list", { name: "Behy kontrol, na ktoré verzia čaká" })).getAllByRole("listitem");

beforeEach(() => {
  getCiRuns.mockReset();
  useActiveContextStore.setState({
    selectedProject: { slug: "nex-finance", name: "NEX Finance" },
    selectedVersion: { versionId: "v-072", versionNumber: "0.7.2" },
  });
});
afterEach(cleanup);

describe("DEV-1101 — Riadiace centrum shows the runs a version waits for", () => {
  it("shows a card for each run of the commit it waits for, as the repository tab does — not the runs of others", async () => {
    getCiRuns.mockResolvedValue(
      listing([
        run({}),
        run({ id: 2, number: 69, workflow: "Secrets", state: "success", state_label: "Prešlo", duration_seconds: 33 }),
        run({ id: 3, number: 225, sha: "9cfd5f0", state: "failure", state_label: "Zlyhalo" }),
      ]),
    );
    bar(PENDING);

    await waitFor(() => expect(cards()).toHaveLength(2));
    const [ci, secrets] = cards();
    expect(ci).toHaveTextContent("Beží · CI #226 · odoslanie");
    expect(ci).toHaveTextContent("3 min 10 s");
    expect(secrets).toHaveTextContent("Prešlo · Secrets #69 · odoslanie");
    expect(getCiRuns).toHaveBeenCalledWith("nex-finance");
    expect(screen.queryByTestId("ci-gate-runs")).not.toBeInTheDocument();
  });

  it("asks again as often as the server asks GitHub — a run that finished shows it", async () => {
    getCiRuns
      .mockResolvedValueOnce(listing([run({})], { refresh_seconds: 0.05 }))
      .mockResolvedValue(listing([run({ state: "success", state_label: "Prešlo", duration_seconds: 316 })]));
    bar(PENDING);

    await waitFor(() => expect(cards()[0]).toHaveTextContent("Beží · CI #226"));
    await waitFor(() => expect(cards()[0]).toHaveTextContent("Prešlo · CI #226"));
    expect(cards()[0]).toHaveTextContent("5 min 16 s");
  });

  it("shows the step that failed when the checks failed", async () => {
    getCiRuns.mockResolvedValue(
      listing([run({ state: "failure", state_label: "Zlyhalo", failed_step: "test › Backend pytest" })]),
    );
    bar(RED);

    await waitFor(() => expect(cards()[0]).toHaveTextContent("Zlyhal krok: test › Backend pytest"));
  });

  it("says when the runs are not GitHub's answer of now", async () => {
    getCiRuns.mockResolvedValue(listing([run({})], { stale: true, error: "GitHub neodpovedá" }));
    bar(PENDING);

    expect(await screen.findByText(/^GitHub sa teraz nedá opýtať \(GitHub neodpovedá\) — zobrazené behy sú z /)).toBeInTheDocument();
    expect(cards()).toHaveLength(1);
  });

  it("keeps the one line with „Pozrieť beh“ while there is no answer", async () => {
    getCiRuns.mockRejectedValue(new Error("server down"));
    bar(PENDING);

    await waitFor(() => expect(getCiRuns).toHaveBeenCalled());
    expect(screen.getByTestId("ci-gate-runs")).toHaveTextContent(CI.detail);
    expect(screen.getByRole("link", { name: "Pozrieť beh" })).toBeInTheDocument();
    expect(screen.queryByRole("list")).not.toBeInTheDocument();
  });

  it("asks again when the server did not answer — the cards come once it does", async () => {
    getCiRuns.mockRejectedValueOnce(new Error("server down")).mockResolvedValue(listing([run({})]));
    bar(PENDING);

    await waitFor(() => expect(cards()).toHaveLength(1));
    expect(getCiRuns).toHaveBeenCalledTimes(2);
  });

  it("keeps the one line when no run of that commit is listed yet", async () => {
    getCiRuns.mockResolvedValue(listing([run({ sha: "9cfd5f0" })]));
    bar(PENDING);

    await waitFor(() => expect(getCiRuns).toHaveBeenCalled());
    expect(screen.getByTestId("ci-gate-runs")).toBeInTheDocument();
    expect(screen.queryByRole("list")).not.toBeInTheDocument();
  });

  it("asks nothing when the version waits for no checks", () => {
    bar(null);
    expect(getCiRuns).not.toHaveBeenCalled();
  });
});
