/**
 * CiGateBar — DEV-261: after Programovanie the step to Verifikácia waits for the CI of the pushed commit. While it
 * runs, „Prejsť na overenie" stands greyed out with the backend's reason; a red CI offers „Vrátiť agentovi na opravu"
 * (opravit_podla_ci) instead. Honest-by-construction: nothing without `board.ci_gate`, no fix button unless offered.
 */

import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

import CiGateBar from "@/components/controlCenter/CiGateBar";
import { postPipelineActionApi } from "@/services/api/pipeline";
import type { PipelineBoard } from "@/services/api/pipeline";

type CiGate = NonNullable<PipelineBoard["ci_gate"]>;

vi.mock("@/services/api/pipeline", () => ({ postPipelineActionApi: vi.fn() }));

const PENDING = "Programovanie je hotové — čaká sa na kontroly na GitHube; „Prejsť na overenie“ sa ponúkne, keď dobehnú.";
const RED = "Kontroly na GitHube po Programovaní zlyhali: CI #65 zlyhal krok test. Vráť prácu agentovi na opravu.";

// DEV-373: the board names the approve button for its gate, as the cockpit sends it (backend action_labels).
const APPROVE_NAME: Record<string, string> = {
  vizual: "Schváliť vizuál",
  programovanie: "Prejsť na overenie",
  verifikacia: "Schváliť na Hotovo",
};

function boardWith(gate: CiGate | null, actions: string[] = ["ask", "uprav"], stage = "programovanie"): PipelineBoard {
  return {
    state: { current_stage: stage },
    recent_messages: [],
    available_actions: actions,
    action_labels: APPROVE_NAME[stage] ? { schvalit: APPROVE_NAME[stage] } : undefined,
    ci_gate: gate,
  } as unknown as PipelineBoard;
}
const NEXT_BOARD = { state: { current_stage: "programovanie" } } as unknown as PipelineBoard;

describe("CiGateBar — the step to Verifikácia waits for CI (DEV-261)", () => {
  beforeEach(() => {
    vi.mocked(postPipelineActionApi).mockReset();
    vi.mocked(postPipelineActionApi).mockResolvedValue(NEXT_BOARD);
  });

  it("renders nothing when nothing holds the step", () => {
    const { container } = render(<CiGateBar board={boardWith(null, ["schvalit"])} versionId="v-1" onBoard={vi.fn()} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("while CI runs shows „Prejsť na overenie“ greyed out with the backend's reason", () => {
    render(<CiGateBar board={boardWith({ state: "pending", message: PENDING })} versionId="v-1" onBoard={vi.fn()} />);
    // DEV-663: no title row of its own while the checks run — it would repeat the strip above.
    expect(screen.queryByText("Čakám na kontroly na GitHube")).not.toBeInTheDocument();
    expect(screen.getByText(PENDING)).toBeInTheDocument();
    const step = screen.getByRole("button", { name: "Prejsť na overenie" });
    expect(step).toBeDisabled();
    fireEvent.click(step);
    expect(postPipelineActionApi).not.toHaveBeenCalled();
    expect(screen.queryByRole("button", { name: /Vrátiť Staviteľovi na opravu/ })).not.toBeInTheDocument();
  });

  it("after Verifikácia the step that waits is the sign-off, not the step to Verifikácia (DEV-308)", () => {
    const waits =
      "Verifikácia prešla — „Schváliť na Hotovo“ sa ponúkne, keď kontroly na GitHube dobehnú. Kokpit to dorieši sám.";
    render(
      <CiGateBar
        board={boardWith({ state: "pending", message: waits }, ["ask", "verdict"], "verifikacia")}
        versionId="v-1"
        onBoard={vi.fn()}
      />,
    );
    expect(screen.getByText(waits)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Schváliť na Hotovo" })).toBeDisabled();
    expect(screen.queryByRole("button", { name: "Prejsť na overenie" })).not.toBeInTheDocument();
  });

  it("on a red CI offers the fix instead of the step and sends it with one click", async () => {
    const onBoard = vi.fn();
    render(
      <CiGateBar
        board={boardWith({ state: "red", message: RED }, ["ask", "opravit_podla_ci", "uprav"])}
        versionId="v-1"
        onBoard={onBoard}
      />,
    );
    expect(screen.getByText("Kontroly na GitHube zlyhali")).toBeInTheDocument();
    expect(screen.getByText(RED)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Prejsť na overenie" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Vrátiť Staviteľovi na opravu/ }));
    await waitFor(() => expect(postPipelineActionApi).toHaveBeenCalledWith("v-1", { action: "opravit_podla_ci" }));
    await waitFor(() => expect(onBoard).toHaveBeenCalledWith(NEXT_BOARD));
  });

  it("on a red CI shows no fix button unless the backend offers it", () => {
    render(<CiGateBar board={boardWith({ state: "red", message: RED })} versionId="v-1" onBoard={vi.fn()} />);
    expect(screen.getByText(RED)).toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });
});
