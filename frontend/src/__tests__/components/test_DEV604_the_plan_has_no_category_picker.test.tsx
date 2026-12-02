/**
 * DEV-604 — Plán úloh in Riadiace centrum draws no picker of what a task is billed as. The category (DEV-75) stays:
 * the Staviteľ proposes it in the plan and the Manažér confirms or changes it in Fakturácia, before the statement —
 * per task or for a whole epic (test_DeliveryStatementPanel_categories).
 *
 * Director 02.12.2026: „…prekontroluj aj ostatné časti obrazovky napríklad plán úloh, či je niečo čo nenesie
 * úžitočné informácie a len zbytočne komplikuje obrazovku.“ NEX Inbox 2.0.0 had 78 pickers in its plan. On the
 * proposal: „Súhlasím…“.
 */

import { beforeEach, describe, expect, it, vi } from "vitest";
import { render as rtlRender, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import "@testing-library/jest-dom/vitest";

import TaskPlanRail from "@/components/controlCenter/TaskPlanRail";
import { getTaskPlan } from "@/services/api/versions";
import type { PipelineBoard } from "@/services/api/pipeline";
import type { TaskPlanResponse, TaskPlanTaskNode } from "@/types/task-plan";

vi.mock("@/services/api/versions", () => ({ getTaskPlan: vi.fn() }));
vi.mock("@/services/api/pipeline", () => ({ postPipelineActionApi: vi.fn() }));

const render = (ui: Parameters<typeof rtlRender>[0]) => rtlRender(ui, { wrapper: MemoryRouter });

function task(id: string, number: number, billing_category: TaskPlanTaskNode["billing_category"]): TaskPlanTaskNode {
  return {
    id,
    number,
    title: `Úloha ${number}`,
    task_type: "backend",
    status: "todo",
    priority: "normal",
    checklist_type: null,
    description: "",
    plain_description: "",
    spend: null,
    billing_category,
  };
}

const PLAN: TaskPlanResponse = {
  epic_count: 1,
  feat_count: 1,
  task_count: 2,
  billing_default: "request",
  plan: [
    {
      id: "e1",
      number: 28,
      title: "Doručovanie",
      status: "in_progress",
      plain_description: "",
      feats: [
        {
          id: "f1",
          number: 1,
          title: "Doručovateľ",
          status: "in_progress",
          description: "",
          plain_description: "",
          tasks: [task("t1", 1, null), task("t2", 2, "gift")],
        },
      ],
    },
  ],
};

beforeEach(() => {
  vi.mocked(getTaskPlan).mockReset().mockResolvedValue(PLAN);
});

describe("Plán úloh in Riadiace centrum", () => {
  it("shows the epics, functions and tasks — and no picker of what they are billed as", async () => {
    const board = { state: null, recent_messages: [], available_actions: [] } as unknown as PipelineBoard;
    render(<TaskPlanRail versionId="v1" messages={[]} board={board} onBoard={() => {}} />);

    expect(await screen.findByText(/Úloha 2/)).toBeInTheDocument();
    expect(screen.getByText(/Doručovateľ/)).toBeInTheDocument();
    expect(screen.queryAllByRole("combobox")).toEqual([]);
    expect(screen.queryByLabelText(/^Kategória/)).toBeNull();
  });
});
