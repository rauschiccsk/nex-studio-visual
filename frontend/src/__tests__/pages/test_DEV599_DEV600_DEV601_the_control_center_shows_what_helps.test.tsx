/**
 * DEV-599, DEV-600, DEV-601 — Riadiace centrum draws above the conversation only what helps the Manažér now.
 *
 * Director 02.12.2026 (Riadiace centrum while the Staviteľ coded NEX Inbox 2.0.0): „Priliš veľa priestoru zaberáme
 * vecami, ktoré nepoužívam“ — the phase row says again what the bar of Sprievodca shows (DEV-599); „Kde sme skončili“
 * is not written from there, the whole row may go (DEV-600); „Zostavenie: zatiaľ nevieme — CI ešte beží“ does not
 * belong to Programovanie (DEV-601). „Ak na obrazovke máme príliš veľa, a pritom málo albo vôbec nepotrebných
 * informácii to zhoršuje intuitívnosť aplikácie.“ On the tickets: „Súhlasím“.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

import ControlCenterPage from "@/pages/ControlCenterPage";
import { getCiStatusApi } from "@/services/api/pipeline";
import { useJourneyStore } from "@/store/journeyStore";
import type { Journey } from "@/services/api/journeys";

const { ws, strip } = vi.hoisted(() => ({ ws: { board: null as unknown }, strip: { guided: [] as unknown[] } }));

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
vi.mock("@/components/controlCenter/ConversationComposer", () => ({ default: () => <div /> }));
vi.mock("@/components/controlCenter/ConversationThread", () => ({ default: () => <div /> }));
vi.mock("@/components/controlCenter/SpecApprovalBar", () => ({ default: () => <div /> }));
vi.mock("@/components/controlCenter/HonestStatusStrip", () => ({
  default: (props: { guided?: boolean }) => {
    strip.guided.push(props.guided);
    return <div />;
  },
}));
vi.mock("@/components/controlCenter/TaskPlanRail", () => ({ default: () => <div /> }));

const RUNNING = { stav: "unknown", detail: "CI ešte beží (postup CI, beh 46866508189)", sha: "abc1234", bezi: true };

function at(stage: string, status = "agent_working") {
  ws.board = { state: { current_stage: stage, status, next_action: "" }, recent_messages: [], available_actions: [] };
}

function journeyOf(versionId: string): Journey {
  return {
    id: "j1",
    kind: "change_app",
    title: "Úprava projektu NEX Inbox",
    steps: [],
    current: "programovanie",
    sentence: "Staviteľ pracuje na fáze Programovanie.",
    waits: "agent",
    target: {
      path: "/riadiace-centrum",
      label: "Otvoriť Riadiace centrum",
      project_slug: "nex-inbox",
      project_name: "NEX Inbox",
      version_id: versionId,
      version_number: "2.0.0",
    },
    finished: false,
    idea_id: null,
    project_id: "p1",
    version_id: versionId,
    warnings: [],
  } as Journey;
}

/** The page with the CI read — what a row shows depends on it, so the check waits for it. */
async function page() {
  render(<ControlCenterPage />);
  await waitFor(() => expect(getCiStatusApi).toHaveBeenCalled());
  await Promise.resolve();
}

beforeEach(() => {
  vi.mocked(getCiStatusApi).mockReset().mockResolvedValue(RUNNING as never);
  window.sessionStorage.clear();
  window.localStorage.clear();
  useJourneyStore.setState({ activeId: null, current: null, warnings: [] });
  at("programovanie");
});

describe("DEV-599 — the phase row", () => {
  it("is not drawn while the bar of Sprievodca leads this version — it shows the same phases", async () => {
    useJourneyStore.setState({ activeId: "j1", current: journeyOf("v200") });
    await page();

    expect(screen.queryByLabelText("Fázy stavby")).toBeNull();
  });

  it("stays for a build without Sprievodca", async () => {
    await page();

    expect(screen.getByLabelText("Fázy stavby")).toBeInTheDocument();
  });

  it("stays when the journey leads another version of the project", async () => {
    useJourneyStore.setState({ activeId: "j1", current: journeyOf("v130") });
    await page();

    expect(screen.getByLabelText("Fázy stavby")).toBeInTheDocument();
  });
});

describe("DEV-603 — the status strip knows when the bar of Sprievodca leads this version", () => {
  it("is told so for this version, and not for another one", async () => {
    useJourneyStore.setState({ activeId: "j1", current: journeyOf("v200") });
    strip.guided = [];
    const { unmount } = render(<ControlCenterPage />);
    await waitFor(() => expect(getCiStatusApi).toHaveBeenCalled());
    expect(strip.guided.at(-1)).toBe(true);
    unmount();

    useJourneyStore.setState({ activeId: "j1", current: journeyOf("v130") });
    strip.guided = [];
    await page();
    expect(strip.guided.at(-1)).toBe(false);
  });
});

describe("DEV-600 — „Kde sme skončili“", () => {
  it("is not on Riadiace centrum at all", async () => {
    await page();

    expect(screen.getByLabelText("Fázy stavby")).toBeInTheDocument();
    expect(screen.queryByText(/Kde sme skončili/)).toBeNull();
    expect(screen.queryByRole("button", { name: "Napísať poznámku" })).toBeNull();
  });
});

describe("DEV-601 — the row „Zostavenie“", () => {
  it.each(["priprava", "navrh", "vizual", "programovanie"])("is not there in %s", async (stage) => {
    at(stage);
    await page();

    expect(screen.queryByTestId("stav-zostavenia")).toBeNull();
  });

  it("is there from Verifikácia on, when CI decides the gate", async () => {
    at("verifikacia");
    await page();

    expect(await screen.findByTestId("stav-zostavenia")).toHaveTextContent("Zostavenie: zatiaľ nevieme");
  });

  it("is there for a finished version, when CI decides the deploy", async () => {
    at("done", "done");
    await page();

    expect(await screen.findByTestId("stav-zostavenia")).toBeInTheDocument();
  });
});
