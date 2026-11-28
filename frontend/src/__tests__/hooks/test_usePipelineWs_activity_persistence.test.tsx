/**
 * usePipelineWs — the live activity survives a route change and a switch between builds (DEV-544). The server keeps
 * the current run of each build and its first frame on a connection carries it (`state_changed` + `board` +
 * `activity` + `helpers`). 28.11.2026 the Director ran two builds side by side: „ak prepnem medzi vláknami, tak zmizne
 * obsah živej aktivity agenta a vypisuje "Agent sa štartuje"“ — the browser-side cache of 30.06.2026 helped only a
 * remount, and the first frame wiped it; these tests never sent that frame.
 */

import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { renderHook, act } from "@testing-library/react";

const { getPipelineBoardApi } = vi.hoisted(() => ({
  getPipelineBoardApi: vi.fn(() => Promise.resolve({ state: null, recent_messages: [] })),
}));

vi.mock("@/store/authStore", () => ({
  useAuthStore: vi.fn((sel: (s: unknown) => unknown) => sel({ token: "jwt.token", user: null })),
}));
vi.mock("@/services/api/pipeline", () => ({
  getPipelineBoardApi,
  buildPipelineWsUrl: vi.fn(() => "ws://test/ws"),
}));

import { usePipelineWs } from "@/hooks/usePipelineWs";
import { usePresenceStore } from "@/store/usePresenceStore";

class FakeWS {
  static instances: FakeWS[] = [];
  static OPEN = 1;
  readyState = 0;
  onopen: (() => void) | null = null;
  onmessage: ((ev: { data: string }) => void) | null = null;
  onclose: (() => void) | null = null;
  onerror: (() => void) | null = null;
  constructor(public url: string) {
    FakeWS.instances.push(this);
  }
  send() {}
  close() {
    this.readyState = 3;
  }
  _open() {
    this.readyState = FakeWS.OPEN;
    this.onopen?.();
  }
  _frame(obj: unknown) {
    this.onmessage?.({ data: JSON.stringify(obj) });
  }
}

const activityFrame = (line: string) => ({
  type: "agent_activity",
  stage: "programovanie",
  actor: "ai_agent",
  kind: "status",
  line,
});

const line = (text: string) => ({ stage: "programovanie", actor: "ai_agent", kind: "status", line: text });
const snapshot = (lines: string[], helpers: unknown = null) => ({
  type: "state_changed",
  board: { state: null, recent_messages: [] },
  activity: lines.map(line),
  helpers,
});

describe("usePipelineWs — the live activity comes with the first frame (DEV-544)", () => {
  beforeEach(() => {
    FakeWS.instances = [];
    getPipelineBoardApi.mockClear();
    usePresenceStore.setState({ isAway: false });
    vi.stubGlobal("WebSocket", FakeWS as unknown as typeof WebSocket);
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("switching builds shows the other build's run at once and none of the first one's — and back again", () => {
    const hook = renderHook(({ version }) => usePipelineWs(version), { initialProps: { version: "ver-A" } });
    act(() => FakeWS.instances[0]!._open());
    act(() => FakeWS.instances[0]!._frame(snapshot(["A: číta Špecifikáciu…"])));
    act(() => FakeWS.instances[0]!._frame(activityFrame("A: píše skúšku…")));
    expect(hook.result.current.activity.map((a) => a.line)).toEqual(["A: číta Špecifikáciu…", "A: píše skúšku…"]);

    hook.rerender({ version: "ver-B" });
    expect(hook.result.current.activity).toEqual([]); // nothing of A on B's screen
    act(() => FakeWS.instances[1]!._open());
    act(() => FakeWS.instances[1]!._frame(snapshot(["B: spúšťa skúšky…"])));
    expect(hook.result.current.activity.map((a) => a.line)).toEqual(["B: spúšťa skúšky…"]);

    hook.rerender({ version: "ver-A" });
    act(() => FakeWS.instances[2]!._open());
    act(() => FakeWS.instances[2]!._frame(snapshot(["A: číta Špecifikáciu…", "A: píše skúšku…", "A: opravuje…"])));
    expect(hook.result.current.activity.map((a) => a.line)).toEqual([
      "A: číta Špecifikáciu…",
      "A: píše skúšku…",
      "A: opravuje…",
    ]);
    hook.unmount();
  });

  it("a remount (Vývoj → Metriky → Vývoj) gets the run back from the server", () => {
    const first = renderHook(() => usePipelineWs("ver-restore"));
    act(() => FakeWS.instances[0]!._open());
    act(() => FakeWS.instances[0]!._frame(activityFrame("číta súbory…")));
    first.unmount();

    const second = renderHook(() => usePipelineWs("ver-restore"));
    act(() => FakeWS.instances[1]!._open());
    act(() => FakeWS.instances[1]!._frame(snapshot(["číta súbory…", "píše…"])));
    expect(second.result.current.activity.map((a) => a.line)).toEqual(["číta súbory…", "píše…"]);
    second.unmount();
  });

  it("the helper feed comes back with the run", () => {
    const hook = renderHook(() => usePipelineWs("ver-helpers"));
    act(() => FakeWS.instances[0]!._open());
    act(() =>
      FakeWS.instances[0]!._frame(
        snapshot(["pracuje…"], { stage: "programovanie", count: 2, line: "2 pomocníci", helpers: ["a", "b"] }),
      ),
    );
    expect(hook.result.current.helpers.count).toBe(2);
    hook.unmount();
  });

  it("a state change ends the run, and a board without activity (an older server) starts empty", () => {
    const hook = renderHook(() => usePipelineWs("ver-settle"));
    act(() => FakeWS.instances[0]!._open());
    act(() => FakeWS.instances[0]!._frame(snapshot(["pracuje…"])));
    act(() => FakeWS.instances[0]!._frame({ type: "state_changed", state: { status: "awaiting_manazer" } }));
    expect(hook.result.current.activity).toEqual([]);

    act(() => FakeWS.instances[0]!._frame(activityFrame("ďalší beh…")));
    act(() => FakeWS.instances[0]!._frame({ type: "state_changed", board: { state: null, recent_messages: [] } }));
    expect(hook.result.current.activity).toEqual([]);
    expect(hook.result.current.helpers.count).toBe(0);
    hook.unmount();
  });
});
