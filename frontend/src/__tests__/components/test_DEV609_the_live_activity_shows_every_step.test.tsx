/**
 * DEV-609 — „Živá aktivita agenta“ shows every step of the Staviteľ — said in human words by NEX Studio Visual
 * („spúšťa skúšky“, „prezerá kód“, „upravuje pipeline/states.py“), never the command — and a run of the same step as
 * one line („prezerá kód (×5)“). His sentences and the steps of NEX Studio Visual stay.
 *
 * DEV-606 hid every tool line and the panel stood on „Staviteľ pracuje…“ for whole turns — he rarely writes a sentence.
 * Director 02.12.2026: „…už dlhšiu dobo pozerám živú aktivitu a nič nevypisuje.“ — on the fix: „Súhlasím“. That the
 * command itself never comes is guarded where the words are made (tests/test_the_live_activity_says_steps_…py).
 */
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

import PipelineActivityFeed from "@/components/cockpit/PipelineActivityFeed";
import type { ActivityLine } from "@/services/api/pipeline";

const line = (kind: ActivityLine["kind"], text: string): ActivityLine => ({
  stage: "programovanie",
  actor: "ai_agent",
  kind,
  line: text,
});

const SAID = "Faktúra po kontrole sama rozhodne, kam ide. Tovar ide do NEX Genesis ako doteraz.";

describe("the live activity of the Staviteľ", () => {
  it("shows each of his steps and his sentences", () => {
    render(
      <PipelineActivityFeed
        activity={[
          line("tool", "pozerá históriu zmien"),
          line("tool", "číta pipeline/states.py"),
          line("text", SAID),
          line("tool", "spúšťa skúšky"),
        ]}
      />,
    );

    expect(screen.getByText("pozerá históriu zmien")).toBeInTheDocument();
    expect(screen.getByText("číta pipeline/states.py")).toBeInTheDocument();
    expect(screen.getByText(SAID)).toBeInTheDocument();
    expect(screen.getByText("spúšťa skúšky")).toBeInTheDocument();
  });

  it("says a run of the same step once, with how many times", () => {
    render(
      <PipelineActivityFeed
        activity={[
          line("tool", "prezerá kód"),
          line("tool", "prezerá kód"),
          line("tool", "prezerá kód"),
          line("tool", "upravuje súbory"),
          line("tool", "prezerá kód"),
        ]}
      />,
    );

    expect(screen.getByText("prezerá kód (×3)")).toBeInTheDocument();
    expect(screen.getByText("upravuje súbory")).toBeInTheDocument();
    expect(screen.getByText("prezerá kód")).toBeInTheDocument();
    expect(screen.getAllByRole("listitem")).toHaveLength(3);
  });
});
