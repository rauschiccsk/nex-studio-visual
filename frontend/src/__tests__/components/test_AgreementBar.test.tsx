/**
 * DEV-540 — Riadiace centrum says where the agreement of the Staviteľ and Poradca stands: Poradca answering (round r of
 * N, the cards wait), or why the Manažér decides — the cards left to him with Poradca's proposal beside the Staviteľ's.
 * Director 28.11.2026: „v riadiacom centre by som chcel vidieť obsah ich rozhovoru“ (the thread above; Poradca's
 * answers are build messages, see test_ConversationThread).
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, screen } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

const { api } = vi.hoisted(() => ({ api: { getAgreementApi: vi.fn() } }));
vi.mock("@/services/api/agreement", () => api);
vi.mock("@/components/controlCenter/DecisionCardsBar", () => ({
  default: ({
    proposals,
  }: {
    proposals?: Record<string, { label: string; manazer?: string | null }>;
  }) => (
    <div data-testid="cards">
      {Object.entries(proposals ?? {}).map(([key, p]) => (
        <p key={key}>
          {key}: {p.label}
          {p.manazer ? ` — ${p.manazer}` : ""}
        </p>
      ))}
    </div>
  ),
}));

import AgreementBar from "@/components/controlCenter/AgreementBar";
import type { PipelineBoard } from "@/services/api/pipeline";

function board(
  actions: string[],
  state: Partial<PipelineBoard["state"]> = {},
): PipelineBoard {
  return {
    available_actions: actions,
    state: {
      status: "blocked",
      block_reason: "decision_needed",
      current_stage: "navrh",
      ...state,
    },
    recent_messages: [],
  } as unknown as PipelineBoard;
}

const PROPOSAL = {
  key: "oznamenie",
  number: 2,
  label: "Len správcovi systému",
  why: "Obsluha faktúru vidí v rade.",
  instruction: null,
  option_id: "b",
  free_text: null,
  manazer: "Týka sa peňazí zákazníka.",
};

beforeEach(() => {
  api.getAgreementApi.mockReset();
});
afterEach(() => vi.useRealTimers());

describe("the agreement in Riadiace centrum", () => {
  it("while Poradca assesses the cards, it says the round and the cards wait", async () => {
    api.getAgreementApi.mockResolvedValue({
      kind: "cards",
      round: 2,
      rounds: 5,
      outcome: "asking",
      reason: null,
      proposals: [],
    });
    render(
      <AgreementBar
        board={board(["decide", "ask"])}
        versionId="v1"
        onBoard={vi.fn()}
      />,
    );

    expect(await screen.findByRole("status")).toHaveTextContent(
      "Poradca posudzuje karty rozhodnutí — kolo 2 z 5. Staviteľ a Poradca sa dohodnú sami; ich rozhovor je vyššie.",
    );
    expect(screen.queryByTestId("cards")).toBeNull();
  });

  it("asks again while Poradca answers, and the cards come when he is done", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    api.getAgreementApi
      .mockResolvedValueOnce({
        kind: "cards",
        round: 1,
        rounds: 5,
        outcome: "asking",
        reason: null,
        proposals: [],
      })
      .mockResolvedValue({
        kind: "cards",
        round: 1,
        rounds: 5,
        outcome: "manazer",
        reason: "Karty pre Manažéra: karta 2.",
        proposals: [PROPOSAL],
      });
    render(
      <AgreementBar
        board={board(["decide"])}
        versionId="v1"
        onBoard={vi.fn()}
      />,
    );
    await screen.findByRole("status");

    await act(async () => {
      await vi.advanceTimersByTimeAsync(3000);
    });

    expect(await screen.findByTestId("cards")).toHaveTextContent(
      "oznamenie: Len správcovi systému — Týka sa peňazí zákazníka.",
    );
    // DEV-680 — the cards say on each card that the Manažér decides it; the sentence stays once, in the conversation.
    expect(screen.queryByRole("note")).toBeNull();
  });

  // DEV-640: while Poradca assesses, the board offers nothing — the bar is drawn from the state.
  it("a Špecifikácia Poradca assesses is said, while the board offers nothing", async () => {
    api.getAgreementApi.mockResolvedValue({
      kind: "spec",
      round: 1,
      rounds: 5,
      outcome: "asking",
      reason: null,
      proposals: [],
    });
    render(
      <AgreementBar
        board={board([], {
          status: "awaiting_manazer",
          block_reason: null,
          current_stage: "priprava",
        })}
        versionId="v1"
        onBoard={vi.fn()}
      />,
    );

    expect(await screen.findByRole("status")).toHaveTextContent(
      "Poradca posudzuje Špecifikáciu — kolo 1 z 5.",
    );
    expect(screen.queryByTestId("cards")).toBeNull();
  });

  it("no agreement there — the cards one by one as before, without proposals", async () => {
    api.getAgreementApi.mockResolvedValue(null);
    render(
      <AgreementBar
        board={board(["decide"])}
        versionId="v1"
        onBoard={vi.fn()}
      />,
    );

    expect(await screen.findByTestId("cards")).toBeEmptyDOMElement();
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("where the agreement never works, it does not even ask", () => {
    render(
      <AgreementBar
        board={board(["schvalit"], {
          status: "awaiting_manazer",
          block_reason: null,
          current_stage: "vizual",
        })}
        versionId="v1"
        onBoard={vi.fn()}
      />,
    );

    expect(api.getAgreementApi).not.toHaveBeenCalled();
  });
});


describe("DEV-680 — the sentence about the Manažér's cards is on the screen once", () => {
  it("an agreement the Manažér decides for another reason still says why", async () => {
    api.getAgreementApi.mockResolvedValue({
      kind: "specification",
      round: 5,
      rounds: 5,
      outcome: "escalated",
      reason: "Staviteľ a Poradca sa nedohodli ani v piatom kole.",
      proposals: [],
    });
    render(<AgreementBar board={board(["schvalit"])} versionId="v1" onBoard={vi.fn()} />);

    expect(await screen.findByRole("note")).toHaveTextContent("Staviteľ a Poradca sa nedohodli ani v piatom kole.");
  });
});
