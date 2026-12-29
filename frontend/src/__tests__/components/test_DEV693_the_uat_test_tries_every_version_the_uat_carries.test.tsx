/**
 * DEV-693 — the UAT test goes through every version the customer's UAT carries and the customer has not accepted, the
 * oldest first: each change's result is written to its version, and the acceptance is offered only after all of them.
 * DEV-982 — the cards replaced Sprievodca and its Poradca; what this held stays on the cards.
 *
 * 09.12.2026 NEX Finance 0.2.0 at MÁGERSTAV carried 0.1.0 and 0.1.1: „Čo otestovať“ had 25 changes, Sprievodca 5.
 * Director: „…je tam ich 25, sprievodca však má len 5. Prečo je ten nesúľad?“ — „Súhlasím, založ tiket do balíka a začni
 * implementovať. Počkam s testovaním, chcem vyskúšať už opravené testovanie.“
 *
 * DEV-995 — the version on UAT first, numbered from 1; the carried cards of the earlier versions after it, each with
 * its version, no longer under each version's number.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

const { deploy } = vi.hoisted(() => ({
  deploy: { getUatGuide: vi.fn(), getUatChecks: vi.fn(), setUatCheck: vi.fn() },
}));
vi.mock("@/services/api/deploy", () => deploy);

import UatCards from "@/components/deploy/UatCards";
import type { DeployMatrixRow, UatProgress } from "@/types/deploy";

const CHANGES: Record<string, string[]> = {
  "0.1.0": ["Dynamický výkaz", "Archív výkazov"],
  "0.1.1": ["Prepojenie s NEX DualBook"],
  "0.2.0": ["Priebeh načítania"],
};
const ROW = {
  customer_id: "c1",
  customer_name: "MÁGERSTAV s.r.o.",
  uat_version: "0.2.0",
  uat_versions_to_test: ["0.1.0", "0.1.1", "0.2.0"],
  uat_url: "https://uat-mager-finance.icc.sk",
} as unknown as DeployMatrixRow;

type Recorded = { item: string; status: string; note?: string | null; clear?: boolean | null };
let recorded: Record<string, Recorded[]>;

function progress(version: string): UatProgress {
  const checks = recorded[version] ?? [];
  const items = CHANGES[version] ?? [];
  return {
    version_number: version,
    items,
    checks: checks.map((c) => ({ ...c, updated_at: "" })),
    tested: checks.filter((c) => c.status === "tested").length,
    total: items.length,
    untested: items.filter((i) => !checks.some((c) => c.item === i)),
    broken: checks.filter((c) => c.status === "broken").map((c) => c.item),
    waiting: {},
  } as UatProgress;
}

beforeEach(() => {
  for (const fn of Object.values(deploy)) fn.mockReset();
  window.sessionStorage.clear();
  recorded = {};
  deploy.getUatGuide.mockImplementation(async (_slug: string, version: string) => ({
    version_number: version,
    source: "guide",
    sections: (CHANGES[version] ?? []).map((title) => ({
      title,
      screen: null,
      data: null,
      steps: ["Kliknite."],
      expected: ["Funguje."],
    })),
    addresses: [],
    logins: [],
    changes: [],
  }));
  deploy.getUatChecks.mockImplementation(async (_customer: string, version: string) => progress(version));
  deploy.setUatCheck.mockImplementation(async (_customer: string, body: { version_number: string } & Recorded) => {
    recorded[body.version_number] = [
      ...(recorded[body.version_number] ?? []).filter((c) => c.item !== body.item),
      { item: body.item, status: body.status, note: body.note, clear: body.clear },
    ];
    return progress(body.version_number);
  });
});

const cards = (row = ROW, onAccept = vi.fn()) =>
  render(
    <UatCards
      appName="NEX Inbox"
      byTicket={false}
      slug="nex-finance"
      rows={[row]}
      onAccept={onAccept}
      onProd={vi.fn()}
    />,
  );

/** Opens the card and ticks it off as tried. */
async function works(title: string) {
  const button = await screen.findByRole("button", { name: new RegExp(title) });
  if (button.getAttribute("aria-expanded") === "false") fireEvent.click(button);
  fireEvent.click(await within(button.closest("li") as HTMLElement).findByRole("checkbox", { name: "Vyskúšané" }));
  await waitFor(() => expect(button).toHaveTextContent("Vyskúšané"));
}

describe("the UAT test tries every version the UAT carries (DEV-693)", () => {
  it("all four changes of the three versions: the version on UAT from 1, the carried ones after it", async () => {
    cards();

    await screen.findByRole("button", { name: /Dynamický výkaz/ });
    expect(screen.getAllByRole("button", { expanded: false }).map((b) => b.textContent)).toEqual([
      "⏳1. Priebeh načítaniaČaká",
      "⏳2. Dynamický výkazz verzie 0.1.0Čaká",
      "⏳3. Archív výkazovz verzie 0.1.0Čaká",
      "⏳4. Prepojenie s NEX DualBookz verzie 0.1.1Čaká",
    ]);
    expect(screen.queryByRole("heading", { name: /^Verzia / })).not.toBeInTheDocument();
  });

  it("a result is written to the version the change belongs to", async () => {
    cards();

    await works("Archív výkazov");
    await works("Priebeh načítania");

    expect(deploy.setUatCheck.mock.calls.map(([, body]) => [body.version_number, body.item])).toEqual([
      ["0.1.0", "Archív výkazov"],
      ["0.2.0", "Priebeh načítania"],
    ]);
  });

  it("the acceptance is offered only after the changes of every version", async () => {
    recorded = { "0.1.0": CHANGES["0.1.0"]!.map((item) => ({ item, status: "tested" })) };
    const onAccept = vi.fn();
    cards(ROW, onAccept);

    await works("Prepojenie s NEX DualBook");
    expect(screen.queryByRole("button", { name: /^Akceptovať/ })).toBeNull();
    await works("Priebeh načítania");

    expect(await screen.findByText(/je otestované všetko \(4 z 4\) a nič nehlási chybu\./)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Akceptovať — 0.2.0 u MÁGERSTAV s.r.o." }));
    expect(onAccept).toHaveBeenCalledWith(ROW);
  });

  it("a UAT that carries nothing has its own version's cards, without a version heading", async () => {
    cards({ ...ROW, uat_versions_to_test: ["0.2.0"] } as unknown as DeployMatrixRow);

    expect(await screen.findByRole("button", { name: /1\. Priebeh načítania/ })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: /^Verzia / })).toBeNull();
    expect(deploy.getUatGuide).toHaveBeenCalledTimes(1);
  });
});
