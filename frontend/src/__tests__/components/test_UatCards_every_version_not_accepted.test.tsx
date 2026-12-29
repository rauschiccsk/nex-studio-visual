/**
 * DEV-247 — the UAT cards are of every version the customer's UAT carries that the customer has not accepted (DEV-982:
 * the cards replaced the guide's list, under each version's number still).
 *
 * 28.10.2026 NEX Manager for MÁGERSTAV: PROD on 1.2.2, UAT on 1.4.1 — a fast fix carrying the never-accepted 1.3.0 and
 * 1.4.0 (groups). The guide showed 1.4.1 alone: „Nie je čo skúšať“. Director: „Áno, súhlasím, založ tiket a oprav to“.
 *
 * DEV-995 — no longer under each version's number: the cards of the version on UAT from 1, then the cards of the earlier
 * versions the server says were carried into it (not green when it came), each with its version. 29.12.2026 the
 * Director: „Vždy ukazáť len karty poslednej nasadenej verzie. Pre každú verziu chcem číslovať testovacie karty od 1.“
 */

import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render as rtlRender, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import "@testing-library/jest-dom/vitest";

import UatCards from "@/components/deploy/UatCards";
import { combineProgress } from "@/lib/uatTesting";
import { getUatChecks, getUatGuide, setUatCheck } from "@/services/api/deploy";
import type { DeployMatrixRow, UatGuide, UatProgress } from "@/types/deploy";

vi.mock("@/services/api/deploy", () => ({ getUatGuide: vi.fn(), getUatChecks: vi.fn(), setUatCheck: vi.fn() }));

const ROWS = [
  {
    customer_id: "mager",
    customer_name: "MÁGERSTAV",
    uat_url: "https://uat-mager-manager.isnex.eu",
    uat_version: "1.4.1",
    uat_versions_to_test: ["1.3.0", "1.4.0", "1.4.1"],
  },
] as unknown as DeployMatrixRow[];

function guide(version: string, titles: string[], nothing: string | null = null): UatGuide {
  return {
    version_number: version,
    source: "guide",
    sections: titles.map((title) => ({ title, screen: null, data: null, steps: ["Skús."], expected: ["Funguje."] })),
    nothing_to_test: nothing,
    changes: [],
    logins: [{ customer_id: "mager", login: "admin@magerstav.sk" }],
  };
}

function progress(version: string, items: string[], tested: string[] = []): UatProgress {
  return {
    version_number: version,
    items,
    checks: tested.map((item) => ({ item, status: "tested", note: null, checked_by: "Zoltán", updated_at: "2026-10-28T12:00:00Z" })),
    tested: tested.length,
    total: items.length,
    untested: items.filter((i) => !tested.includes(i)),
    broken: [],
  } as unknown as UatProgress;
}

const GUIDES: Record<string, UatGuide> = {
  "1.3.0": guide("1.3.0", ["Ikona aplikácie"]),
  "1.4.0": guide("1.4.0", ["Založenie skupiny s vlastníkom", "Pridelenie aplikácie skupine"]),
  "1.4.1": guide("1.4.1", [], "na obrazovkách NEX Managera sa nič nemení"),
};
const PROGRESS: Record<string, UatProgress> = {
  "1.3.0": progress("1.3.0", ["Ikona aplikácie"], ["Ikona aplikácie"]),
  "1.4.0": progress("1.4.0", ["Založenie skupiny s vlastníkom", "Pridelenie aplikácie skupine"]),
  "1.4.1": progress("1.4.1", []),
};

function render(rows: DeployMatrixRow[] = ROWS) {
  return rtlRender(
    <MemoryRouter>
      <UatCards appName="NEX Inbox" byTicket={false} slug="nex-manager" rows={rows} onAccept={vi.fn()} onProd={vi.fn()} />
    </MemoryRouter>,
  );
}

beforeEach(() => {
  vi.mocked(getUatGuide).mockReset().mockImplementation((_slug, version) => Promise.resolve(GUIDES[version] as UatGuide));
  vi.mocked(getUatChecks).mockReset().mockImplementation((_c, version) => Promise.resolve(PROGRESS[version] as UatProgress));
  vi.mocked(setUatCheck)
    .mockReset()
    .mockImplementation((_c, body) => Promise.resolve(PROGRESS[body.version_number] as UatProgress));
  window.localStorage.clear();
  window.sessionStorage.clear();
});

