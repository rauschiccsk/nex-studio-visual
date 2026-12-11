/**
 * DEV-693 — Sprievodca goes through every version the customer's UAT carries and the customer has not accepted, the
 * oldest first, as „Čo otestovať“ lists them: each change says its version, its result is written to that version,
 * and „Všetko funguje — Akceptovať“ comes only after all of them.
 *
 * 09.12.2026 NEX Finance 0.2.0 at MÁGERSTAV carried 0.1.0 and 0.1.1: „Čo otestovať“ had 25 changes, Sprievodca 5.
 * Director: „…je tam ich 25, sprievodca však má len 5. Prečo je ten nesúľad?“ — „Súhlasím, založ tiket do balíka a začni
 * implementovať. Počkam s testovaním, chcem vyskúšať už opravené testovanie.“
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import "@testing-library/jest-dom/vitest";

const { deploy, poradca } = vi.hoisted(() => ({
  deploy: { getUatGuide: vi.fn(), getUatChecks: vi.fn(), setUatCheck: vi.fn() },
  poradca: { askPoradcaApi: vi.fn(), createPoradcaConversationApi: vi.fn(), getPoradcaStatusApi: vi.fn() },
}));
vi.mock("@/services/api/deploy", () => deploy);
vi.mock("@/services/api/poradca", () => poradca);
vi.mock("@/hooks/usePoradcaConversation", () => ({
  usePoradcaConversation: () => {
    const [detail, setDetail] = useState<unknown>(null);
    return { detail, setDetail, error: null, reload: vi.fn() };
  },
}));
vi.mock("@/components/poradca/PoradcaAnswer", () => ({ default: () => null }));
vi.mock("@/components/poradca/PoradcaComposer", () => ({ default: () => <div>pole Poradcu</div> }));

import UatWalkthrough from "@/components/deploy/UatWalkthrough";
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
  for (const fn of [...Object.values(deploy), ...Object.values(poradca)]) fn.mockReset();
  window.sessionStorage.clear();
  recorded = {};
  deploy.getUatGuide.mockImplementation(async (_slug: string, version: string) => ({
    version_number: version,
    source: "guide",
    sections: (CHANGES[version] ?? []).map((title) => ({ title, screen: null, data: null, steps: ["Kliknite."], expected: ["Funguje."] })),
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
  poradca.getPoradcaStatusApi.mockResolvedValue({ ready: true, problems: [] });
});

const walkthrough = (row = ROW, onAccept = vi.fn()) =>
  render(<UatWalkthrough appName="NEX Inbox" byTicket={false} slug="nex-finance" row={row} version="0.2.0" onAccept={onAccept} />);

async function works() {
  fireEvent.click(await screen.findByRole("button", { name: "Funguje" }));
  fireEvent.click(screen.getByRole("button", { name: "Áno, bolo to jasné" }));
}

describe("Sprievodca tries every version the UAT carries (DEV-693)", () => {
  it("all four changes of the three versions, the oldest first, each saying its version", async () => {
    walkthrough();

    expect(await screen.findByText("Zmena 1 z 4 · verzia 0.1.0")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Dynamický výkaz" })).toBeInTheDocument();
    const strip = screen.getByRole("list", { name: "Zmeny na vyskúšanie" });
    expect(within(strip).getAllByText(/^\d+\. /).map((li) => li.textContent)).toEqual([
      "1. Dynamický výkaz",
      "2. Archív výkazov",
      "3. Prepojenie s NEX DualBook",
      "4. Priebeh načítania",
    ]);
    expect(within(strip).getByText("verzia 0.1.0")).toBeInTheDocument();
    expect(within(strip).getByText("verzia 0.2.0")).toBeInTheDocument();
  });

  it("a result is written to the version the change belongs to, and the next change follows", async () => {
    walkthrough();

    await works();
    expect(await screen.findByText("Zmena 2 z 4 · verzia 0.1.0")).toBeInTheDocument();
    await works();

    expect(await screen.findByText("Zmena 3 z 4 · verzia 0.1.1")).toBeInTheDocument();
    expect(deploy.setUatCheck.mock.calls.map(([, body]) => [body.version_number, body.item])).toEqual([
      ["0.1.0", "Dynamický výkaz"],
      ["0.1.0", "Archív výkazov"],
    ]);
  });

  it("„Všetko funguje — Akceptovať“ comes only after the changes of every version", async () => {
    recorded = { "0.1.0": CHANGES["0.1.0"]!.map((item) => ({ item, status: "tested", clear: true })) };
    walkthrough();

    expect(await screen.findByText("Zmena 3 z 4 · verzia 0.1.1")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Všetko funguje — Akceptovať" })).toBeNull();
    await works();
    await screen.findByText("Zmena 4 z 4 · verzia 0.2.0");
    await works();

    expect(await screen.findByText("Súhrn skúšky")).toBeInTheDocument();
    expect(screen.getByText(/Funguje: 4 · Nefunguje: 0/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Všetko funguje — Akceptovať" })).toBeInTheDocument();
  });

  it("Poradca is told the version of the change that does not work", async () => {
    poradca.createPoradcaConversationApi.mockResolvedValue({ id: "conv", messages: [] });
    walkthrough();

    fireEvent.click(await screen.findByRole("button", { name: "Nefunguje" }));
    fireEvent.change(screen.getByRole("textbox", { name: "Čo sa stalo" }), { target: { value: "Výkaz je prázdny." } });
    fireEvent.click(screen.getByRole("button", { name: "Zapísať a spýtať sa Poradcu" }));

    await vi.waitFor(() => expect(poradca.createPoradcaConversationApi).toHaveBeenCalled());
    const [, question] = poradca.createPoradcaConversationApi.mock.calls[0]!;
    expect(question).toContain("Skúšam v UAT verziu 0.1.0 u zákazníka MÁGERSTAV s.r.o. Zmena: „Dynamický výkaz“.");
  });

  it("a UAT that carries nothing walks its own version as before, without a version label", async () => {
    walkthrough({ ...ROW, uat_versions_to_test: ["0.2.0"] } as unknown as DeployMatrixRow);

    expect(await screen.findByText("Zmena 1 z 1")).toBeInTheDocument();
    expect(screen.queryByText(/verzia 0\.2\.0/)).toBeNull();
    expect(deploy.getUatGuide).toHaveBeenCalledTimes(1);
  });
});
