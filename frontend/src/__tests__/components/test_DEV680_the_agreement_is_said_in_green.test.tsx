/**
 * DEV-680 — on a card only the Manažér decides, the agreement of the Staviteľ and Poradca is said in green and one purple
 * „Schváliť dohodnuté riešenie“ approves it; without agreement each proposal stands with who made it.
 *
 * 08.12.2026, NEX Finance 0.2.0: two purple buttons with the same answer. Director: „…treba zelenou farbou uviesť, že
 * agenti sa dohodli a podtým umiestniť fialovou, že je to otázka, čo musím ja schváliť.“ — „Súhlasím, implementuj
 * DEV-678, DEV-679 a DEV-680.“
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
});

function bar(option: "a" | "b") {
  return render(
    <MemoryRouter>
      <DecisionCardsBar board={board()} versionId="v1" onBoard={vi.fn()} proposals={{ d1: proposal(option) }} />
    </MemoryRouter>,
  );
}

beforeEach(() => {
  postPipelineActionApi.mockReset().mockResolvedValue(board());
});

describe("the agreement on the Manažér's card (DEV-680)", () => {
  it("is said in green above the purple question, and one button approves the agreed solution", async () => {
    bar("a");

    const agreed = screen.getByTestId("agents-agreed");
    const mine = screen.getByTestId("manazer-only");
    expect(agreed).toHaveTextContent("Staviteľ a Poradca sa zhodli: Rovnako ako prvý rok");
    expect(agreed.className).toContain("success");
    expect(agreed.compareDocumentPosition(mine) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(mine).toHaveTextContent("Rozhoduješ ty, lebo ide o: Peniaze — cena licencie po roku");
    expect(within(mine).getAllByRole("button").map((b) => b.textContent)).toEqual(["Schváliť dohodnuté riešenie"]);

    fireEvent.click(within(mine).getByRole("button", { name: "Schváliť dohodnuté riešenie" }));
    await waitFor(() =>
      expect(postPipelineActionApi).toHaveBeenCalledWith("v1", {
        action: "decide",
        payload: { decision_key: "d1", option_id: "a", note: "Uveď to aj v Aktualizáciách." },
      }),
    );
  });

  it("without agreement there is no green line and each proposal names who made it", () => {
    bar("b");

    expect(screen.queryByTestId("agents-agreed")).toBeNull();
    const mine = screen.getByTestId("manazer-only");
    expect(mine).toHaveTextContent("Staviteľ navrhuje: Rovnako ako prvý rok");
    expect(mine).toHaveTextContent("Poradca navrhuje: O 10 % menej");
    expect(within(mine).getAllByRole("button").map((b) => b.textContent)).toEqual([
      "Schváliť návrh Staviteľa",
      "Schváliť návrh Poradcu",
    ]);
  });
});
