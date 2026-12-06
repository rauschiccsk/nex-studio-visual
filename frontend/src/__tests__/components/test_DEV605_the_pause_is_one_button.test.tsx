/**
 * DEV-605 — „Pozastaviť“ is one button: no sentence above it and no field for a note. The notes „Kde sme skončili“
 * (DEV-151) end with it — Prehľad no longer shows one.
 *
 * Director 02.12.2026: „…prekontroluj aj ostatné časti obrazovky napríklad plán úloh, či je niečo čo nenesie
 * úžitočné informácie a len zbytočne komplikuje obrazovku.“ One note was written since 20.10.2026. On the proposal
 * (the notes end, their line in Prehľad too): „Súhlasím…“.
 */

import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render as rtlRender, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import "@testing-library/jest-dom/vitest";

import TaskPlanRail from "@/components/controlCenter/TaskPlanRail";
import WhereWeStand from "@/components/dashboard/WhereWeStand";
import { postPipelineActionApi, type PipelineBoard } from "@/services/api/pipeline";
import * as standingApi from "@/services/api/standing";
import { getTaskPlan } from "@/services/api/versions";
import { fullText } from "@/__tests__/fullText";

vi.mock("@/services/api/versions", () => ({ getTaskPlan: vi.fn(), getVersion: vi.fn() }));
vi.mock("@/services/api/pipeline", () => ({ postPipelineActionApi: vi.fn() }));
vi.mock("@/services/api/standing", () => ({ getStandingApi: vi.fn() }));

const render = (ui: Parameters<typeof rtlRender>[0]) => rtlRender(ui, { wrapper: MemoryRouter });

const WORKING = {
  state: { current_stage: "programovanie", status: "agent_working", next_action: "", pause_reason: null },
  recent_messages: [],
  available_actions: ["pause"],
} as unknown as PipelineBoard;

beforeEach(() => {
  vi.mocked(getTaskPlan).mockReset().mockResolvedValue({ plan: [], epic_count: 0, feat_count: 0, task_count: 0 });
  vi.mocked(postPipelineActionApi).mockReset().mockResolvedValue(WORKING);
  window.localStorage.clear();
});

describe("Pozastaviť in Plán úloh", () => {
  it("is one button — no sentence, no field for a note — and pauses the build", async () => {
    render(<TaskPlanRail versionId="v1" messages={[]} board={WORKING} onBoard={() => {}} />);

    const pause = await screen.findByRole("button", { name: /Pozastav/ });
    expect(screen.queryByText(/Stavba prebieha/)).toBeNull();
    expect(screen.queryByRole("textbox")).toBeNull();

    fireEvent.click(pause);

    await waitFor(() => expect(postPipelineActionApi).toHaveBeenCalledWith("v1", { action: "pause" }));
  });
});

describe("Prehľad", () => {
  it("shows no note „Kde sme skončili“ — even one the server still had", async () => {
    vi.mocked(standingApi.getStandingApi).mockResolvedValue({
      projects: [
        {
          project_id: "p-1",
          name: "NEX Manager",
          slug: "nex-manager",
          prod_version: "1.2.2",
          open_versions: [
            {
              version_id: "v-130",
              version_number: "1.3.0",
              stage: "programovanie",
              status: "awaiting_manazer",
              block_reason: null,
              waiting_since: null,
              tasks_done: 7,
              tasks_total: 16,
              fast_fix: false,
              last_note: {
                id: "n-1",
                version_id: "v-130",
                text: "Čakáme na odpoveď zákazníka.",
                author_name: "Zoltán Rausch",
                created_at: new Date(2026, 9, 20, 18, 5).toISOString(),
              },
            },
          ],
        },
      ],
    } as unknown as standingApi.Standing);
    render(<WhereWeStand />);

    expect(await screen.findByText(fullText(/^NEX Manager 1\.3\.0/))).toBeInTheDocument();
    expect(screen.queryByText(/Kde sme skončili/)).toBeNull();
  });
});
