/**
 * DEV-581 — the documents a Projektant's answer lists come into a project at the end of the talk; until then the
 * answer says when, instead of „Stiahnuť do projektu“, which the server refuses in a talk without a project.
 *
 * 01.12.2026 the Director pressed the button under the brief for NEX Inbox and got a red sentence about founding a
 * project — the talk was a change of NEX Inbox. Director: „Analyzuj BUG na snímku“ — on the proposal: „Súhlasím“.
 */

import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, screen } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

import PoradcaReferencesOffer from "@/components/poradca/PoradcaReferencesOffer";
import { ideaReferencesWait } from "@/lib/ideas";

const { addMock, stateMock } = vi.hoisted(() => ({ addMock: vi.fn(), stateMock: vi.fn() }));

vi.mock("@/services/api/poradca", () => ({ addPoradcaReferencesApi: addMock, getPoradcaReferencesStateApi: stateMock }));

const VERTECO = {
  path: "docs/reference/verteco/openapi.json",
  url: "https://verteco.example/openapi.json",
  description: "Popis rozhrania VERTECO",
};

async function settle() {
  await act(async () => {
    await Promise.resolve();
  });
}

beforeEach(() => {
  addMock.mockReset();
  stateMock.mockReset().mockResolvedValue({
    running: false,
    items: [{ ...VERTECO, state: "not_yet", size: null, said: null }],
  });
});

describe("under an answer of a talk without a project", () => {
  it("lists the documents and says when they come — no button, nothing asked of the server", async () => {
    const when = "Podklady stiahne NEX Studio Visual do projektu NEX Inbox, keď zadanie pridáš tlačidlom „Pridať do projektu“.";
    render(<PoradcaReferencesOffer messageId="m1" references={[VERTECO]} waitsFor={when} />);
    await settle();

    expect(screen.getByRole("link", { name: "Popis rozhrania VERTECO" })).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent(when);
    expect(screen.queryByRole("button", { name: "Stiahnuť do projektu" })).toBeNull();
    expect(stateMock).not.toHaveBeenCalled();
  });

  it("in a project the button stays", async () => {
    render(<PoradcaReferencesOffer messageId="m1" references={[VERTECO]} />);
    await settle();

    expect(await screen.findByRole("button", { name: "Stiahnuť do projektu" })).toBeEnabled();
    expect(stateMock).toHaveBeenCalledWith("m1");
  });
});

describe("when the documents come", () => {
  const open = {
    state: "open",
    project_name: null,
    project_slug: null,
    outcome_project_name: null,
    outcome_project_slug: null,
    talk_in_project: false,
  };

  it("a change of a project gets them at „Pridať do projektu“", () => {
    expect(ideaReferencesWait({ ...open, project_name: "NEX Inbox", project_slug: "nex-inbox" })).toBe(
      "Podklady stiahne NEX Studio Visual do projektu NEX Inbox, keď zadanie pridáš tlačidlom „Pridať do projektu“.",
    );
  });

  it("a new project gets them at „Založiť projekt“", () => {
    expect(ideaReferencesWait(open)).toBe(
      "Podklady stiahne NEX Studio Visual do nového projektu, keď ho založíš tlačidlom „Založiť projekt“.",
    );
  });

  it("a talk that went on in its project has the button of the project", () => {
    expect(
      ideaReferencesWait({ ...open, state: "added", outcome_project_name: "NEX Inbox", talk_in_project: true }),
    ).toBeNull();
  });

  it("a talk added to a project another manager leads says where they belong", () => {
    expect(
      ideaReferencesWait({ ...open, state: "added", outcome_project_name: "NEX Knowledge", talk_in_project: false }),
    ).toBe("Podklady patria do projektu NEX Knowledge — NEX Studio Visual ich tam sťahuje pri konci rozhovoru.");
  });
});
