/**
 * DEV-1075 — data no screen can make come from a program of the version's test set, which Skúšač UAT runs before the
 * card: the card says so, and the overview before the test no longer warns that the guide does not say how to prepare
 * them.
 *
 * 29.12.2026 NEX DualBook 0.8.2 at MÁGERSTAV: seven cards of the VAT closing ended „Pre človeka“ — the ledger in UAT
 * started on 1.12.2026 and no VAT period was over.
 */
import { describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

vi.mock("@/services/api/deploy", () => ({ downloadUatTestFile: vi.fn(), downloadUatTestSet: vi.fn() }));

import { CardPreparation, PreparationOverview } from "@/components/deploy/UatPreparation";

const CLOSING = {
  title: "Uzávierka DPH za skončené obdobie",
  data: "evidencia s už skončeným obdobím DPH",
  programs: ["skuska/skoncene-obdobie.py"],
  steps: ["Otvor Uzávierky DPH."],
  expected: ["Obdobie 11/2026 je uzavreté."],
};
const SAID =
  "Údaje, ktoré obrazovky nevytvoria, pripraví program skúšobnej sady skoncene-obdobie.py — Skúšač UAT ho spustí sám pred kartou.";

describe("DEV-1075 — a card says its data program", () => {
  it("the card with only a program says who prepares its data", () => {
    render(<CardPreparation change={CLOSING} slug="nex-dualbook" version="0.8.2" />);

    const panel = screen.getByRole("region", { name: "Príprava" });
    expect(within(panel).getByText(SAID)).toBeInTheDocument();
    expect(within(panel).queryByRole("button")).not.toBeInTheDocument();
  });

  it("the overview names the program instead of warning that nothing says how", () => {
    render(<PreparationOverview changes={[{ ...CLOSING, version: "0.8.2" }]} slug="nex-dualbook" />);

    const list = screen.getByRole("list", { name: "Čo pripraviť" });
    expect(within(list).getByText("program skoncene-obdobie.py — spustí ho Skúšač UAT")).toBeInTheDocument();
    expect(screen.queryByText("Návod nehovorí, ako údaje pripraviť.")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /skúšobnú sadu/ })).not.toBeInTheDocument();
  });

  it("a card whose only preparation is a program is in the overview too", () => {
    render(<PreparationOverview changes={[{ ...CLOSING, data: null, version: "0.8.2" }]} slug="nex-dualbook" />);

    expect(screen.getByText("Príprava skúšky — údaje potrebuje 1 z 1 zmien")).toBeInTheDocument();
    expect(screen.getByText("program skoncene-obdobie.py — spustí ho Skúšač UAT")).toBeInTheDocument();
  });

  it("a card without a program says nothing about one", () => {
    const { container } = render(
      <CardPreparation change={{ ...CLOSING, programs: [] }} slug="nex-dualbook" version="0.8.2" />,
    );

    expect(container).toBeEmptyDOMElement();
  });
});
