/**
 * DEV-699 — the strip „Rozpracované“ keeps the order the versions were founded in; a change of state moves nothing.
 *
 * 09.12.2026 the Director: „V kokpite máme v hornej lište rozpracované projekty. Systém automaticky posúva záložky podľa
 * ich stavu. Mňa to mýli, preto nech zostáva v takom poradí v akom boli vytvorené.“
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import "@testing-library/jest-dom/vitest";

const { getStanding } = vi.hoisted(() => ({ getStanding: vi.fn() }));
vi.mock("@/services/api/standing", () => ({ getStandingApi: getStanding }));
vi.mock("@/services/api/journeys", () => ({ listJourneysApi: vi.fn(() => Promise.resolve([])) }));
vi.mock("@/hooks/useOpenVersionCockpit", () => ({ useOpenVersionCockpit: () => vi.fn() }));

import OpenVersionsStrip from "@/components/layout/OpenVersionsStrip";
import { useActiveContextStore } from "@/store/activeContextStore";

/** The text a person reads beside the project's badge (DEV-718) — the badge's abbreviation left out. */
function withoutBadge(el: Element | undefined | null): string | undefined {
  if (!el) return undefined;
  const copy = el.cloneNode(true) as Element;
  copy.querySelectorAll("[data-project-badge]").forEach((badge) => badge.remove());
  return copy.textContent ?? undefined;
}


function version(id: string, number: string, status: string, createdAt: string) {
  return {
    version_id: id,
    version_number: number,
    stage: "programovanie",
    status,
    tasks_done: 0,
    tasks_total: 0,
    fast_fix: false,
    created_at: createdAt,
  };
}

/** As the standing comes — waiting on the person first: NEX Finance (founded last) ahead of the two older ones. */
const STANDING = {
  projects: [
    { project_id: "p3", name: "NEX Finance", slug: "nex-finance", open_versions: [version("v3", "0.3.0", "awaiting_manazer", "2026-12-09T13:03:00Z")] },
    { project_id: "p1", name: "NEX DualBook", slug: "nex-dualbook", open_versions: [version("v1", "0.5.0", "agent_working", "2026-12-09T09:15:00Z")] },
    { project_id: "p2", name: "NEX Inbox", slug: "nex-inbox", open_versions: [version("v2", "2.1.0", "paused", "2026-12-09T10:50:00Z")] },
  ],
};

beforeEach(() => {
  getStanding.mockReset();
  useActiveContextStore.setState({ selectedProject: null, selectedVersion: null });
});

const chips = async () =>
  within(await screen.findByRole("navigation", { name: "Rozpracované verzie" }))
    .getAllByRole("button")
    .map((b) => withoutBadge(b)?.split(/\d+\.\d+\.\d+/)[0]?.trim());

describe("the strip keeps the founding order (DEV-699)", () => {
  it("the oldest version first, whatever its state", async () => {
    getStanding.mockResolvedValue(STANDING);
    render(
      <MemoryRouter>
        <OpenVersionsStrip />
      </MemoryRouter>,
    );

    expect(await chips()).toEqual(["NEX DualBook", "NEX Inbox", "NEX Finance"]);
    expect(screen.getByRole("status")).toHaveTextContent("1 čaká na teba");
  });
});
