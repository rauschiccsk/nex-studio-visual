/**
 * DEV-547 — the dialog of the Staviteľ and Poradca in Riadiace centrum: a strip above the decisions with the topic being
 * talked over, and a window with every topic in the cockpit's colours — a glance of the rounds when folded, the words
 * when open, the reason and „Schváliť“ where the Manažér decides.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

const { api, pipeline } = vi.hoisted(() => ({
  api: { getAgreementDialogApi: vi.fn() },
  pipeline: { postPipelineActionApi: vi.fn() },
}));
vi.mock("@/services/api/agreement", () => api);
vi.mock("@/services/api/pipeline", () => pipeline);

import AgreementDialog from "@/components/controlCenter/AgreementDialog";
import type { PipelineBoard } from "@/services/api/pipeline";

const turn = (round: number, outcome: string, poradca = "Navrhujem B.", reason: string | null = null) => ({
  round,
  builder: `Karta 1: Export? — navrhujem: A (kolo ${round})`,
  poradca,
  outcome,
  reason,
});
const CARDS = { kind: "cards", stage: "navrh", title: "Export?", status: "agreed", rounds: [turn(1, "agreed"), turn(2, "agreed")] };
const REASON = "Toto rozhoduje len Manažér: Peniaze — cena licencie";
const SPEC = {
  kind: "spec",
  stage: "priprava",
  title: "Špecifikácia",
  status: "manazer",
  rounds: [turn(1, "manazer", "Treba rozhodnutie o cene.", REASON)],
};
const board = (actions: string[]) => ({ available_actions: actions, recent_messages: [] }) as unknown as PipelineBoard;

function show(topics: unknown[], actions: string[] = [], onBoard = vi.fn()) {
  api.getAgreementDialogApi.mockResolvedValue(topics);
  return render(<AgreementDialog board={board(actions)} versionId="v1" onBoard={onBoard} />);
}

async function openWindow() {
  fireEvent.click(await screen.findByRole("button", { name: /Celý dialóg/ }));
  return screen.getByRole("dialog", { name: "Dialóg Staviteľa a Poradcu" });
}

beforeEach(() => {
  api.getAgreementDialogApi.mockReset();
  pipeline.postPipelineActionApi.mockReset().mockResolvedValue(board([]));
});
afterEach(() => vi.useRealTimers());

describe("the strip above the decisions", () => {
  it("shows the topic being talked over, how it went, its last two words and why the Manažér decides", async () => {
    show([CARDS, SPEC]);
    const strip = await screen.findByRole("region", { name: "Dialóg Staviteľa a Poradcu" });

    expect(within(strip).getByRole("heading")).toHaveTextContent("Špecifikácia");
    expect(strip).toHaveTextContent("Dialóg Staviteľa a Poradcu · 1 kolo · rozhoduje Manažér");
    expect(strip.querySelector('[data-tone="stavitel"]')).toHaveTextContent("Staviteľ: Karta 1: Export? — navrhujem: A (kolo 1)");
    expect(strip.querySelector('[data-tone="poradca"]')).toHaveTextContent("Poradca: Treba rozhodnutie o cene.");
    expect(strip.querySelector('[data-tone="manazer"]')).toHaveTextContent(REASON);
    expect(within(strip).getByRole("button", { name: "Celý dialóg (2 témy)" })).toBeInTheDocument();
  });

  it("has no approval of its own — the bar of the Špecifikácia below has it", async () => {
    show([SPEC], ["approve_spec"]);
    const strip = await screen.findByRole("region", { name: "Dialóg Staviteľa a Poradcu" });

    expect(within(strip).queryByRole("button", { name: "Schváliť" })).toBeNull();
  });

  it("a disagreement ends red with its reason, and Poradca answering is asked again", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    api.getAgreementDialogApi
      .mockResolvedValueOnce([{ ...CARDS, status: "poradca", rounds: [turn(1, "asking", "")] }])
      .mockResolvedValue([{ ...CARDS, status: "disagreed", rounds: [turn(1, "escalated", "B.", "Nedohodli sa ani po 5 kolách.")] }]);
    render(<AgreementDialog board={board([])} versionId="v1" onBoard={vi.fn()} />);
    const strip = await screen.findByRole("region", { name: "Dialóg Staviteľa a Poradcu" });
    expect(strip.querySelector('[data-tone="poradca"]')).toHaveTextContent("Poradca: odpovedá…");

    await act(async () => {
      await vi.advanceTimersByTimeAsync(3000);
    });

    expect(await screen.findByText("Nedohodli sa — Nedohodli sa ani po 5 kolách.")).toBeInTheDocument();
  });

  it("a fault of the cockpit ends in a red ring, says it waits for the fix and names the ticket", async () => {
    const reason = "Chyba kokpitu — tiket DEV-551; vývoj čaká na opravu.";
    show([{ ...CARDS, status: "cockpit", rounds: [turn(1, "cockpit", "Kontrola kokpitu je chybná.", reason)] }]);
    const strip = await screen.findByRole("region", { name: "Dialóg Staviteľa a Poradcu" });

    expect(strip).toHaveTextContent("1 kolo · chyba kokpitu — čaká na opravu");
    expect(strip.querySelector('[data-tone="cockpit"]')).toHaveTextContent(reason);
    const dots = within(strip).getByTestId("dots").querySelectorAll(".rounded-full");
    expect(dots[dots.length - 1]?.className).toContain("ring-[var(--color-state-error-fg)]");
  });

  it("without any topic there is no dialog", async () => {
    const { container } = show([]);
    await waitFor(() => expect(api.getAgreementDialogApi).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });
});

describe("the window of the whole dialog", () => {
  it("folded, a topic says at a glance how it went; the newest is open with the words in their colours", async () => {
    show([CARDS, SPEC]);
    const dialog = await openWindow();

    const cards = within(dialog).getByRole("button", { name: /Export\?/ });
    expect(cards).toHaveAttribute("aria-expanded", "false");
    expect(cards).toHaveTextContent("2 kolá · dohodnuté");
    // a yellow and a blue dot per round, and the colour it ended in
    expect(within(cards).getByTestId("dots").querySelectorAll(".rounded-full")).toHaveLength(5);

    const spec = within(dialog).getByRole("button", { name: /Špecifikácia/ });
    expect(spec).toHaveAttribute("aria-expanded", "true");
    const opened = spec.parentElement as HTMLElement;
    expect(opened.querySelector('[data-tone="stavitel"]')).toHaveTextContent("Staviteľ · kolo 1");
    expect(opened.querySelector('[data-tone="poradca"]')).toHaveTextContent("Treba rozhodnutie o cene.");
    expect(opened.querySelector('[data-tone="manazer"]')).toHaveTextContent(REASON);
    expect(within(dialog).getByRole("list", { name: "Farby" })).toHaveTextContent(
      "StaviteľPoradcadohodnuténedohodli sarozhoduje Manažérchyba kokpitu",
    );
  });

  it("opening an agreed topic shows its rounds and the green end", async () => {
    show([CARDS, SPEC]);
    const dialog = await openWindow();

    fireEvent.click(within(dialog).getByRole("button", { name: /Export\?/ }));

    const opened = within(dialog).getByRole("button", { name: /Export\?/ }).parentElement as HTMLElement;
    expect(opened.querySelectorAll('[data-tone="stavitel"]')).toHaveLength(2);
    expect(opened.querySelector('[data-tone="agreed"]')).toHaveTextContent("Dohodli sa.");
  });

  it("Schváliť approves the Špecifikácia where the Manažér decides and the board offers it, and the window closes", async () => {
    const onBoard = vi.fn();
    show([SPEC], ["approve_spec", "uprav"], onBoard);
    const dialog = await openWindow();

    fireEvent.click(within(dialog).getByRole("button", { name: "Schváliť" }));

    await waitFor(() =>
      expect(pipeline.postPipelineActionApi).toHaveBeenCalledWith("v1", { action: "approve_spec", payload: {} }),
    );
    expect(onBoard).toHaveBeenCalled();
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("no Schváliť where the board does not offer the approval", async () => {
    show([SPEC], ["uprav"]);
    const dialog = await openWindow();

    expect(within(dialog).queryByRole("button", { name: "Schváliť" })).toBeNull();
  });

  it("closes with its button and with Escape", async () => {
    show([CARDS]);
    fireEvent.click(within(await openWindow()).getByRole("button", { name: "Zavrieť" }));
    expect(screen.queryByRole("dialog")).toBeNull();

    await openWindow();
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});