describe("UatCards — every version not accepted (DEV-247)", () => {
  it("shows the carried cards of the earlier versions after the version's own, numbered through, with their version", async () => {
    render();

    await screen.findByRole("button", { name: /Pridelenie aplikácie skupine/ });
    expect(screen.queryByRole("heading", { level: 3, name: /^Verzia / })).not.toBeInTheDocument();
    expect(screen.getAllByRole("button", { expanded: false }).map((b) => b.textContent)).toEqual([
      "✅1. Ikona aplikáciez verzie 1.3.0Vyskúšané",
      "⏳2. Založenie skupiny s vlastníkomz verzie 1.4.0Čaká",
      "⏳3. Pridelenie aplikácie skupinez verzie 1.4.0Čaká",
    ]);
    expect(screen.getByText(/Nie je čo skúšať: na obrazovkách NEX Managera sa nič nemení/)).toBeInTheDocument();
  });

  it("says why cards of the earlier versions are there", async () => {
    render();

    expect(
      await screen.findByText(
        "Za kartami verzie 1.4.1 sú karty prenesené z predošlých verzií (3) — neboli zelené, keď verzia 1.4.1 prišla do " +
          "UAT, a skúšajú sa s ňou znova.",
      ),
    ).toBeInTheDocument();
  });

  it("one carried card is said in the singular (DEV-723)", async () => {
    const two = [{ ...ROWS[0], uat_versions_to_test: ["1.3.0", "1.4.1"] }] as unknown as DeployMatrixRow[];
    render(two);

    expect(
      await screen.findByText(
        "Za kartami verzie 1.4.1 je karta prenesená z predošlej verzie — nebola zelená, keď verzia 1.4.1 prišla do UAT, " +
          "a skúša sa s ňou znova.",
      ),
    ).toBeInTheDocument();
  });

  it("counts what was tried across all of them", async () => {
    render();

    expect(await screen.findByText("Vyskúšané 1 · Čaká 2")).toBeInTheDocument();
  });

  it("records a try with the version the change belongs to", async () => {
    render();

    const button = await screen.findByRole("button", { name: /Pridelenie aplikácie skupine/ });
    fireEvent.click(button);
    fireEvent.click(await within(button.closest("li") as HTMLElement).findByRole("checkbox"));

    await waitFor(() =>
      expect(setUatCheck).toHaveBeenCalledWith("mager", {
        version_number: "1.4.0",
        item: "Pridelenie aplikácie skupine",
        status: "tested",
        note: null,
      }),
    );
  });

  it("asks the server about each of the versions", async () => {
    render();

    await screen.findByRole("button", { name: /Založenie skupiny s vlastníkom/ });
    expect(vi.mocked(getUatGuide).mock.calls.map((c) => c[1]).sort()).toEqual(["1.3.0", "1.4.0", "1.4.1"]);
    expect(vi.mocked(getUatChecks).mock.calls.map((c) => c[1]).sort()).toEqual(["1.3.0", "1.4.0", "1.4.1"]);
  });

  it("a UAT that carries its own version alone looks as it always did", async () => {
    const one = [{ ...ROWS[0], uat_versions_to_test: ["1.4.1"] }] as unknown as DeployMatrixRow[];
    render(one);

    expect(await screen.findByText(/Nie je čo skúšať/)).toBeInTheDocument();
    expect(screen.queryByRole("heading", { level: 3, name: /^Verzia / })).not.toBeInTheDocument();
    expect(screen.queryByText(/prenesen/)).not.toBeInTheDocument();
  });
});

describe("combineProgress (DEV-247)", () => {
  it("adds the versions up for the acceptance question, naming each change with its version", () => {
    const all = combineProgress([PROGRESS["1.3.0"] as UatProgress, PROGRESS["1.4.0"] as UatProgress]);

    expect(all.tested).toBe(1);
    expect(all.total).toBe(3);
    expect(all.untested).toEqual(["1.4.0: Založenie skupiny s vlastníkom", "1.4.0: Pridelenie aplikácie skupine"]);
  });

  it("one version reads exactly as before", () => {
    expect(combineProgress([PROGRESS["1.4.0"] as UatProgress])).toEqual(PROGRESS["1.4.0"]);
  });
});
