/**
 * DEV-1037 — while Tester UAT runs, its steps stand in the same panel as „Živá aktivita agenta“ in Riadiace centrum, in
 * the words the backend gives each step — never the browser command; a card's steps under its number on the UAT page.
 *
 * 29.12.2026 the bar listed „click role=row[name~='BAV-2026-01-00012'] >> role=button[name='Otvoriť']“. Director: „tam
 * kde beží práca agenta chcel by som aby vyzerala tak ako máme urobenú "ŽIVÚ KOMUNIKÁCIU" agenta v Riadiacom centre.“
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

import PipelineActivityFeed from "@/components/cockpit/PipelineActivityFeed";
import SkusacBar from "@/components/deploy/SkusacBar";
import { activityOf } from "@/lib/skusac";
import type { SkusacRun } from "@/types/deploy";
import { asTheServerAnswers, type RunWithoutLeft } from "@/__tests__/skusacRunAnswer";

const step = (card: string, target: string, tool = "click") => ({ card, tool, target, at: "2026-12-29T18:00:00Z" });

function run(over: Partial<RunWithoutLeft> = {}): SkusacRun {
  return asTheServerAnswers({
    id: "run-1",
    customer_id: "mager",
    version_number: "0.8.2",
    status: "running",
    cards: ["Prílohy e-mailu", "Spotreba AI"],
    current: "Spotreba AI",
    started_by: "Manažér",
    error: null,
    created_at: "2026-12-29T18:00:00Z",
    started_at: "2026-12-29T18:00:01Z",
    finished_at: null,
    steps: [
      step("Prílohy e-mailu", "prihlasuje sa ako správca", "sign_in"),
      step("Prílohy e-mailu", "číta obrazovku", "read"),
      step("Prílohy e-mailu", "číta obrazovku", "read"),
      step("Spotreba AI", "klikne na tlačidlo „Nastavenia“"),
    ],
    results: [],
    come_backs: [],
    ...over,
  });
}

const NUMBERS: Record<string, number> = { "Prílohy e-mailu": 3, "Spotreba AI": 7 };
const numberOf = (title: string) => NUMBERS[title];

function bar(r: SkusacRun) {
  return render(
    <SkusacBar control={{ run: r, error: null, busy: false, start: vi.fn(), stop: vi.fn() }} numberOf={numberOf} />,
  );
}

/** The panel's lines as the Manažér reads them. */
function lines() {
  return Array.from(document.querySelectorAll("li")).map((li) => li.textContent);
}

describe("Tester in the live activity panel (DEV-1037)", () => {
  it("says each step in human words under the card it belongs to, a run of the same step as one line", () => {
    bar(run());

    expect(screen.getByText("Živá aktivita Testera")).toBeInTheDocument();
    expect(lines()).toEqual([
      "Karta 3. „Prílohy e-mailu“",
      "prihlasuje sa ako správca",
      "číta obrazovku (×2)",
      "Karta 7. „Spotreba AI“",
      "klikne na tlačidlo „Nastavenia“",
    ]);
    expect(document.body.textContent).not.toMatch(/sign_in|click|read /);
    // DEV-1037 point 4 — above the panel: the card it tries and the button that stops it.
    expect(screen.getByText(/Skúša kartu 7\. „Spotreba AI“/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Zastaviť Testera" })).toBeInTheDocument();
  });

  it("before its first step the panel says Tester is starting", () => {
    bar(run({ steps: [], current: null }));

    expect(screen.getByText("Živá aktivita Testera")).toBeInTheDocument();
    expect(screen.getByText("Tester štartuje…")).toBeInTheDocument();
  });

  it("a run that ended shows no panel", () => {
    bar(run({ status: "done", current: null, finished_at: "2026-12-29T18:30:00Z" }));

    expect(screen.queryByText("Živá aktivita Testera")).not.toBeInTheDocument();
  });

  it("a card the page does not number is named by its title", () => {
    expect(activityOf(run({ steps: [step("Iná karta", "obnovuje stránku", "reload")] }), numberOf)).toEqual([
      { kind: "text", line: "Karta „Iná karta“" },
      { kind: "tool", line: "obnovuje stránku" },
    ]);
  });
});

describe("the live activity panel scrolls itself, never the page (DEV-1037)", () => {
  const scrollTop = Object.getOwnPropertyDescriptor(HTMLElement.prototype, "scrollTop");
  const scrollHeight = Object.getOwnPropertyDescriptor(HTMLElement.prototype, "scrollHeight");
  const scrolledTo = vi.fn();
  const pageScroll = vi.fn();

  beforeEach(() => {
    Object.defineProperty(HTMLElement.prototype, "scrollTop", { configurable: true, get: () => 0, set: scrolledTo });
    Object.defineProperty(HTMLElement.prototype, "scrollHeight", { configurable: true, get: () => 480 });
    Element.prototype.scrollIntoView = pageScroll;
  });
  afterEach(() => {
    if (scrollTop) Object.defineProperty(HTMLElement.prototype, "scrollTop", scrollTop);
    if (scrollHeight) Object.defineProperty(HTMLElement.prototype, "scrollHeight", scrollHeight);
    delete (Element.prototype as { scrollIntoView?: unknown }).scrollIntoView;
    scrolledTo.mockReset();
    pageScroll.mockReset();
  });

  it("goes to its newest line inside its own box", () => {
    render(<PipelineActivityFeed activity={[{ kind: "tool", line: "číta obrazovku" }]} title="Živá aktivita Testera" />);

    expect(scrolledTo).toHaveBeenCalledWith(480);
    expect(pageScroll).not.toHaveBeenCalled();
  });

  it("without a title it is still the agent's panel of Riadiace centrum", () => {
    render(<PipelineActivityFeed activity={[]} />);

    expect(screen.getByText("Živá aktivita agenta")).toBeInTheDocument();
    expect(screen.getByText("Agent štartuje…")).toBeInTheDocument();
  });
});
