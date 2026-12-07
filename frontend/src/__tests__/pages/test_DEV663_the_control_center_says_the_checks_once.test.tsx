/**
 * DEV-663 — Riadiace centrum while a version waits for its checks on GitHub: the wait is said once and the message to the
 * Staviteľ is closed. Director 07.12.2026: „…ešte beží CI ale paralelne systém ponúka niečo iné.“ — „…tam má byť všetko
 * čo je dôležité na pochopenie aktuálneho stavu a nemá byť tam nič čo s tým nesúvisí…“
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

import ControlCenterPage from "@/pages/ControlCenterPage";
import { getCiStatusApi } from "@/services/api/pipeline";

const { ws, composer } = vi.hoisted(() => ({ ws: { board: null as unknown }, composer: { checksPending: [] as unknown[] } }));

vi.mock("react-router-dom", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react-router-dom")>();
  return { ...actual, useNavigate: () => vi.fn(), useSearchParams: () => [new URLSearchParams(), vi.fn()] };
});
vi.mock("@/store/authStore", () => ({
  useAuthStore: (selector: (s: unknown) => unknown) => selector({ user: { role: "ri", username: "zoltan" } }),
}));
vi.mock("@/store/activeContextStore", () => ({
  useActiveContextStore: (selector: (s: unknown) => unknown) =>
    selector({
      selectedProject: { slug: "nex-inbox", name: "NEX Inbox" },
      selectedVersion: { versionId: "v200", versionNumber: "2.0.0" },
    }),
}));
vi.mock("@/hooks/usePipelineWs", () => ({
  usePipelineWs: () => ({
    board: ws.board,
    activity: [],
    reconnecting: false,
    error: null,
    accessDenied: false,
    setBoard: vi.fn(),
  }),
}));
vi.mock("@/services/api/pipeline", () => ({
  relayPipelineMessageApi: vi.fn(),
  postPipelineActionApi: vi.fn(),
  getCiStatusApi: vi.fn(),
}));
vi.mock("@/hooks/useVizualPreview", () => ({
  useVizualPreview: () => ({ preview: null, restarting: false, error: null, restart: vi.fn() }),
}));
vi.mock("@/components/controlCenter/ConversationComposer", () => ({
  default: (props: { checksPending?: boolean }) => {
    composer.checksPending.push(props.checksPending);
    return <div />;
  },
}));
vi.mock("@/components/controlCenter/ConversationThread", () => ({ default: () => <div /> }));
vi.mock("@/components/controlCenter/SpecApprovalBar", () => ({ default: () => <div /> }));
vi.mock("@/components/controlCenter/HonestStatusStrip", () => ({ default: () => <div /> }));
vi.mock("@/components/controlCenter/TaskPlanRail", () => ({ default: () => <div /> }));

const RUNS = {
  stav: "unknown",
  detail: "CI ešte beží (postup CI, beh 46866508189)",
  sha: "abc1234",
  bezi: true,
  url: "https://github.com/rauschiccsk/nex-inbox/actions/runs/46866508189",
};

function verifikacia(gate: { state: string; message: string } | null) {
  ws.board = {
    state: { current_stage: "verifikacia", status: "awaiting_manazer", next_action: "" },
    recent_messages: [],
    available_actions: gate ? [] : ["schvalit", "uprav"],
    ci_gate: gate,
  };
}

async function page() {
  render(<ControlCenterPage />);
  await waitFor(() => expect(getCiStatusApi).toHaveBeenCalled());
  await Promise.resolve();
}

beforeEach(() => {
  vi.mocked(getCiStatusApi).mockReset().mockResolvedValue(RUNS as never);
  composer.checksPending = [];
  window.sessionStorage.clear();
  window.localStorage.clear();
});

describe("DEV-663 — Riadiace centrum while the checks on GitHub run", () => {
  const WAIT = { state: "pending", message: "Verifikácia prešla. Keď kontroly na GitHube prejdú, ponúkne sa „Schváliť na Hotovo“." };

  it("says the runs once, in the bar beside the held step — not in the row „Zostavenie“ too", async () => {
    verifikacia(WAIT);
    await page();

    expect(await screen.findByTestId("ci-gate-runs")).toHaveTextContent(RUNS.detail);
    expect(screen.queryByTestId("stav-zostavenia")).toBeNull();
    expect(screen.getAllByText(RUNS.detail)).toHaveLength(1);
  });

  it("closes the message to the Staviteľ", async () => {
    verifikacia(WAIT);
    await page();

    expect(composer.checksPending.at(-1)).toBe(true);
  });

  it("without the wait the row „Zostavenie“ is back and the message is open", async () => {
    verifikacia(null);
    await page();

    expect(await screen.findByTestId("stav-zostavenia")).toBeInTheDocument();
    expect(screen.queryByTestId("ci-gate-runs")).toBeNull();
    expect(composer.checksPending.at(-1)).toBe(false);
  });
});
