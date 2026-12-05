/**
 * DEV-640 — while Poradca assesses the plan, the board offers nothing (the backend holds every button back). The bar
 * still says where the round stands and that nothing is approved meanwhile; once the round ends, the board is read again
 * so the buttons come with Poradca's answer.
 *
 * Director 05.12.2026, NEX Manager 1.9.0: „poradca ešte rozmýšľa ale systém už dáva možnosť schváliť. Následne Poradca
 * nesúhlasil a možnosť schválenia zmizol ale istý čas tam bol a bolo by možné kliknúť na to“.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, screen } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

const { agreementApi, pipelineApi } = vi.hoisted(() => ({
  agreementApi: { getAgreementApi: vi.fn() },
  pipelineApi: { getPipelineBoardApi: vi.fn(), postPipelineActionApi: vi.fn() },
}));
vi.mock("@/services/api/agreement", () => agreementApi);
vi.mock("@/services/api/pipeline", () => pipelineApi);

import AgreementBar from "@/components/controlCenter/AgreementBar";
import type { PipelineBoard } from "@/services/api/pipeline";

/** The plan stop while Poradca assesses it — the board offers nothing. */
const ASSESSED_PLAN = {
  available_actions: [],
  state: { status: "awaiting_manazer", block_reason: null, current_stage: "navrh" },
  recent_messages: [],
} as unknown as PipelineBoard;

const ASKING = { kind: "plan", round: 1, rounds: 5, outcome: "asking", reason: null, proposals: [] };
const LEFT_TO_MANAZER = {
  ...ASKING,
  outcome: "manazer",
  reason: "Poradca s Návrhom súhlasí. Návrh mení štruktúru databázy a tú schvaľuješ ty.",
};

beforeEach(() => {
  agreementApi.getAgreementApi.mockReset();
  pipelineApi.getPipelineBoardApi.mockReset();
});
afterEach(() => vi.useRealTimers());

describe("Riadiace centrum while Poradca assesses (DEV-640)", () => {
  it("says Poradca assesses the plan and that nothing is approved meanwhile, though the board offers nothing", async () => {
    agreementApi.getAgreementApi.mockResolvedValue(ASKING);

    render(<AgreementBar board={ASSESSED_PLAN} versionId="v1" onBoard={vi.fn()} />);

    expect(await screen.findByRole("status")).toHaveTextContent(
      "Poradca posudzuje Návrh — kolo 1 z 5. Staviteľ a Poradca sa dohodnú sami; ich rozhovor je vyššie. Kým Poradca " +
        "neodpovie, nič sa neschvaľuje ani neposiela ďalej — tlačidlá prídu s jeho odpoveďou.",
    );
  });

  it("reads the board again the moment the round ends, and hands it up", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    agreementApi.getAgreementApi.mockResolvedValueOnce(ASKING).mockResolvedValue(LEFT_TO_MANAZER);
    const after = { ...ASSESSED_PLAN, available_actions: ["schvalit", "uprav"] } as unknown as PipelineBoard;
    pipelineApi.getPipelineBoardApi.mockResolvedValue(after);
    const onBoard = vi.fn();
    render(<AgreementBar board={ASSESSED_PLAN} versionId="v1" onBoard={onBoard} />);
    await screen.findByRole("status");
    expect(pipelineApi.getPipelineBoardApi).not.toHaveBeenCalled();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(3000);
    });

    expect(pipelineApi.getPipelineBoardApi).toHaveBeenCalledTimes(1);
    expect(pipelineApi.getPipelineBoardApi).toHaveBeenCalledWith("v1");
    expect(onBoard).toHaveBeenCalledWith(after);
  });

  it("a round already over when first read sends no extra read of the board", async () => {
    agreementApi.getAgreementApi.mockResolvedValue(LEFT_TO_MANAZER);

    render(<AgreementBar board={ASSESSED_PLAN} versionId="v1" onBoard={vi.fn()} />);

    expect(await screen.findByRole("note")).toHaveTextContent("Poradca s Návrhom súhlasí.");
    expect(pipelineApi.getPipelineBoardApi).not.toHaveBeenCalled();
  });
});
