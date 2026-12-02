/**
 * DEV-606 — „Živá aktivita agenta“ shows what the Staviteľ says and what NEX Studio Visual does — never the commands
 * and the tools he uses (`spúšťa: git status --short | head; …`, `číta pipeline/states.py`, `StructuredOutput`).
 *
 * Director 02.12.2026, on Riadiace centrum: „…či je niečo čo nenesie úžitočné informácie a len zbytočne komplikuje
 * obrazovku.“ — the panel was full of raw commands during Programovanie of NEX Inbox 2.0.0. On the proposal:
 * „Súhlasím…“.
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
  it("shows his sentences and none of his commands or tools", () => {
    render(
      <PipelineActivityFeed
        activity={[
          line("tool", "spúšťa: git status --short | head; git log --oneline -3"),
          line("tool", "číta pipeline/states.py"),
          line("tool", "StructuredOutput"),
          line("text", SAID),
          line("tool", "hľadá TERMINAL_INVOICE_STATUSES"),
        ]}
      />,
    );

    expect(screen.getByText(SAID)).toBeInTheDocument();
    expect(screen.queryByText(/spúšťa:/)).toBeNull();
    expect(screen.queryByText(/číta pipeline/)).toBeNull();
    expect(screen.queryByText("StructuredOutput")).toBeNull();
    expect(screen.queryByText(/hľadá/)).toBeNull();
  });

  it("while he has only worked with tools, says that he works", () => {
    render(<PipelineActivityFeed activity={[line("tool", "spúšťa: pytest -q"), line("tool", "upravuje x.py")]} />);

    expect(screen.getByText("Staviteľ pracuje…")).toBeInTheDocument();
    expect(screen.queryByText(/spúšťa|upravuje/)).toBeNull();
  });
});
