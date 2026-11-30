/**
 * DEV-557 — a Špecifikácia or a plan the agreement left to the Manažér says the next step: Poradca's advice in a
 * sentence, his own words, and — when he does not recommend it — „Vrátiť Staviteľovi s bodmi Poradcu“ in one click.
 * 30.11.2026 NEX DualBook 0.2.0, the Director: „ešte stále nie je mi jasné, aký je ďaľší krok.“
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

const { api, pipeline } = vi.hoisted(() => ({
  api: { getAgreementApi: vi.fn() },
  pipeline: { postPipelineActionApi: vi.fn() },
}));
vi.mock("@/services/api/agreement", () => api);
vi.mock("@/services/api/pipeline", () => pipeline);
vi.mock("@/components/controlCenter/DecisionCardsBar", () => ({ default: () => null }));

import AgreementBar from "@/components/controlCenter/AgreementBar";
import type { PipelineBoard } from "@/services/api/pipeline";

const board = (actions: string[]) =>
  ({
    available_actions: actions,
    state: { status: "awaiting_manazer", block_reason: null, current_stage: "navrh" },
    recent_messages: [],
  }) as unknown as PipelineBoard;

const WORDS = "Návrh zatiaľ neodporúčam schváliť. Takmer všetko sedí, ale oprava opravného dokladu by v kóde nefungovala.";
const BRIEF = `Poradca Návrh (plán stavby) neodporučil schváliť. Zapracuj jeho body a daj Návrh (plán stavby) posúdiť znova. Jeho posúdenie:\n\n${WORDS}`;
const REASON = "Toto rozhoduje len Manažér: Návrh mení štruktúru databázy.";
const agreement = (over: Record<string, unknown>) => ({
  kind: "plan",
  round: 1,
  rounds: 5,
  outcome: "manazer",
  reason: REASON,
  proposals: [],
  advice: "return",
  advice_words: WORDS,
  return_brief: BRIEF,
  ...over,
});

beforeEach(() => {
  api.getAgreementApi.mockReset();
  pipeline.postPipelineActionApi.mockReset().mockResolvedValue(board([]));
});

describe("the next step of a phase left to the Manažér", () => {
  it("says Poradca advises sending it back, in his words, and sends it back with his points in one click", async () => {
    api.getAgreementApi.mockResolvedValue(agreement({}));
    const onBoard = vi.fn();
    render(<AgreementBar board={board(["schvalit", "uprav"])} versionId="v1" onBoard={onBoard} />);

    const step = await screen.findByRole("region", { name: "Ďalší krok" });
    expect(step).toHaveTextContent("Ďalší krok je tvoj");
    expect(step).toHaveTextContent("Poradca odporúča Návrh zatiaľ neschvaľovať a vrátiť ho Staviteľovi na doplnenie.");
    expect(step).toHaveTextContent(`Poradca: „${WORDS}“`);
    expect(step).toHaveTextContent(`Prečo rozhoduješ ty: ${REASON}`);
    fireEvent.click(within(step).getByRole("button", { name: "Vrátiť Staviteľovi s bodmi Poradcu" }));

    await waitFor(() =>
      expect(pipeline.postPipelineActionApi).toHaveBeenCalledWith("v1", {
        action: "uprav",
        payload: { comment: BRIEF },
      }),
    );
    expect(onBoard).toHaveBeenCalled();
  });

  it("when Poradca agrees, it says to approve it below and sends nothing back", async () => {
    api.getAgreementApi.mockResolvedValue(agreement({ advice: "approve", return_brief: null, kind: "spec" }));
    render(<AgreementBar board={board(["approve_spec", "uprav"])} versionId="v1" onBoard={vi.fn()} />);

    const step = await screen.findByRole("region", { name: "Ďalší krok" });
    expect(step).toHaveTextContent("Poradca so schválením súhlasí — ak súhlasíš aj ty, schváľ Špecifikáciu tlačidlom nižšie.");
    expect(within(step).queryByRole("button")).toBeNull();
  });

  it("no return where the board does not offer the edit", async () => {
    api.getAgreementApi.mockResolvedValue(agreement({}));
    render(<AgreementBar board={board(["schvalit"])} versionId="v1" onBoard={vi.fn()} />);

    const step = await screen.findByRole("region", { name: "Ďalší krok" });
    expect(within(step).queryByRole("button")).toBeNull();
  });

  it("without Poradca's advice, only why the Manažér decides is said, as before", async () => {
    api.getAgreementApi.mockResolvedValue(agreement({ advice: null, advice_words: null, return_brief: null }));
    render(<AgreementBar board={board(["schvalit", "uprav"])} versionId="v1" onBoard={vi.fn()} />);

    expect(await screen.findByRole("note")).toHaveTextContent(REASON);
    expect(screen.queryByRole("region", { name: "Ďalší krok" })).toBeNull();
  });
});
