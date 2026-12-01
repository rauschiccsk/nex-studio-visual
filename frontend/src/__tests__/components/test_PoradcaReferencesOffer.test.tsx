/**
 * DEV-513 — a project's Poradca offers documents from the internet and „Stiahnuť do projektu“ downloads them into the
 * project. 25.11.2026 NEX DualBook was founded without the bank's integration manual, left to the Manažér by hand.
 *
 * DEV-514 — the answer says under itself what became of each document, read from the server: „sťahujem…“ while the
 * download runs, then „stiahnuté (veľkosť)“ or „nestiahnuté: dôvod“, after a reload too. Director 26.11.2026: „bolo by
 * dobre ak po stiahnutí by som videl že sa to podarilo“.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

import PoradcaReferencesOffer, { POLL_MS } from "@/components/poradca/PoradcaReferencesOffer";
import { answerForDisplay } from "@/lib/poradcaAnswer";
import { handOffOffer } from "@/lib/poradcaHandoff";
import type { PoradcaMessage } from "@/types/poradca";

const { addMock, stateMock } = vi.hoisted(() => ({ addMock: vi.fn(), stateMock: vi.fn() }));

vi.mock("@/services/api/poradca", () => ({ addPoradcaReferencesApi: addMock, getPoradcaReferencesStateApi: stateMock }));

const BANK = {
  path: "docs/reference/banka/businessnet-connect-prirucka.pdf",
  url: "https://www.unicreditbank.sk/c/prirucka-2026.pdf",
  description: "Integračná príručka BusinessNet Connect",
};

function state(kind: "not_yet" | "downloaded" | "failed", running = false, extra: object = {}) {
  return { running, items: [{ ...BANK, state: kind, size: null, said: null, ...extra }] };
}

async function settle() {
  await act(async () => {
    await Promise.resolve();
  });
}

describe("PoradcaReferencesOffer (DEV-513, DEV-514)", () => {
  beforeEach(() => {
    addMock.mockReset();
    stateMock.mockReset();
  });
  afterEach(() => vi.useRealTimers());

  it("downloads on a click and says under the answer that the document came, with its size", async () => {
    vi.useFakeTimers();
    stateMock
      .mockResolvedValueOnce(state("not_yet"))
      .mockResolvedValueOnce(state("not_yet", true))
      .mockResolvedValue(state("downloaded", false, { size: 667_179 }));
    addMock.mockResolvedValue({ started: true, count: 1 });
    render(<PoradcaReferencesOffer messageId="m1" references={[BANK]} />);
    await settle();

    const offer = screen.getByRole("region", { name: "Podklady na stiahnutie" });
    expect(within(offer).getByRole("link", { name: BANK.description })).toHaveAttribute("href", BANK.url);
    fireEvent.click(screen.getByRole("button", { name: "Stiahnuť do projektu" }));
    await settle();
    expect(addMock).toHaveBeenCalledWith("m1");
    expect(within(offer).getByText(/— sťahujem…/)).toBeInTheDocument();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(POLL_MS);
    });
    expect(within(offer).getByText(/— sťahujem…/)).toBeInTheDocument();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(POLL_MS);
    });

    expect(within(offer).getByText("— stiahnuté (652 kB)")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Stiahnuť do projektu" })).toBeNull();
  });

  it("after a reload the answer still says the document came — nothing to click", async () => {
    stateMock.mockResolvedValue(state("downloaded", false, { size: 900 }));
    render(<PoradcaReferencesOffer messageId="m1" references={[BANK]} />);

    expect(await screen.findByText("— stiahnuté (900 B)")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Stiahnuť do projektu" })).toBeNull();
  });

  it("a document that did not come says why and can be tried again", async () => {
    stateMock.mockResolvedValue(state("failed", false, { said: "Server vrátil 404 — súbor na tej adrese nie je." }));
    render(<PoradcaReferencesOffer messageId="m1" references={[BANK]} />);

    expect(await screen.findByText("— nestiahnuté: Server vrátil 404 — súbor na tej adrese nie je.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Stiahnuť do projektu" })).toBeInTheDocument();
  });

  it("says to try again when a download for the project is already going on", async () => {
    stateMock.mockResolvedValue(state("not_yet"));
    addMock.mockResolvedValue({ started: false, count: 1 });
    render(<PoradcaReferencesOffer messageId="m1" references={[BANK]} />);

    fireEvent.click(await screen.findByRole("button", { name: "Stiahnuť do projektu" }));

    expect(
      await screen.findByText("NEX Studio Visual práve sťahuje podklady projektu — keď skončí, stlač „Stiahnuť do projektu“ znova."),
    ).toBeInTheDocument();
  });

  it("the raw list is not in the answer's text — it is drawn under the answer", () => {
    const shown = answerForDisplay(
      "Príručku doplním.\n\n<podklady>\ndocs/reference/a.pdf | https://x.sk/a.pdf | Príručka\n</podklady>\n\nViac netreba.",
    );
    expect(shown).not.toMatch(/podklady|x\.sk\/a\.pdf/);
    expect(shown).toMatch(/Príručku doplním\.[\s\S]*Viac netreba\./);
  });

  it("an answer whose list is not complete hands nothing on", () => {
    const message = {
      id: "m2",
      author: "poradca",
      content: "Pokyn.",
      status: "done",
      instruction: "Urob to.",
      incomplete_references: "Kokpit neponúka odpoveď, ktorej zoznam podkladov z internetu nie je úplný: …",
      choices: [],
    } as unknown as PoradcaMessage;

    expect(handOffOffer(message).instruction).toBeNull();
  });
});
