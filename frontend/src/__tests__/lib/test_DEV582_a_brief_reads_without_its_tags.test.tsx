/**
 * DEV-582 — the Projektant's brief reads under a heading, without the tags it is passed on in.
 *
 * 01.12.2026 the answer with the brief for NEX Inbox showed `<doplnenie-projektu projekt="nex-inbox" …>` and
 * `</doplnenie-projektu>` as text: the answer's renderer shows no HTML, and only the blocks of the project's Poradca
 * turned into headings. Director: „Analyzuj BUG na snímku“ — on the proposal: „Súhlasím“.
 */

import { describe, expect, it } from "vitest";
import { render } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

import { SpecMarkdown } from "@/components/markdown/SpecMarkdown";
import { answerForDisplay } from "@/lib/poradcaAnswer";

const ADDITION = [
  "Odporúčam to pridať do NEX Inbox.",
  "",
  '<doplnenie-projektu projekt="nex-inbox" druh="poziadavka">',
  "Príjem faktúr z Digitálneho poštára VERTECO",
  "**Telegram:** pri neznámom dodávateľovi príde jedna správa.",
  "- Dobropis z eFaktúry aj z PDF sa spozná.",
  "<podklady>",
  "docs/reference/verteco/openapi.json | https://verteco.example/openapi.json | Popis rozhrania VERTECO",
  "</podklady>",
  "</doplnenie-projektu>",
].join("\n");

const NEW_PROJECT = [
  "Tu je zadanie.",
  "",
  "<zadanie-projektu>",
  "meno: Orthodox Register",
  "slug: orthodox-register",
  "---",
  "## Prečo",
  "Farnosť vedie matriku na papieri.",
  "</zadanie-projektu>",
].join("\n");

describe("a brief for an existing project", () => {
  it("is headed by its project, its content stays as written and no tag is left", () => {
    const shown = answerForDisplay(ADDITION);

    expect(shown).toBe(
      [
        "Odporúčam to pridať do NEX Inbox.",
        "",
        "",
        "**Zadanie pre projekt nex-inbox:**",
        "",
        "Príjem faktúr z Digitálneho poštára VERTECO",
        "**Telegram:** pri neznámom dodávateľovi príde jedna správa.",
        "- Dobropis z eFaktúry aj z PDF sa spozná.",
      ].join("\n"),
    );
  });

  it("reads without a tag on the screen", () => {
    const { container } = render(<SpecMarkdown body={answerForDisplay(ADDITION)} />);

    expect(container).toHaveTextContent("Zadanie pre projekt nex-inbox:");
    expect(container).toHaveTextContent("Príjem faktúr z Digitálneho poštára VERTECO");
    expect(container.textContent).not.toMatch(/doplnenie-projektu|podklady/);
  });
});

describe("a brief for a new project", () => {
  it("is headed as such and reads without a tag", () => {
    const shown = answerForDisplay(NEW_PROJECT);
    const { container } = render(<SpecMarkdown body={shown} />);

    expect(shown).toContain("**Zadanie nového projektu:**\n\nmeno: Orthodox Register");
    expect(container).toHaveTextContent("Zadanie nového projektu:");
    expect(container).toHaveTextContent("Farnosť vedie matriku na papieri.");
    expect(container.textContent).not.toMatch(/zadanie-projektu/);
  });
});
