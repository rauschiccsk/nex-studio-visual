/**
 * DEV-548 — a card the agreement left to the Manažér: why it is his (a topic of the fixed list), in the cockpit's purple,
 * and „Schváliť“ for what the Staviteľ and Poradca recommend — one button when they agree, both when they do not.
 * Director 29.11.2026: „prosím vždy uviesť krátko aj príčinu prečo danú otázku musí schváliť Manažér. Nech je tam
 * tlačídlo "Schváliť".“
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import "@testing-library/jest-dom/vitest";

const { postPipelineActionApi } = vi.hoisted(() => ({ postPipelineActionApi: vi.fn() }));
vi.mock("@/services/api/pipeline", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/services/api/pipeline")>()),
  postPipelineActionApi,
}));

import DecisionCardsBar from "@/components/controlCenter/DecisionCardsBar";
import type { PipelineBoard } from "@/services/api/pipeline";

const DECISION = {
  key: "d1",
  question: "Koľko stojí licencia po roku?",
  options: [
    { id: "a", label: "Rovnako ako prvý rok", recommended: true },
    { id: "b", label: "O 10 % menej" },
  ],
};

function board(): PipelineBoard {
  return {
    available_actions: ["decide"],
    recent_messages: [
      {
        id: "m1",
        version_id: "v1",
        stage: "priprava",
        author: "ai_agent",
        recipient: "manazer",
        kind: "consultation",
        content: "Rozhodnutia.",
        status: "sent",
        seq: 10,
        created_at: "2026-11-29T10:00:00Z",
        payload: { consultation: { id: "c1", source: "priprava", decisions: [DECISION] } },
      },
    ],
  } as unknown as PipelineBoard;
}

const proposal = (option: "a" | "b") => ({
  key: "d1",
  number: 1,
  label: option === "a" ? "Rovnako ako prvý rok" : "O 10 % menej",
  why: "Zmluva to tak hovorí.",
  instruction: "Uveď to aj v Aktualizáciách.",
  option_id: option,
  free_text: null,
  manazer: "Peniaze — cena licencie po roku",
  category: "peniaze",
  tied_to: null as number | null,
});

function bar(option: "a" | "b", over: Partial<ReturnType<typeof proposal>> = {}) {
  return render(
    <MemoryRouter>
      <DecisionCardsBar board={board()} versionId="v1" onBoard={vi.fn()} proposals={{ d1: { ...proposal(option), ...over } }} />
    </MemoryRouter>,
  );
}

beforeEach(() => {
  postPipelineActionApi.mockReset().mockResolvedValue(board());
});

describe("the Manažér's card (DEV-548)", () => {
  it("says why it is his, in purple, and one Schváliť approves what both recommend with Poradca's instruction", async () => {
    bar("a");
    const block = screen.getByTestId("manazer-only");

    expect(block).toHaveTextContent("Rozhoduješ ty, lebo ide o: Peniaze — cena licencie po roku"); // DEV-680
    expect(block.className).toContain("var(--color-decision)"); // DEV-684: the theme's colour of the Manažér's decision (purple in Šedé)
    fireEvent.click(within(block).getByRole("button", { name: "Schváliť dohodnuté riešenie" })); // DEV-680

    await waitFor(() =>
      expect(postPipelineActionApi).toHaveBeenCalledWith("v1", {
        action: "decide",
        payload: { decision_key: "d1", option_id: "a", note: "Uveď to aj v Aktualizáciách." },
      }),
    );
    expect(within(block).getAllByRole("button")).toHaveLength(1);
  });

  it("when they do not agree, both proposals can be approved — the Staviteľ's as it stands", async () => {
    bar("b");
    const block = screen.getByTestId("manazer-only");

    // DEV-680 — each proposal stands with who made it; the buttons name whose proposal they approve.
    expect(block).toHaveTextContent("Poradca navrhuje: O 10 % menej");
    expect(block).toHaveTextContent("Staviteľ navrhuje: Rovnako ako prvý rok");
    expect(within(block).getByRole("button", { name: "Schváliť návrh Poradcu" })).toBeInTheDocument();
    fireEvent.click(within(block).getByRole("button", { name: "Schváliť návrh Staviteľa" }));

    await waitFor(() =>
      expect(postPipelineActionApi).toHaveBeenCalledWith("v1", {
        action: "decide",
        payload: { decision_key: "d1", option_id: "a" },
      }),
    );
  });

  // DEV-775 — Orthodox Register 0.2.0: the card waiting for the Manažér only through its tie to his card 1 came without
  // „Schváliť“. It says which card it is tied to, and its Schváliť sends the proposal.
  it("a card that waits for him through its tie names the card and approves what both recommend", async () => {
    bar("a", { manazer: "súvisí s kartou 1, ktorú rozhoduje Manažér", tied_to: 1, category: null as unknown as string });
    const block = screen.getByTestId("manazer-only");

    expect(block).toHaveTextContent("Rozhoduješ ty, lebo karta súvisí s kartou 1, ktorú rozhoduješ.");
    expect(block).not.toHaveTextContent("lebo ide o");
    fireEvent.click(within(block).getByRole("button", { name: "Schváliť dohodnuté riešenie" }));

    await waitFor(() =>
      expect(postPipelineActionApi).toHaveBeenCalledWith("v1", {
        action: "decide",
        payload: { decision_key: "d1", option_id: "a", note: "Uveď to aj v Aktualizáciách." },
      }),
    );
  });
});
