/**
 * DEV-603 — while the bar of Sprievodca leads the build and the Staviteľ simply works, the status strip of Riadiace
 * centrum does not repeat it: no „Pracuje na … — fáza …“, no sentence that he works — only how long the turn runs,
 * which Sprievodca does not say. Every other state keeps its words.
 *
 * Director 02.12.2026 (Riadiace centrum, NEX Inbox 2.0.0, Programovanie): the chip „Pracuje na NEX Inbox v2.0.0 —
 * fáza Programovanie“ and „Agent 'ai_agent' pracuje na fáze 'programovanie'. · pracuje sa 7 min“ under the bar of
 * Sprievodca — on hiding them: „Áno založ“. „Ak na obrazovke máme príliš veľa, a pritom málo albo vôbec nepotrebných
 * informácii to zhoršuje intuitívnosť aplikácie.“
 */
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

import HonestStatusStrip from "@/components/controlCenter/HonestStatusStrip";
import type { PipelineState } from "@/services/api/pipeline";

const SINCE = new Date(Date.now() - 7 * 60_000).toISOString();

function working(over: Partial<PipelineState> = {}): PipelineState {
  return {
    current_stage: "programovanie",
    status: "agent_working",
    next_action: "Staviteľ pracuje na fáze Programovanie.",
    working_since: SINCE,
    pause_reason: null,
    ...over,
  } as unknown as PipelineState;
}

function strip(state: PipelineState, guided: boolean) {
  return render(
    <HonestStatusStrip
      state={state}
      projectName="NEX Inbox"
      versionNumber="2.0.0"
      reconnecting={false}
      error={null}
      guided={guided}
    />,
  );
}

describe("the status strip under the bar of Sprievodca", () => {
  it("says only how long the Staviteľ works — the rest the bar says", () => {
    strip(working(), true);

    expect(screen.queryByText(/Pracuje na NEX Inbox/)).toBeNull();
    expect(screen.queryByText(/Staviteľ pracuje na fáze/)).toBeNull();
    expect(screen.getByText("Pracuje sa 7 min")).toBeInTheDocument();
  });

  it("keeps a pause that is landing — the bar does not say it", () => {
    strip(working({ pause_reason: "manazer", next_action: "Pozastavujem — Staviteľ dokončí rozrobenú úlohu a potom zastane." }), true);

    expect(screen.getByText("Pozastavujem — Staviteľ dokončuje rozrobenú úlohu")).toBeInTheDocument();
    expect(screen.getByText("Pozastavujem — Staviteľ dokončí rozrobenú úlohu a potom zastane.")).toBeInTheDocument();
  });

  it("keeps every state that is not plain work — a wait for the checks on GitHub", () => {
    render(
      <HonestStatusStrip
        state={working({ status: "awaiting_manazer", next_action: "Čaká sa na kontroly." })}
        projectName="NEX Inbox"
        versionNumber="2.0.0"
        reconnecting={false}
        error={null}
        ciGate={{ state: "pending" } as never}
        guided
      />,
    );

    // DEV-663: the state's name only — the bar below says what comes next.
    expect(screen.getByText("Čaká na kontroly na GitHube")).toBeInTheDocument();
    expect(screen.queryByText("Čaká sa na kontroly.")).not.toBeInTheDocument(); // DEV-663: said in the bar below
  });
});

describe("the status strip of a build without Sprievodca", () => {
  it("says who works, where and how long", () => {
    strip(working(), false);

    expect(screen.getByText("Pracuje na NEX Inbox v2.0.0 — fáza Programovanie")).toBeInTheDocument();
    expect(screen.getByText("Staviteľ pracuje na fáze Programovanie.")).toBeInTheDocument();
    expect(screen.getByText("· pracuje sa 7 min")).toBeInTheDocument();
  });
});
